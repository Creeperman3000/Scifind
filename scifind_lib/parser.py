from dataclasses import dataclass, field
from typing import Optional

from scifind_lib.db import keyed_rows
from scifind_lib.operators import alias_to_id_map, load_operators


def quantity_token_key(quantity_id, label, pos):
    """Stable key linking a quantity token to its per-occurrence overrides."""
    return f"{quantity_id}|{label or ''}|{pos}"


def check_equation_length(equation, max_length):
    """Return (equation, error) enforcing a max length (shared web/CLI rule)."""
    if len(equation or '') > max_length:
        return None, f'equation exceeds {max_length} characters'
    return equation, None


def _scan_number(equation, pos, length):
    """Scan a float literal at equation[pos]; return (token, next_pos)."""
    end, seen_dot, seen_exp = pos, False, False
    while end < length:
        char = equation[end]
        if char.isdigit():
            end += 1
        elif char == '.' and not (seen_dot or seen_exp):
            seen_dot, end = True, end + 1
        elif char in 'eE' and not seen_exp:
            seen_exp, end = True, end + 1
            if end < length and equation[end] in '+-':
                end += 1
        else:
            break
    try:
        value = float(equation[pos:end])
    except ValueError as exc:
        raise ValueError(f'bad number: {equation[pos:end]!r}') from exc
    return {'token_kind': 'number', 'value': value}, end


def _scan_word(equation, pos, length):
    """Scan an identifier at equation[pos]; return (word, alias, next_pos)."""
    end = pos
    while end < length and (equation[end].isalnum() or equation[end] == '_'):
        end += 1
    word, alias = equation[pos:end], None
    if end < length and equation[end] == '[':
        close = equation.find(']', end + 1)
        if close == -1:
            raise ValueError(f'unterminated alias for {word!r}')
        alias, end = equation[end + 1:close] or None, close + 1
    return word, alias, end


def parse_equation(conn, equation):
    operators = load_operators(conn)
    quantity_ids = {row['id'] for row in conn.execute('SELECT id FROM quantity')}
    constant_ids = {row['id'] for row in conn.execute('SELECT id FROM constant')}
    alias_to_id = alias_to_id_map(operators)
    max_width = max((len(spelling) for spelling in alias_to_id), default=1)
    if not (equation or '').strip():
        return []

    position, length, tokens, expect_operand = 0, len(equation), [], True

    def emit_op(operator_id):
        nonlocal expect_operand
        if expect_operand and operators[operator_id].fixity == 'postfix':
            raise ValueError(f'operator {operator_id!r} needs a left operand')
        tokens.append({'token_kind': 'operator', 'operator_id': operator_id})
        expect_operand = operators[operator_id].fixity != 'postfix'

    while position < length:
        char = equation[position]
        if char.isspace():
            position += 1
            continue
        if char.isdigit() or (
            char == '.' and equation[position + 1:position + 2].isdigit()
        ):
            token, position = _scan_number(equation, position, length)
            tokens.append(token)
            expect_operand = False
            continue
        if char.isalpha() or char == '_':
            word, alias, position = _scan_word(equation, position, length)
            if (operator_id := alias_to_id.get(word)) is not None:
                if alias is not None:
                    raise ValueError(f'operator {word} cannot have an alias')
                emit_op(operator_id)
                continue
            kind = (
                'quantity' if word in quantity_ids
                else 'constant' if word in constant_ids
                else None
            )
            if kind is None:
                raise ValueError(f'unknown identifier: {word!r}')
            token = {'token_kind': kind, f'{kind}_id': word}
            if alias:
                token['label'] = alias
            tokens.append(token)
            expect_operand = False
            continue
        if char in '()':
            tokens.append({'token_kind': 'paren', 'paren': char})
            position, expect_operand = position + 1, char == '('
            continue
        for width in range(min(max_width, length - position), 0, -1):
            spelling = equation[position:position + width]
            if spelling in alias_to_id:
                emit_op(alias_to_id[spelling])
                position += width
                break
        else:
            raise ValueError(
                f'unexpected character: {char!r} at position {position}'
            )
    return _infix_to_rpn(tokens, operators)


def _emit_op(stack, output):
    output.append({'token_kind': 'operator', 'operator_id': stack.pop()['id']})


def _cascade_completed(stack, output, operators):
    while stack and stack[-1]['kind'] == 'op':
        operator = operators[stack[-1]['id']]
        if operator.fixity != 'prefix':
            break
        stack[-1]['nargs'] += 1
        if stack[-1]['nargs'] < operator.arity:
            break
        _emit_op(stack, output)


def _infix_to_rpn(tokens, operators):
    output, stack, expect_operand = [], [], True

    def done(token=None):
        nonlocal expect_operand
        if token is not None:
            output.append(token)
        _cascade_completed(stack, output, operators)
        expect_operand = False

    for token in tokens:
        kind = token['token_kind']
        if kind in ('number', 'quantity', 'constant'):
            done(token)
            continue
        if kind == 'paren':
            if token['paren'] == '(':
                stack.append({'kind': 'paren', 'out_len': len(output)})
                expect_operand = True
                continue
            while stack and stack[-1]['kind'] != 'paren':
                _emit_op(stack, output)
            if not stack:
                raise ValueError("unmatched ')'")
            if len(output) == stack.pop()['out_len']:
                raise ValueError('empty parentheses')
            done()
            continue
        operator_id = token['operator_id']
        operator = operators.get(operator_id)
        if operator is None:
            raise ValueError(f'unknown operator: {operator_id!r}')
        if operator.fixity == 'postfix':
            if expect_operand:
                raise ValueError(
                    f'operator {operator_id!r} needs a left operand'
                )
            done({'token_kind': 'operator', 'operator_id': operator_id})
            continue
        if operator.fixity == 'prefix':
            stack.append({'kind': 'op', 'id': operator_id, 'nargs': 0})
            expect_operand = True
            continue
        if expect_operand:
            raise ValueError(
                f"operator {operator_id!r} needs a left operand; "
                f"use 'drop {operator_id} ...' for a blank slot"
            )
        while stack and stack[-1]['kind'] == 'op':
            top = stack[-1]
            top_operator = operators[top['id']]
            if top_operator.fixity == 'prefix':
                if top['nargs'] < top_operator.arity:
                    break
            elif (
                top_operator.precedence > operator.precedence
                or (
                    top_operator.precedence == operator.precedence
                    and operator.associativity == 'left'
                )
            ):
                pass
            else:
                if (
                    top_operator.precedence == operator.precedence
                    and operator.fixity == 'relational'
                    and top['id'] != operator_id
                ):
                    raise ValueError(
                        f'operator {operator_id!r} is not associative; '
                        'add parentheses to chain it'
                    )
                break
            _emit_op(stack, output)
        stack.append({'kind': 'op', 'id': operator_id, 'nargs': 1})
        expect_operand = True
    while stack:
        if stack[-1]['kind'] == 'paren':
            raise ValueError('unmatched parenthesis')
        _emit_op(stack, output)
    return output


@dataclass
class FormulaNode:
    kind: str
    children: list = field(default_factory=list)
    quantity_id: Optional[str] = None
    constant_id: Optional[str] = None
    value: Optional[float] = None
    label: Optional[str] = None
    symbol_overwrite: Optional[str] = None
    operator_id: Optional[str] = None
    symbol: Optional[str] = None
    arity: int = 0
    precedence: int = 0
    associativity: str = 'left'
    fixity: str = 'infix'
    latex_template: str = ''
    dim_spec: dict = field(default_factory=dict)
    placeholder: bool = False


def bulk_entity_rows(conn, table, columns, ids):
    """{id: row} for `ids` in a single query (empty input -> {})."""
    return keyed_rows(
        conn,
        f'SELECT {columns} FROM {table} WHERE id IN ({{}})',
        set(ids),
    )


def _leaf_node(kind, token, row):
    """Quantity/constant leaf (blank-symbol quantities become placeholders)."""
    if kind == 'quantity':
        blank = not (
            row.get('symbol')
            or token.get('symbol_overwrite')
            or token.get('label')
        )
        return FormulaNode(
            kind='quantity',
            quantity_id=token['quantity_id'],
            label=token.get('label'),
            symbol_overwrite=token.get('symbol_overwrite'),
            symbol=row.get('symbol'),
            placeholder=blank,
        )
    return FormulaNode(
        kind='constant',
        constant_id=token['constant_id'],
        symbol=row['symbol'] or token['constant_id'],
    )


def _op_node(operator, args):
    node = FormulaNode(
        kind='operator',
        children=list(args),
        operator_id=operator.id,
        symbol=operator.symbol,
        arity=operator.arity,
        precedence=operator.precedence,
        associativity=operator.associativity,
        fixity=operator.fixity,
        latex_template=operator.latex_template,
        dim_spec=dict(operator.dim_spec),
    )
    if (
        operator.fixity == 'relational'
        and args
        and args[-1].kind == 'operator'
        and args[-1].operator_id == operator.id
    ):
        node.children = [*args[:-1], *args[-1].children]
        node.arity = len(node.children)
    return node


def reduce_rpn_to_tree_preloaded(tokens, operators, quantity_map, constant_map):
    """Reduce tokens using preloaded operator/entity maps (no DB queries)."""
    maps = {'quantity': quantity_map, 'constant': constant_map}
    stack = []
    for token in tokens:
        kind = token['token_kind']
        if kind == 'operator':
            operator = operators.get(token['operator_id'])
            if operator is None:
                raise ValueError(
                    f"unknown operator: {token['operator_id']!r}"
                )
            if len(stack) < operator.arity:
                raise ValueError(
                    f"RPN underflow at {token['operator_id']}: "
                    f'need {operator.arity}, have {len(stack)}'
                )
            split = len(stack) - operator.arity
            args, stack = stack[split:], stack[:split]
            stack.append(_op_node(operator, args))
        elif kind == 'number':
            stack.append(FormulaNode(kind='number', value=token['value']))
        elif kind in maps:
            entity_id = token[f'{kind}_id']
            row = maps[kind].get(entity_id)
            if row is None:
                raise ValueError(f'unknown {kind}: {entity_id!r}')
            stack.append(_leaf_node(kind, token, row))
        else:
            raise ValueError(f'unknown token kind: {token!r}')
    if not stack:
        return None
    if len(stack) > 1:
        raise ValueError(f'RPN did not reduce: {len(stack)} items left on stack')
    return stack[0]


def reduce_rpn_to_tree(conn, tokens):
    """Reduce a token stream to an expression tree (relational chains fold)."""
    operators = load_operators(conn)
    quantity_map = bulk_entity_rows(
        conn,
        'quantity',
        'id, name, symbol',
        (
            token['quantity_id'] for token in tokens
            if token['token_kind'] == 'quantity'
        ),
    )
    constant_map = bulk_entity_rows(
        conn,
        'constant',
        'id, symbol',
        (
            token['constant_id'] for token in tokens
            if token['token_kind'] == 'constant'
        ),
    )
    return reduce_rpn_to_tree_preloaded(
        tokens, operators, quantity_map, constant_map
    )
