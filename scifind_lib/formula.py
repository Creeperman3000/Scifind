import logging
from fractions import Fraction

from scifind_lib.constants import FILTER_OPS
from scifind_lib.db import in_clause
from scifind_lib.i18n import (
    localise,
    with_subscript,
    wrap_symbol_in_latex,
)
from scifind_lib.operators import (
    apply_dim_spec,
    load_operators,
    operand_info,
    render_template,
    template_arity,
    template_bare_slots,
)
from scifind_lib.parser import (
    bulk_entity_rows,
    parse_equation,
    quantity_token_key,
    reduce_rpn_to_tree,
    reduce_rpn_to_tree_preloaded,
)
from scifind_lib.units import (
    format_compound_unit_symbol,
    parse_compound_unit,
    select_base_unit,
)
from scifind_lib.util import as_int, request_cached

logger = logging.getLogger('scifind.dimensions')

_FILTER_COMPARISONS = {
    'eq': lambda actual, value: actual == value,
    'geq': lambda actual, value: actual >= value,
    'leq': lambda actual, value: actual <= value,
}


def _dim_id_rows(conn):
    return request_cached(
        '_dim_id_rows',
        lambda: [
            dict(row)
            for row in conn.execute(
                'SELECT dim_symbol, id FROM quantity '
                'WHERE dim_symbol IS NOT NULL ORDER BY dim_position'
            ).fetchall()
        ],
    )


def dimension_symbols(conn):
    return [row['dim_symbol'] for row in _dim_id_rows(conn)]


def dimension_columns(conn):
    return [f"dim_{row['dim_symbol']}" for row in _dim_id_rows(conn)]


def dimension_column_for(symbol):
    return f'dim_{symbol}'


def dimension_quantity_ids(conn):
    return {row['dim_symbol']: row['id'] for row in _dim_id_rows(conn)}


def filter_ops(conn=None):
    return tuple(FILTER_OPS)


def format_dimension_number(number):
    if (integer := as_int(number)) is not None:
        return str(integer)
    return f'{number:.10f}'.rstrip('0').rstrip('.')


def _render_dims(exponents, symbols, separator, show):
    if any(exponent is None for exponent in exponents):
        return 'ERROR'
    parts = [
        show(symbol, exponent)
        for symbol, exponent in zip(symbols, exponents)
        if exponent
    ]
    return separator.join(parts) if parts else '\\varnothing'


def format_dimensions_plain(*exponents, symbols):
    return _render_dims(
        exponents,
        symbols,
        ' · ',
        lambda symbol, exponent: (
            symbol if exponent == 1
            else f'{symbol}^{format_dimension_number(exponent)}'
        ),
    )


def format_dimensions_latex(
    *exponents,
    symbols,
    variable_symbols=None,
    unit_symbols=None,
    dim_symbols=None,
    mode='var',
):
    """Render dimension exponents as LaTeX (mode: dim | var | unit)."""
    lookup = {
        'dim': dim_symbols,
        'var': variable_symbols,
        'unit': unit_symbols,
    }.get(mode) or {}

    def show(symbol, exponent):
        rendered = lookup.get(symbol, symbol)
        if exponent == 1:
            return rendered
        return f'{rendered}^{{{format_dimension_number(exponent)}}}'

    return _render_dims(exponents, symbols, ' \\cdot ', show)


def dimensions_from_row(row, conn):
    columns = dimension_columns(conn)
    if isinstance(row, (list, tuple)):
        return list(row)
    return [row[column] for column in columns]


def dimension_matches(row_dimensions, dimension_filter, dim_mode, conn):
    active = [
        (dimension_column_for(symbol), dim_filter)
        for symbol, dim_filter in dimension_filter.items()
        if dim_filter['val'] is not None
    ]
    if not active:
        return True
    if row_dimensions is None:
        return False
    if isinstance(row_dimensions, (list, tuple)):
        row_dimensions = dict(zip(dimension_columns(conn), row_dimensions))

    def actual_value(column):
        try:
            value = row_dimensions[column]
        except (KeyError, IndexError):
            return 0
        return 0 if value is None else value

    combine = any if dim_mode == 'or' else all
    return combine(
        _FILTER_COMPARISONS[dim_filter['op']](
            actual_value(column), dim_filter['val']
        )
        for column, dim_filter in active
    )


def _rounded(dims):
    return [int(round(value)) for value in dims]


def _dim_maps(conn, columns):
    quantity_dims = {
        row['id']: [row[column] for column in columns]
        for row in conn.execute(
            f"SELECT id, {', '.join(columns)} FROM quantity"
        )
    }
    unit_quantity = {
        row['id']: row['quantity_id']
        for row in conn.execute('SELECT id, quantity_id FROM unit')
    }
    return quantity_dims, unit_quantity


def _summed_unit_dims(columns, unit_quantity, quantity_dims, unit_json):
    total = [0.0] * len(columns)
    for unit_id, exponent in parse_compound_unit(unit_json):
        dims = quantity_dims.get(unit_quantity.get(unit_id))
        if dims is None:
            raise ValueError(f'unknown unit in compound unit: {unit_id!r}')
        total = [
            current + value * exponent
            for current, value in zip(total, dims)
        ]
    return _rounded(total)


def constant_dimensions(conn, quantity_id, unit_json):
    """Dimension vector for a constant: explicit unit JSON wins, else quantity."""
    columns = dimension_columns(conn)
    if unit_json:
        quantity_dims, unit_quantity = _dim_maps(conn, columns)
        return _summed_unit_dims(
            columns, unit_quantity, quantity_dims, unit_json
        )
    if quantity_id:
        row = conn.execute(
            f"SELECT {', '.join(columns)} FROM quantity WHERE id = ?",
            (quantity_id,),
        ).fetchone()
        if row:
            return [row[column] for column in columns]
        raise ValueError(f'unknown quantity: {quantity_id!r}')
    return [0] * len(columns)


def _operand_info(node):
    return operand_info(
        node.kind,
        value=node.value,
        ref=node.quantity_id or node.constant_id,
        placeholder=node.placeholder,
    )


def _node_dimensions(node, quantity_dims, width=None):
    if width is None:
        width = len(next(iter(quantity_dims.values()), []))
    if node.kind in ('quantity', 'constant', 'number'):
        if node.kind == 'quantity' and node.quantity_id not in quantity_dims:
            raise ValueError(
                f'quantity {node.quantity_id!r} has no registered dimensions'
            )
        lookup_id = node.quantity_id or node.constant_id
        return list(quantity_dims.get(lookup_id, [0] * width))
    if node.kind != 'operator':
        raise ValueError(f'cannot analyse node: {node!r}')
    return apply_dim_spec(
        node.dim_spec or {},
        [_node_dimensions(child, quantity_dims, width) for child in node.children],
        [_operand_info(child) for child in node.children],
        node.operator_id,
    )


def _collect_qid_dimensions(conn):
    columns = dimension_columns(conn)
    dims_by_id, unit_quantity = _dim_maps(conn, columns)
    for row in conn.execute('SELECT id, quantity_id, unit FROM constant'):
        if row['unit']:
            dims_by_id[row['id']] = _summed_unit_dims(
                columns, unit_quantity, dims_by_id, row['unit']
            )
        elif row['quantity_id'] in dims_by_id:
            dims_by_id[row['id']] = list(dims_by_id[row['quantity_id']])
    return dims_by_id


def _dims_for_tokens(conn, tokens, label=None, qid_dims=None, columns=None):
    columns = columns if columns is not None else dimension_columns(conn)
    tree = reduce_rpn_to_tree(conn, tokens)
    while tree.kind == 'operator' and tree.fixity == 'relational':
        tree = tree.children[0]
    dims = qid_dims or _collect_qid_dimensions(conn)
    return _rounded(_node_dimensions(tree, dims, len(columns)))


def compute_formula_dimensions(conn, formula_id):
    tokens = [
        dict(row)
        for row in conn.execute(
            'SELECT * FROM formula_token WHERE formula_id = ? ORDER BY position',
            (formula_id,),
        ).fetchall()
    ]
    return _dims_for_tokens(conn, tokens, label=formula_id)


def compute_rpn_dimensions(conn, tokens):
    return _dims_for_tokens(conn, tokens)


def compute_compound_unit_dimensions(conn, compound_unit_json):
    columns = dimension_columns(conn)
    quantity_dims, unit_quantity = _dim_maps(conn, columns)
    return _summed_unit_dims(
        columns, unit_quantity, quantity_dims, compound_unit_json
    )


def compute_all_formula_dimensions(conn, formula_ids=None):
    if formula_ids is None:
        formula_ids = [
            row['id'] for row in conn.execute('SELECT id FROM formula')
        ]
    else:
        formula_ids = list(formula_ids)
    columns = dimension_columns(conn)
    quantity_dims = _collect_qid_dimensions(conn)
    marks, params = in_clause(formula_ids)
    grouped = {formula_id: [] for formula_id in formula_ids}
    rows = (
        conn.execute(
            f'SELECT * FROM formula_token WHERE formula_id IN ({marks}) '
            'ORDER BY formula_id, position',
            params,
        ).fetchall()
        if formula_ids else []
    )
    for row in rows:
        grouped.setdefault(row['formula_id'], []).append(dict(row))
    operators = load_operators(conn)
    quantity_map = bulk_entity_rows(
        conn,
        'quantity',
        'id, name, symbol',
        (
            token['quantity_id']
            for tokens in grouped.values()
            for token in tokens
            if token['token_kind'] == 'quantity'
        ),
    )
    constant_map = bulk_entity_rows(
        conn,
        'constant',
        'id, symbol',
        (
            token['constant_id']
            for tokens in grouped.values()
            for token in tokens
            if token['token_kind'] == 'constant'
        ),
    )
    result = {}
    for formula_id in formula_ids:
        try:
            tree = reduce_rpn_to_tree_preloaded(
                grouped.get(formula_id, []),
                operators,
                quantity_map,
                constant_map,
            )
            while tree.kind == 'operator' and tree.fixity == 'relational':
                tree = tree.children[0]
            dims = _node_dimensions(tree, quantity_dims, len(columns))
            result[formula_id] = dict(zip(columns, _rounded(dims)))
        except Exception:
            result[formula_id] = None
    return result


def build_dimension_symbol_triplet(conn):
    """(variable_map, unit_map, dim_map) for the dimension display."""
    quantity_map = dimension_quantity_ids(conn)
    by_id = (
        bulk_entity_rows(conn, 'quantity', 'id, symbol', quantity_map.values())
        if quantity_map else {}
    )
    unit_symbols = {
        row['id']: row['symbol']
        for row in conn.execute('SELECT id, symbol FROM unit')
    }
    variable_map, unit_map, dim_map = {}, {}, {}
    for symbol, quantity_id in quantity_map.items():
        row = by_id.get(quantity_id)
        variable_map[symbol] = (
            row['symbol'] if row and row['symbol'] else symbol
        )
        unit_map[symbol] = variable_map[symbol]
        dim_map[symbol] = symbol
        base = select_base_unit(conn, quantity_id, 'SI')
        if base is None:
            continue
        if base['kind'] == 'compound_unit':
            base_symbol = base.get('symbol_overwrite') or (
                format_compound_unit_symbol(
                    base['unit'],
                    unit_symbol=lambda unit_id: wrap_symbol_in_latex(
                        unit_symbols.get(unit_id, unit_id)
                    ),
                )
            )
        else:
            base_symbol = wrap_symbol_in_latex(base.get('symbol') or symbol)
        if base_symbol:
            unit_map[symbol] = base_symbol
    return variable_map, unit_map, dim_map


def _wrap_child(text, child, parent, index, bare):
    if child.kind != 'operator' or index in bare:
        return text
    if child.fixity == 'prefix':
        self_grouped = True
    else:
        try:
            bare_slots = template_bare_slots(
                child.latex_template or '',
                child.operator_id or '<template>',
            )
        except ValueError:
            bare_slots = []
        self_grouped = bool(bare_slots) and len(bare_slots) >= (
            child.arity or len(child.children)
        )
    if self_grouped:
        return text

    if child.precedence != parent.precedence:
        needs_parens = child.precedence < parent.precedence
    elif parent.fixity == 'postfix' or parent.associativity == 'none':
        needs_parens = True
    else:
        needs_parens = (
            parent.fixity == 'infix'
            and len(parent.children) == 2
            and (index == 1) == (parent.associativity == 'left')
        )
    if needs_parens:
        return '\\left(' + text + '\\right)'
    return text


def _latex_operator(node, locale):
    template = node.latex_template or ''
    if not template:
        raise ValueError(
            f'operator {node.operator_id!r} has no latex_template'
        )
    op_id = node.operator_id or '<template>'
    bare = template_bare_slots(template, op_id)

    if len(node.children) == 2 and node.arity == 2 and node.symbol is None:
        left, right = node.children
        left_latex = _wrap_child(
            _latex_node(left, locale), left, node, 0, bare
        )
        right_latex = _wrap_child(
            _latex_node(right, locale), right, node, 1, bare
        )
        if not left_latex or not right_latex:
            return left_latex or right_latex
        if left.kind == 'number' and right.kind == 'number':
            return f'{left_latex} \\times {right_latex}'
        if left.kind == 'number':
            space = '\\,' if right_latex.startswith('\\') else ''
            return f'{left_latex}{space}{right_latex}'
        if right.kind == 'number':
            space = (
                '\\,' if left.kind in ('constant', 'quantity') else ''
            )
            return f'{left_latex}{space}{right_latex}'
        return f'{left_latex} {right_latex}'

    operands = [
        _wrap_child(_latex_node(child, locale), child, node, index, bare)
        for index, child in enumerate(node.children)
    ]
    infos = [_operand_info(child) for child in node.children]
    slots = template_arity(template, op_id)
    if len(operands) <= slots:
        return render_template(template, operands, infos, op_id)
    latex = render_template(template, operands[:slots], infos[:slots], op_id)
    for extra, info in zip(operands[slots:], infos[slots:]):
        latex += render_template(
            template,
            [''] * (slots - 1) + [extra],
            [operand_info('operator')] * (slots - 1) + [info],
            op_id,
        )
    return latex


def _latex_node(node, locale='en-us'):
    if node.kind == 'quantity':
        symbol = localise(node.symbol_overwrite or '', locale) or node.symbol or ''
        if not symbol:
            return ''
        return with_subscript(symbol, localise(node.label or '', locale))
    if node.kind == 'constant':
        return node.symbol or node.constant_id
    if node.kind == 'number':
        if node.value is None:
            return '?'
        if node.value < 0:
            sign, value = '-', abs(node.value)
        else:
            sign, value = '', node.value
        if (integer := as_int(value)) is not None:
            return f'{sign}{integer}'
        try:
            fraction = Fraction(value).limit_denominator(100)
        except (ValueError, ZeroDivisionError, OverflowError):
            return sign + format_dimension_number(value)
        if fraction.numerator == 1 and 1 < fraction.denominator < 20:
            return sign + f'\\frac{{1}}{{{fraction.denominator}}}'
        return sign + format_dimension_number(value)
    if node.kind == 'operator':
        return _latex_operator(node, locale)
    raise ValueError(f'cannot render node: {node!r}')


def render_formulas_latex_batched(conn, formula_ids, locale='en-us'):
    formula_ids = list(dict.fromkeys(formula_ids))
    if not formula_ids:
        return {}
    marks, params = in_clause(formula_ids)
    tokens_by_formula = {formula_id: [] for formula_id in formula_ids}
    rows = conn.execute(
        f'SELECT * FROM formula_token WHERE formula_id IN ({marks}) '
        'ORDER BY formula_id, position',
        params,
    ).fetchall()
    for row in rows:
        tokens_by_formula.setdefault(row['formula_id'], []).append(dict(row))
    operators = load_operators(conn)
    all_tokens = [
        token for tokens in tokens_by_formula.values() for token in tokens
    ]
    quantity_ids = {
        token['quantity_id'] for token in all_tokens
        if token.get('token_kind') == 'quantity' and token.get('quantity_id')
    }
    constant_ids = {
        token['constant_id'] for token in all_tokens
        if token.get('token_kind') == 'constant' and token.get('constant_id')
    }
    quantity_map = bulk_entity_rows(
        conn, 'quantity', 'id, name, symbol', quantity_ids
    )
    constant_map = bulk_entity_rows(conn, 'constant', 'id, symbol', constant_ids)
    latex_by_id = {}
    for formula_id in formula_ids:
        try:
            tree = reduce_rpn_to_tree_preloaded(
                tokens_by_formula.get(formula_id, []),
                operators,
                quantity_map,
                constant_map,
            )
            latex_by_id[formula_id] = (
                _latex_node(tree, locale) if tree is not None else ''
            )
        except Exception as exc:
            logger.warning('formula %s: %s', formula_id, exc)
            latex_by_id[formula_id] = ''
    return latex_by_id


def render_formula_latex(conn, formula_id, locale='en-us'):
    return render_formulas_latex_batched(conn, [formula_id], locale).get(
        formula_id, ''
    )


def render_tokens_latex(conn, tokens, locale='en-us'):
    """Render LaTeX for in-memory token dicts (e.g. parsed from pasted SQL)."""
    if not tokens:
        return ''
    operators = load_operators(conn)
    quantity_map = bulk_entity_rows(
        conn,
        'quantity',
        'id, name, symbol',
        [
            token.get('quantity_id') for token in tokens
            if token.get('token_kind') == 'quantity'
        ],
    )
    constant_map = bulk_entity_rows(
        conn,
        'constant',
        'id, symbol',
        [
            token.get('constant_id') for token in tokens
            if token.get('token_kind') == 'constant'
        ],
    )
    tree = reduce_rpn_to_tree_preloaded(
        tokens, operators, quantity_map, constant_map
    )
    return _latex_node(tree, locale) if tree is not None else ''


def _empty_preview(error=''):
    return {
        'tokens': [],
        'latex': '',
        'dim_latex': '',
        'variables': [],
        'error': error,
    }


def _preview_variables(conn, tokens, overrides):
    quantity_rows = bulk_entity_rows(
        conn,
        'quantity',
        'id, name, symbol, hidden',
        [
            token['quantity_id'] for token in tokens
            if token['token_kind'] == 'quantity'
        ],
    )
    variables = []
    for token in tokens:
        if token['token_kind'] != 'quantity':
            continue
        quantity_row = quantity_rows.get(token['quantity_id'])
        if quantity_row is None:
            raise ValueError(f"unknown quantity: {token['quantity_id']!r}")
        if quantity_row.get('hidden'):
            continue
        key = quantity_token_key(
            token['quantity_id'], token.get('label'), token['pos']
        )
        override = (overrides or {}).get(key) or {}
        variables.append({
            'id': token['quantity_id'],
            'alias': token.get('label') or '',
            'pos': token['pos'],
            'key': key,
            'symbol': quantity_row['symbol'],
            'name': quantity_row['name'],
            'symbol_overwrite': override.get('symbol', ''),
            'name_overwrite': override.get('name', ''),
        })
    return variables


def parse_and_preview_equation(
    conn,
    equation,
    locale='en-us',
    dim_caches=None,
    overrides=None,
    dim_mode='dim',
):
    try:
        tokens = parse_equation(conn, equation)
    except ValueError as exc:
        return _empty_preview(str(exc))
    if not tokens:
        return _empty_preview()

    for position, token in enumerate(tokens, start=1):
        if token['token_kind'] != 'quantity':
            continue
        token['pos'] = position
        key = quantity_token_key(
            token['quantity_id'], token.get('label'), position
        )
        override = (overrides or {}).get(key) or {}
        if override.get('symbol'):
            token['symbol_overwrite'] = override['symbol']
        if override.get('label'):
            token['label'] = override['label']

    try:
        tree = reduce_rpn_to_tree(conn, tokens)
    except ValueError as exc:
        return {
            'tokens': tokens,
            'latex': '',
            'dim_latex': '',
            'variables': [],
            'error': str(exc),
        }

    if dim_caches is None:
        dim_caches = dict(zip(
            ('var', 'unit', 'dim'),
            build_dimension_symbol_triplet(conn),
        ))
    try:
        dims = compute_rpn_dimensions(conn, tokens)
    except Exception as exc:
        return {
            'tokens': tokens,
            'latex': _latex_node(tree, locale),
            'dim_latex': 'ERROR',
            'variables': _preview_variables(conn, tokens, overrides),
            'error': str(exc),
        }

    dim_latex = format_dimensions_latex(
        *dims,
        symbols=dimension_symbols(conn),
        variable_symbols=dim_caches.get('var', {}),
        unit_symbols=dim_caches.get('unit', {}),
        dim_symbols=dim_caches.get('dim', {}),
        mode=dim_mode,
    )
    return {
        'tokens': tokens,
        'latex': _latex_node(tree, locale),
        'dim_latex': dim_latex,
        'variables': _preview_variables(conn, tokens, overrides),
        'error': '',
    }
