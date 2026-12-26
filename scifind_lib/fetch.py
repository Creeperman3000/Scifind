from dataclasses import dataclass, field
from itertools import groupby

from scifind_lib.db import in_clause, keyed_rows
from scifind_lib.formula import (
    dimension_columns,
    dimension_quantity_ids,
    dimension_symbols,
    filter_ops,
)
from scifind_lib.i18n import localise
from scifind_lib.tree import topic_tree_order
from scifind_lib.units import compound_unit_slug
from scifind_lib.util import eval_dim_expr, parse_int_or, safe_json_list

MIN_DIFFICULTY = 1
MAX_DIFFICULTY = 10
_AND_OR = ('and', 'or')
_NAME_EN = "json_extract(name, '$.en-us') AS name_en"
_DESC_EN = "json_extract(description, '$.en-us') AS description_en"


def _one(conn, table, row_id):
    return conn.execute(
        f'SELECT *, {_NAME_EN}, {_DESC_EN} FROM {table} WHERE id = ?',
        (row_id,),
    ).fetchone()


def _all(conn, sql, params=()):
    return conn.execute(sql, params).fetchall()


def _first(conn, sql, params=()):
    return conn.execute(sql, params).fetchone()


@dataclass
class QuantityFilter:
    topic_ids: list = field(default_factory=list)
    topic_ids_provided: bool = False
    exclude_all: bool = False
    quantity_ids: list = field(default_factory=list)
    quantity_mode: str = 'and'
    diff_min: int = MIN_DIFFICULTY
    diff_max: int = MAX_DIFFICULTY
    dimension_filter: dict = field(default_factory=dict)
    dim_mode: str = 'and'
    base_quantity_only: bool = False

    @property
    def has_dimension_filter(self) -> bool:
        return any(
            dim.get('val') is not None
            for dim in self.dimension_filter.values()
        )


def parse_csv_string(value):
    return [part.strip() for part in value.split(',') if part.strip()]


def _parse_mode(value):
    return value if value in _AND_OR else 'and'


def _dim_val(args, symbol, operators):
    for op in operators:
        value = eval_dim_expr(args.get(f'{symbol}_{op}'))
        if value is not None:
            return op, value
    return operators[0] if operators else 'eq', None


def parse_filter_state(args, conn):
    operators = filter_ops(conn)
    dimension_filter = {
        symbol: dict(zip(('op', 'val'), _dim_val(args, symbol, operators)))
        for symbol in dimension_symbols(conn)
    }
    topics_raw = args.get('topics')
    return QuantityFilter(
        topic_ids=parse_csv_string(topics_raw) if topics_raw is not None else [],
        topic_ids_provided=topics_raw is not None,
        exclude_all=args.get('exclude_all') == '1',
        quantity_ids=parse_csv_string(args.get('qty', '')),
        quantity_mode=_parse_mode(args.get('qty_mode', 'and')),
        diff_min=parse_int_or(args.get('difficulty_min'), MIN_DIFFICULTY),
        diff_max=parse_int_or(args.get('difficulty_max'), MAX_DIFFICULTY),
        dimension_filter=dimension_filter,
        dim_mode=_parse_mode(args.get('dim_mode', 'and')),
        base_quantity_only=args.get('base_only') == '1',
    )


def fetch_formula_quantity_constant_tokens(conn):
    """Return {formula_id: [(position, token_kind, identifier), ...]}."""
    rows = _all(
        conn,
        'SELECT formula_id, position, token_kind, quantity_id, constant_id '
        'FROM formula_token '
        "WHERE token_kind IN ('quantity', 'constant') "
        'ORDER BY formula_id, position',
    )
    tokens_by_formula = {}
    for row in rows:
        formula_id = row['formula_id']
        identifier = (
            row['quantity_id'] if row['token_kind'] == 'quantity'
            else row['constant_id']
        )
        tokens_by_formula.setdefault(formula_id, []).append(
            (row['position'], row['token_kind'], identifier)
        )
    return tokens_by_formula


def fetch_formula(conn, formula_id):
    return _one(conn, 'formula', formula_id)


def fetch_formula_relations(conn, formula_id):
    return _all(
        conn,
        """
        SELECT fr.relation_type, fr.related_id, f2.name AS name,
               json_extract(f2.name, '$.en-us') AS related_name
        FROM formula_relation fr
        JOIN formula f2 ON f2.id = fr.related_id
        WHERE fr.formula_id = ?
        ORDER BY fr.relation_type
        """,
        (formula_id,),
    )


def fetch_formula_token_quantities(conn, formula_id):
    return _all(
        conn,
        """
        SELECT ft.*,
               q.symbol AS quantity_symbol, q.name AS quantity_name,
               c.symbol AS constant_symbol, c.unit AS constant_unit,
               c.name AS constant_name,
               rq.id AS related_quantity_id,
               rq.name AS related_quantity_name,
               rq.symbol AS related_quantity_symbol
        FROM formula_token ft
        LEFT JOIN quantity q ON q.id = ft.quantity_id
        LEFT JOIN constant c ON c.id = ft.constant_id
        LEFT JOIN quantity rq ON rq.id = c.quantity_id
        WHERE ft.formula_id = ? AND (q.id IS NULL OR q.hidden = 0)
        ORDER BY ft.position
        """,
        (formula_id,),
    )


_SEARCH_META_SQL = {
    'formula': (
        'SELECT id, name, json_extract(name, \'$.en-us\') AS name_en, '
        'topic, difficulty FROM formula WHERE id IN ({})'
    ),
    'quantity': (
        'SELECT id, name, symbol, topic, difficulty '
        'FROM quantity WHERE id IN ({})'
    ),
    'unit': (
        'SELECT u.id, u.name, u.symbol, u.quantity_id, '
        'q.topic AS quantity_topic, q.difficulty AS quantity_difficulty '
        'FROM unit u LEFT JOIN quantity q ON q.id = u.quantity_id '
        'WHERE u.id IN ({})'
    ),
    'constant': (
        'SELECT c.id, c.name, c.symbol, c.difficulty, '
        'q.topic AS quantity_topic '
        'FROM constant c LEFT JOIN quantity q ON q.id = c.quantity_id '
        'WHERE c.id IN ({})'
    ),
}


def fetch_search_meta(conn, hits):
    """``{kind: {id: row}}`` for the kinds present in search hits, one query each."""
    kinds = {hit[0] for hit in hits}
    return {
        kind: keyed_rows(
            conn,
            _SEARCH_META_SQL[kind],
            [hit[1] for hit in hits if hit[0] == kind],
        )
        for kind in kinds
        if kind in _SEARCH_META_SQL
    }


def _quantity_rows(conn, from_join, where='', params=()):
    columns = ', '.join(f'q.{name}' for name in dimension_columns(conn))
    rows = _all(
        conn,
        f'SELECT DISTINCT q.id, q.name, q.symbol, {_NAME_EN}, q.topic, '
        f'q.difficulty, {columns} FROM {from_join} {where}',
        params,
    )
    base_order = {
        quantity_id: index
        for index, quantity_id in enumerate(dimension_quantity_ids(conn).values())
    }
    return sorted(
        rows,
        key=lambda row: (
            base_order.get(row['id'], len(base_order)),
            row['id'],
        ),
    )


def fetch_formula_quantities(conn, formula_id):
    return _quantity_rows(
        conn,
        'formula_token ft JOIN quantity q ON q.id = ft.quantity_id',
        'WHERE ft.formula_id = ?',
        (formula_id,),
    )


def fetch_quantity(conn, quantity_id):
    return _one(conn, 'quantity', quantity_id)


def fetch_quantity_units(conn, quantity_id):
    return _all(
        conn,
        """
        SELECT u.*, json_extract(u.name, '$.en-us') AS name_en
        FROM unit u
        WHERE u.quantity_id = ?
        ORDER BY u.is_base DESC,
                 CASE u.system WHEN 'SI' THEN 0 WHEN 'CGS' THEN 1
                               WHEN 'Imperial' THEN 2 ELSE 3 END,
                 u.id
        """,
        (quantity_id,),
    )


def fetch_quantity_formulas(conn, quantity_id):
    primary, non_primary = fetch_quantity_formulas_by_side(conn, quantity_id)
    return primary + non_primary


def fetch_quantity_formulas_by_side(conn, quantity_id):
    """Return (primary, non-primary) formulas; primary has the quantity left of the first comparison."""
    op_meta = {
        row['id']: (row['arity'], row['type'] == 'relational')
        for row in conn.execute('SELECT id, arity, type FROM operator')
    }

    def left_of_first_comparison(token_rows):
        stack = []
        for row in token_rows:
            if row['token_kind'] != 'operator':
                stack.append(
                    {row['quantity_id']}
                    if row['token_kind'] == 'quantity' else set()
                )
                continue
            meta = op_meta.get(row['operator_id'])
            if meta is None:
                continue
            arity, is_comparison = meta
            if is_comparison:
                return set(stack[-arity]) if len(stack) >= arity else set()
            if len(stack) >= arity:
                merged = set().union(*stack[-arity:])
                del stack[-arity:]
                stack.append(merged)
        return set()

    rows = _all(
        conn,
        f"""
        SELECT f.id, f.name, {_NAME_EN}, f.topic, f.difficulty,
               ft.token_kind, ft.quantity_id, ft.operator_id
        FROM formula f
        JOIN formula_token ft ON ft.formula_id = f.id
        WHERE f.id IN (
            SELECT DISTINCT formula_id
            FROM formula_token
            WHERE quantity_id = ? AND token_kind = 'quantity'
        )
        ORDER BY f.topic, f.difficulty, f.id, ft.position
        """,
        (quantity_id,),
    )
    primary_out, non_primary_out = [], []
    for formula_id, token_group in groupby(rows, key=lambda row: row['id']):
        token_rows = list(token_group)
        header = token_rows[0]
        formula = {
            'id': formula_id,
            'name': header['name'],
            'name_en': header['name_en'],
            'topic': header['topic'],
            'difficulty': header['difficulty'],
        }
        target = (
            primary_out
            if quantity_id in left_of_first_comparison(token_rows)
            else non_primary_out
        )
        target.append(formula)
    return primary_out, non_primary_out


def fetch_quantity_related_formulas(conn, quantity_id):
    return _all(
        conn,
        """
        SELECT DISTINCT f.id, f.name,
               json_extract(f.name, '$.en-us') AS name_en,
               fr.relation_type
        FROM formula_relation fr
        JOIN formula f ON f.id = fr.related_id
        JOIN formula_token ft ON ft.formula_id = f.id
        WHERE ft.quantity_id = ?
        ORDER BY fr.relation_type, f.id
        """,
        (quantity_id,),
    )


def fetch_quantities_by_ids(conn, quantity_ids):
    rows = keyed_rows(
        conn,
        'SELECT id, name FROM quantity WHERE id IN ({})',
        quantity_ids,
    )
    return {row_id: row['name'] for row_id, row in rows.items()}


def fetch_unit(conn, unit_id):
    return _first(
        conn,
        """
        SELECT u.*,
               json_extract(q.name, '$.en-us') AS quantity_name,
               q.topic,
               json_extract(u.name, '$.en-us') AS name_en
        FROM unit u
        JOIN quantity q ON q.id = u.quantity_id
        WHERE u.id = ?
        """,
        (unit_id,),
    )


def fetch_si_prefixes(conn):
    """All SI prefixes, largest exponent first; id is the exponent as a string."""
    return _all(
        conn,
        'SELECT id, name, symbol FROM si_prefix '
        'ORDER BY CAST(id AS INTEGER) DESC',
    )


def fetch_all_quantities(conn):
    """All quantities with dimension columns, base first; hidden rows excluded."""
    return _quantity_rows(conn, 'quantity q', 'WHERE q.hidden = 0')


def fetch_formulas_with_quantities(conn, quantity_ids, mode='and'):
    """Formula ids referencing ANY ("or") or ALL ("and") of the quantity ids."""
    if not quantity_ids:
        return None
    placeholders, params = in_clause(quantity_ids)
    base = (
        'FROM formula_token '
        "WHERE token_kind = 'quantity' "
        f'AND quantity_id IN ({placeholders})'
    )
    if mode == 'or':
        rows = _all(conn, f'SELECT DISTINCT formula_id {base}', params)
    else:
        rows = _all(
            conn,
            f'SELECT formula_id, COUNT(DISTINCT quantity_id) AS match_count '
            f'{base} GROUP BY formula_id HAVING match_count = ?',
            params + (len(set(quantity_ids)),),
        )
    return {row['formula_id'] for row in rows}


def fetch_all_constants(conn):
    return _all(conn, 'SELECT id, name, symbol FROM constant ORDER BY id')


def fetch_constant(conn, constant_id):
    return _first(
        conn,
        """
        SELECT c.*, rq.topic,
               json_extract(c.name, '$.en-us') AS name_en,
               json_extract(c.description, '$.en-us') AS description_en,
               rq.id AS related_quantity_id,
               rq.name AS related_quantity_name,
               rq.symbol AS related_quantity_symbol
        FROM constant c
        LEFT JOIN quantity rq ON rq.id = c.quantity_id
        WHERE c.id = ?
        """,
        (constant_id,),
    )


def fetch_constant_formulas(conn, constant_id):
    return _all(
        conn,
        """
        SELECT DISTINCT f.id, f.name,
               json_extract(f.name, '$.en-us') AS name_en,
               f.topic AS topic, f.difficulty
        FROM formula_token ft
        JOIN formula f ON f.id = ft.formula_id
        WHERE ft.token_kind = 'constant' AND ft.constant_id = ?
        ORDER BY f.topic, f.difficulty, f.id
        """,
        (constant_id,),
    )


def fetch_quantity_constants(conn, quantity_id):
    return _all(
        conn,
        'SELECT c.id, c.name, c.symbol, c.value, c.quantity_id, c.unit '
        'FROM constant c WHERE c.quantity_id = ? ORDER BY c.id',
        (quantity_id,),
    )


def fetch_all_operators(conn):
    return _all(
        conn,
        'SELECT id, symbol, aliases, arity, precedence, associativity, type, '
        'latex_template, dim_spec FROM operator '
        'ORDER BY type, precedence DESC, id',
    )


def fetch_all_formulas(conn):
    return _all(
        conn,
        """
        SELECT f.id, f.name,
               json_extract(f.name, '$.en-us') AS name_en,
               f.topic AS topic, f.difficulty
        FROM formula f
        ORDER BY f.topic, f.difficulty, f.id
        """,
    )


def _topic_diff_where(alias, topic_ids, diff_min, diff_max, extra=()):
    where, params = list(extra), []
    if topic_ids:
        marks, values = in_clause(list(topic_ids))
        where.append(f'{alias}.topic IN ({marks})')
        params.extend(values)
    if diff_min is not None and diff_max is not None:
        where.append(f'{alias}.difficulty BETWEEN ? AND ?')
        params.extend([diff_min, diff_max])
    return where, params


def fetch_formulas_filtered(conn, topic=None, diff_min=None, diff_max=None, topic_ids=None):
    ids = topic_ids or ([topic] if topic else None)
    where, params = _topic_diff_where('f', ids, diff_min, diff_max)
    sql = (
        "SELECT f.id, f.name, json_extract(f.name, '$.en-us') AS name_en, "
        'f.topic, f.difficulty FROM formula f'
    )
    if where:
        sql += ' WHERE ' + ' AND '.join(where)
    return _all(conn, sql + ' ORDER BY f.topic, f.difficulty, f.id', params)


def fetch_quantities_filtered(conn, topic_ids=None, diff_min=None, diff_max=None, include_hidden=False):
    extra = [] if include_hidden else ['q.hidden = 0']
    where, params = _topic_diff_where('q', topic_ids, diff_min, diff_max, extra)
    clause = f"WHERE {' AND '.join(where)}" if where else ''
    return _quantity_rows(conn, 'quantity q', clause, params)


def fetch_units_with_quantity(conn, quantity_id=None):
    base = (
        "SELECT u.*, json_extract(q.name, '$.en-us') AS quantity_name "
        'FROM unit u JOIN quantity q ON q.id = u.quantity_id'
    )
    if quantity_id:
        return _all(
            conn,
            f'{base} WHERE u.quantity_id = ? '
            'ORDER BY u.is_base DESC, u.system, u.id',
            (quantity_id,),
        )
    return _all(
        conn,
        f'{base} ORDER BY q.id, u.is_base DESC, u.system, u.id',
    )


def fetch_compound_units(conn, quantity_id, only_non_base=False):
    sql = 'SELECT * FROM compound_unit WHERE quantity_id = ?'
    if only_non_base:
        sql += ' AND is_base = 0'
    return [
        dict(
            row,
            id=compound_unit_slug(row['quantity_id'], row['unit']),
            kind='compound_unit',
        )
        for row in _all(conn, sql, (quantity_id,))
    ]


def fetch_detail_items(conn, tokens):

    def ids_for(kind, field_name):
        return {
            tok[field_name] for tok in tokens
            if tok.get('token_kind') == kind
        }

    qrows = keyed_rows(
        conn,
        'SELECT id, name, symbol, hidden FROM quantity WHERE id IN ({})',
        ids_for('quantity', 'quantity_id'),
    )
    crows = keyed_rows(
        conn,
        """
        SELECT c.id, c.name, c.symbol, c.unit,
               rq.id AS related_quantity_id,
               rq.name AS related_quantity_name,
               rq.symbol AS related_quantity_symbol
        FROM constant c
        LEFT JOIN quantity rq ON rq.id = c.quantity_id
        WHERE c.id IN ({})
        """,
        ids_for('constant', 'constant_id'),
    )
    items = []
    for tok in tokens:
        kind = tok.get('token_kind')
        if kind == 'quantity':
            quantity_id = tok['quantity_id']
            qrow = qrows.get(quantity_id)
            if not qrow or qrow.get('hidden'):
                continue
            items.append({
                'quantity_id': quantity_id,
                'quantity_symbol': qrow['symbol'],
                'quantity_name': qrow['name'],
                'symbol_overwrite': tok.get('symbol_overwrite') or '',
                'name_overwrite': tok.get('name_overwrite') or '',
                'label': tok.get('label') or '',
            })
        elif kind == 'constant':
            crow = crows.get(tok['constant_id'])
            if crow:
                items.append({
                    'constant_id': tok['constant_id'],
                    'constant_symbol': crow['symbol'],
                    'constant_name': crow['name'],
                    'related_quantity_id': crow['related_quantity_id'] or '',
                    'related_quantity_name': crow['related_quantity_name'],
                    'related_quantity_symbol': (
                        crow['related_quantity_symbol'] or ''
                    ),
                    'constant_unit': crow['unit'],
                })
    return items


def unit_is_base(conn, unit_id):
    return bool(unit_id) and _first(
        conn,
        'SELECT 1 FROM unit WHERE id = ? AND is_base = 1 LIMIT 1',
        (unit_id,),
    ) is not None


def fetch_prefixable_base_units(conn):
    ids = {
        row['id']
        for row in _all(conn, "SELECT id FROM unit WHERE is_base = 1 AND system = 'SI'")
    }
    for row in _all(
        conn,
        "SELECT unit FROM compound_unit WHERE is_base = 1 AND system = 'SI'",
    ):
        ids.update(
            entry['unit']
            for entry in safe_json_list(row['unit'])
            if isinstance(entry, dict) and entry.get('unit')
        )
    return ids


def fetch_si_prefix_map(conn, field='symbol', locale='en-us'):
    return {
        int(prefix['id']): localise(prefix[field], locale)
        for prefix in fetch_si_prefixes(conn)
    }


DEFAULT_LOCALE = 'en-us'
SEARCHABLE_LOCALES = ('cs-cz', 'en-us', 'en-uk')
_SEARCH_SOURCES = (
    ('formula', 'formula', None, ()),
    ('quantity', 'quantity', 'symbol', ('hidden = 0',)),
    ('unit', 'unit', 'symbol', ()),
    ('constant', 'constant', 'symbol', ()),
)


def search_entities(conn, query, limit=30, locale=DEFAULT_LOCALE):
    if not query or not query.strip():
        return []
    needle = query.strip().lower()
    escaped = (
        needle.replace('\\', '\\\\')
        .replace('%', '\\%')
        .replace('_', '\\_')
    )
    like_pattern = f'%{escaped}%'
    locale_clauses = [
        f"LOWER(json_extract(name, '$.{code}')) LIKE ? ESCAPE '\\'"
        for code in SEARCHABLE_LOCALES
    ]
    union_parts, params = [], []
    for table, kind, symbol_column, extra_clauses in _SEARCH_SOURCES:
        conditions = locale_clauses + ["LOWER(id) LIKE ? ESCAPE '\\'"]
        if symbol_column:
            conditions.append(f"LOWER({symbol_column}) LIKE ? ESCAPE '\\'")
        where = f"({' OR '.join(conditions)})"
        if extra_clauses:
            where += ' AND ' + ' AND '.join(extra_clauses)
        union_parts.append(
            f"SELECT id, '{kind}' AS kind, name AS raw_name "
            f'FROM {table} WHERE {where}'
        )
        params.extend([like_pattern] * len(conditions))
    rows = conn.execute(
        f"SELECT * FROM ({' UNION ALL '.join(union_parts)})",
        params,
    ).fetchall()
    hits = [
        (row['kind'], row['id'], localise(row['raw_name'], locale))
        for row in rows
    ]
    hits.sort(key=lambda hit: (hit[2].strip().lower() != needle, len(hit[2])))
    return hits[:limit] if limit is not None else hits


_BASE_SORT_KEYS = ('id', 'name', 'diff_asc', 'diff_desc', 'topic_tree', 'topic_alpha')
FORMULA_SORT_KEYS = _BASE_SORT_KEYS + ('qty',)
QUANTITY_SORT_KEYS = _BASE_SORT_KEYS
SEARCH_SORT_KEYS = ('relevance', 'id', 'name', 'diff_asc', 'diff_desc', 'qty')
DEFAULT_FORMULA_SORT = 'id'
DEFAULT_QUANTITY_SORT = 'id'
DEFAULT_SEARCH_SORT = 'relevance'
UNKNOWN_TREE_SORT_KEY = float('inf')


def normalize_sort(sort_key, allowed, default):
    return sort_key if sort_key in allowed else default


def _difficulty_key(diff, sort_key, *tail):
    return (diff if sort_key == 'diff_asc' else -diff, *tail)


def sort_entities(conn, rows, sort_key, allowed, locale='en-us'):
    sort_key = normalize_sort(sort_key, allowed, 'id')
    rows = [row if isinstance(row, dict) else dict(row) for row in rows]
    if sort_key == 'name':
        return sorted(
            rows,
            key=lambda row: (localise(row['name'], locale).lower(), row['id']),
        )
    if sort_key in ('diff_asc', 'diff_desc'):
        return sorted(
            rows,
            key=lambda row: _difficulty_key(
                row.get('difficulty') or 0, sort_key, row['id']
            ),
        )
    if sort_key == 'topic_alpha':
        return sorted(
            rows,
            key=lambda row: (row.get('topic') or '', row['id']),
        )
    if sort_key == 'topic_tree':
        order = topic_tree_order(conn)
        return sorted(
            rows,
            key=lambda row: (
                order.get(row.get('topic') or '', UNKNOWN_TREE_SORT_KEY),
                row.get('topic') or '',
                row['id'],
            ),
        )
    if sort_key == 'qty':
        tokens = fetch_formula_quantity_constant_tokens(conn)
        return sorted(
            rows,
            key=lambda row: (tokens.get(row['id'], []), row['id']),
        )
    return sorted(rows, key=lambda row: row['id'])


def sort_formulas(conn, rows, sort_key, locale='en-us'):
    return sort_entities(conn, rows, sort_key, FORMULA_SORT_KEYS, locale)


def sort_quantities(conn, rows, sort_key, locale='en-us'):
    return sort_entities(conn, rows, sort_key, QUANTITY_SORT_KEYS, locale)


def sort_search_rows(conn, rows, sort_key, locale='en-us', meta_by_kind=None):
    sort_key = normalize_sort(sort_key, SEARCH_SORT_KEYS, DEFAULT_SEARCH_SORT)
    if sort_key == 'relevance':
        return list(rows)
    if sort_key == 'id':
        return sorted(rows, key=lambda row: (row[0], row[1]))
    if sort_key == 'name':
        return sorted(
            rows,
            key=lambda row: ((row[2] or row[1]).lower(), row[0], row[1]),
        )
    if meta_by_kind is None:
        meta_by_kind = fetch_search_meta(conn, rows)
    if sort_key in ('diff_asc', 'diff_desc'):
        def diff_key(row):
            kind, entity_id = row[0], row[1]
            meta = meta_by_kind.get(kind, {}).get(entity_id) or {}
            diff = meta.get('difficulty') or meta.get('quantity_difficulty') or 0
            return _difficulty_key(diff, sort_key, kind, entity_id)

        return sorted(rows, key=diff_key)

    tokens = fetch_formula_quantity_constant_tokens(conn)

    def qty_key(row):
        kind, entity_id = row[0], row[1]
        meta = meta_by_kind.get(kind, {}).get(entity_id) or {}
        if kind == 'formula':
            parts = [
                f'{position:06d} {token_kind} {identifier}'
                for position, token_kind, identifier in tokens.get(entity_id, [])
            ]
        elif kind == 'quantity' or (kind == 'unit' and meta.get('quantity_id')):
            quantity_id = meta['quantity_id'] if kind == 'unit' else entity_id
            parts = [f'quantity {quantity_id}']
        else:
            parts = []
        return parts, kind, entity_id

    return sorted(rows, key=qty_key)
