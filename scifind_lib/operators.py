import re

from scifind_lib.util import request_cached, safe_json_list

DIM_TOLERANCE = 1e-09


class OperatorDefinition:
    __slots__ = (
        'id', 'symbol', 'aliases', 'arity', 'precedence', 'associativity',
        'fixity', 'latex_template', 'dim_spec',
    )

    def __init__(self, row):
        self.id = row['id']
        self.symbol = row.get('symbol')
        self.aliases = [
            alias for alias in safe_json_list(row.get('aliases'))
            if isinstance(alias, str) and alias
        ]
        self.arity = row['arity']
        self.precedence = row['precedence']
        self.associativity = row['associativity']
        self.fixity = row['type']
        self.latex_template = row['latex_template']

        raw_spec = row.get('dim_spec') or ''
        if isinstance(raw_spec, dict):
            self.dim_spec = dict(raw_spec)
            _validate_dim_spec(self.dim_spec, self.arity, self.id)
        else:
            self.dim_spec = parse_dim_spec(str(raw_spec), self.arity, self.id)
        _validate_template(self.latex_template, self.arity, self.id)

        result_kind = self.dim_spec.get('_result')
        if self.fixity == 'relational':
            if result_kind != 'any':
                raise ValueError(
                    f"operator {self.id!r}: relational operators need "
                    "'result any' so n-ary folds stay aligned"
                )
        elif result_kind == 'any':
            raise ValueError(
                f"operator {self.id!r}: 'result any' is only for relational operators"
            )


OPERATOR_COLUMNS = (
    'id, symbol, aliases, arity, precedence, associativity, type, '
    'latex_template, dim_spec'
)


def _load_operators_uncached(conn):
    return {
        row['id']: OperatorDefinition(dict(row))
        for row in conn.execute(f'SELECT {OPERATOR_COLUMNS} FROM operator')
    }


def load_operators(conn):
    return request_cached('_operators', lambda: _load_operators_uncached(conn))


def alias_to_id_map(operators):
    mapping = {}
    for op in operators.values():
        for spelling in [op.id, *op.aliases]:
            if not spelling:
                continue
            if spelling in mapping and mapping[spelling] != op.id:
                raise ValueError(f'duplicate operator alias: {spelling!r}')
            mapping.setdefault(spelling, op.id)
    return mapping


def operand_info(kind, value=None, ref=None, placeholder=False):
    return {
        'kind': kind,
        'value': value,
        'ref': ref,
        'placeholder': bool(placeholder),
    }


_PLACEHOLDER_RE = re.compile(r'\[\[(\d+)(!)?')
_MATCHER_RE = re.compile(r'(num|const|qty):')
_MATCHER_BAD = re.compile(r'[\[\]{}?:]')


def _validate_template(template, arity, op_id):
    if not isinstance(template, str) or not template:
        raise ValueError(f'operator {op_id!r}: latex_template must be non-empty')

    def walk(tokens):
        for kind, *rest in tokens:
            if kind == 'text':
                continue
            if kind == 'slot':
                if rest[0] >= arity:
                    raise ValueError(
                        f'operator {op_id!r}: template slot {{{rest[0]}}} '
                        f'exceeds arity {arity}'
                    )
                continue
            cond, _, then_tokens, else_tokens = rest
            if cond >= arity:
                raise ValueError(
                    f'operator {op_id!r}: template condition {{{cond}?...}} '
                    f'exceeds arity {arity}'
                )
            walk(then_tokens)
            walk(else_tokens)

    walk(_parse_template(template, op_id))


def _parse_matcher(template_text, pos, op_id):
    match = _MATCHER_RE.match(template_text[pos:])
    if not match:
        raise ValueError(
            f'operator {op_id!r}: bad matcher in latex_template '
            f'{template_text!r} (expected num:<float>, const:<id> or qty:<id>)'
        )
    kind, pos = match.group(1), pos + len(match.group(0))
    end = template_text.find('?', pos)
    if end == -1:
        raise ValueError(
            f"operator {op_id!r}: matcher without '?then:else' in {template_text!r}"
        )
    arg = template_text[pos:end]
    if kind == 'num':
        try:
            return (('num', float(arg)), end)
        except ValueError as exc:
            raise ValueError(
                f'operator {op_id!r}: bad num matcher {arg!r} in {template_text!r}'
            ) from exc
    if not arg or _MATCHER_BAD.search(arg):
        raise ValueError(
            f'operator {op_id!r}: bad {kind} matcher {arg!r} in {template_text!r}'
        )
    return ((kind, arg), end)


def _parse_seq(template_text, pos, op_id, closing):
    toks, buf = [], []

    def flush():
        if buf:
            toks.append(('text', ''.join(buf)))
            buf.clear()

    while pos < len(template_text):
        if template_text.startswith('[[', pos):
            match = _PLACEHOLDER_RE.match(template_text[pos:])
            if not match:
                buf.append('[')
                pos += 1
                continue
            idx, bare = int(match.group(1)), match.group(2) == '!'
            pos += len(match.group(0))
            matcher = None
            if template_text[pos:pos + 1] == '=':
                if bare:
                    raise ValueError(
                        f"operator {op_id!r}: '[[{idx}!=' mixes grouping with "
                        f"matching in {template_text!r}; put '!' on the slots "
                        'inside the branches'
                    )
                matcher, pos = _parse_matcher(template_text, pos + 1, op_id)
            if template_text.startswith(']]', pos):
                if matcher is not None:
                    raise ValueError(
                        f"operator {op_id!r}: matcher without '?then:else' in "
                        f'{template_text!r}'
                    )
                flush()
                toks.append(('slot', idx, bare))
                pos += 2
            elif template_text[pos:pos + 1] == '?':
                flush()
                then_toks, pos = _parse_seq(template_text, pos + 1, op_id, ':')
                if template_text[pos:pos + 1] != ':':
                    raise ValueError(
                        f"operator {op_id!r}: '[[{idx}?...' misses ':' in "
                        f'{template_text!r}'
                    )
                else_toks, pos = _parse_seq(template_text, pos + 1, op_id, ']]')
                if not template_text.startswith(']]', pos):
                    raise ValueError(
                        f"operator {op_id!r}: '[[{idx}?...:...' misses ']]' in "
                        f'{template_text!r}'
                    )
                toks.append(('cond', idx, matcher, then_toks, else_toks))
                pos += 2
            else:
                raise ValueError(
                    f"operator {op_id!r}: bad '[[{idx}' in latex_template "
                    f'{template_text!r}'
                )
        elif template_text.startswith(']]', pos):
            if closing in (':', ']]'):
                break
            buf.append(']]')
            pos += 2
        elif template_text[pos] == ':' and closing == ':':
            break
        else:
            buf.append(template_text[pos])
            pos += 1
    flush()
    return toks, pos


_TEMPLATE_CACHE = {}


def _parse_template(template, op_id):
    key = (template, op_id)
    if (hit := _TEMPLATE_CACHE.get(key)) is not None:
        return hit
    parsed, pos = _parse_seq(template, 0, op_id, closing=None)
    if pos != len(template):
        raise ValueError(f'operator {op_id!r}: bad latex_template {template!r}')
    _TEMPLATE_CACHE[key] = parsed
    return parsed


def _matcher_matches(matcher, info):
    kind, arg = matcher
    if kind == 'num':
        return info.get('kind') == 'number' and info.get('value') == arg
    expected_kind = 'constant' if kind == 'const' else 'quantity'
    return info.get('kind') == expected_kind and info.get('ref') == arg


def _render_tokens(toks, operands, infos):
    chunks = []
    for tok in toks:
        if tok[0] == 'text':
            chunks.append(tok[1])
        elif tok[0] == 'slot':
            chunks.append(operands[tok[1]])
        else:
            _, idx, matcher, then_toks, else_toks = tok
            take = _matcher_matches(matcher, infos[idx]) if matcher else operands[idx]
            chunks.append(_render_tokens(then_toks if take else else_toks, operands, infos))
    return ''.join(chunks)


def render_template(template, operands, infos, op_id='<template>'):
    operands, infos = list(operands), list(infos)
    if len(operands) != len(infos):
        raise ValueError(
            f'operator {op_id!r}: {len(operands)} operands vs '
            f'{len(infos)} descriptors'
        )
    try:
        return _render_tokens(_parse_template(template, op_id), operands, infos)
    except IndexError as exc:
        raise ValueError(
            f'operator {op_id!r}: template {template!r} needs '
            f'{len(operands)} operands'
        ) from exc


def _slot_info(template, op_id='<template>'):
    top, bare, stack = -1, set(), [_parse_template(template, op_id)]
    while stack:
        for tok in stack.pop():
            if tok[0] == 'text':
                continue
            top = max(top, tok[1])
            if tok[0] == 'slot':
                if tok[2]:
                    bare.add(tok[1])
            else:
                stack.extend((tok[3], tok[4]))
    return top + 1, bare


def template_arity(template, op_id='<template>'):
    return _slot_info(template, op_id)[0]


def template_bare_slots(template, op_id='<template>'):
    return _slot_info(template, op_id)[1]


_DIM_CLAUSE_EXAMPLES = (
    "'drop(0)', 'require same(all)', 'require dimless(1)', "
    "'result same', 'result zero', 'result any', 'result dims(0)+dims(1)'"
)
_DROP_RE = re.compile(r'^drop\s*\(\s*(?P<args>.*)\s*\)$', re.IGNORECASE)
_REQUIRE_RE = re.compile(
    r'^require\s+(?P<kind>same|dimless)\s*\(\s*(?P<args>.*)\s*\)$',
    re.IGNORECASE,
)
_RESULT_RE = re.compile(r'^result\s+(?P<body>.+)$', re.IGNORECASE | re.DOTALL)
_TERM_RE = re.compile(
    r'^(?:(?P<coeff>\d+(?:\.\d+)?)\s*\*\s*)?'
    r'dims\(\s*(?P<dim>-?\d+)\s*\)'
    r'(?:\s*(?P<op>[*/])\s*'
    r'(?P<weight>value\(\s*-?\d+\s*\)|\d+(?:\.\d+)?))?$',
    re.IGNORECASE,
)
_VALUE_RE = re.compile(r'^value\(\s*(?P<idx>-?\d+)\s*\)$', re.IGNORECASE)


def _wrap_dim_index(index, arity, op_id, what):
    normalized = index + arity if index < 0 else index
    if not 0 <= normalized < arity:
        raise ValueError(
            f'operator {op_id!r}: dim_spec {what} index {index} '
            f'outside arity {arity}'
        )
    return normalized


def _parse_idx_list(arg, arity, op_id, what):
    arg = (arg or '').strip()
    if arg.lower() == 'all':
        return True
    if not arg:
        raise ValueError(
            f"operator {op_id!r}: dim_spec {what} needs indexes or 'all' "
            f'(e.g. {what}(all), {what}(0, 1))'
        )
    out = []
    for part in arg.split(','):
        token = part.strip()
        if not re.fullmatch(r'-?\d+', token or ''):
            raise ValueError(
                f'operator {op_id!r}: dim_spec {what} has bad index {token!r} '
                f'(expected e.g. {what}(all), {what}(0, 1))'
            )
        index = _wrap_dim_index(int(token), arity, op_id, what)
        if index in out:
            raise ValueError(
                f'operator {op_id!r}: dim_spec {what} repeats index {index}'
            )
        out.append(index)
    return sorted(out)


def _split_terms(expr, op_id):
    terms, buf, sign, depth = [], [], 1, 0

    def bad(message):
        raise ValueError(
            f'operator {op_id!r}: dim_spec result expression {expr!r} {message}'
        )

    for char in expr:
        if char in '()':
            depth += 1 if char == '(' else -1
            if depth < 0:
                bad("has unbalanced ')'")
            buf.append(char)
        elif depth == 0 and char in '+-':
            chunk = ''.join(buf).strip()
            if chunk:
                terms.append((sign, chunk))
            elif terms or sign != 1 or not buf:
                bad('has an empty term')
            sign, buf = (1 if char == '+' else -1), []
        else:
            buf.append(char)
    if depth != 0:
        bad("has unbalanced '('")
    chunk = ''.join(buf).strip()
    if not chunk:
        bad('has an empty term')
    terms.append((sign, chunk))
    return terms


def _parse_result_expr(expr, arity, op_id):
    factors, seen = [0] * arity, set()
    for sign, term in _split_terms(expr, op_id):
        match = _TERM_RE.match(term)
        if not match:
            raise ValueError(
                f'operator {op_id!r}: dim_spec result term {term!r} is not of '
                'the form dims(i), n*dims(i), dims(i)*value(j) or dims(i)/value(j)'
            )
        index = _wrap_dim_index(int(match.group('dim')), arity, op_id, 'dims')
        if index in seen:
            raise ValueError(
                f'operator {op_id!r}: dim_spec result mentions dims({index}) twice'
            )
        seen.add(index)
        coeff = float(match.group('coeff')) if match.group('coeff') else 1.0
        operator = match.group('op')
        weight = (match.group('weight') or '').strip()
        if not weight:
            factors[index] = sign * coeff
            continue
        if (value_match := _VALUE_RE.match(weight)) is not None:
            if sign != 1 or coeff != 1.0:
                raise ValueError(
                    f'operator {op_id!r}: dim_spec value-weighted term {term!r} '
                    'must be positive with no numeric prefix '
                    f'(e.g. dims({index})*value(j))'
                )
            value_index = _wrap_dim_index(
                int(value_match.group('idx')), arity, op_id, 'value'
            )
            factors[index] = (
                {'value_of': value_index} if operator == '*'
                else {'value_of': value_index, 'invert': True}
            )
            continue
        try:
            number = float(weight)
        except ValueError as exc:
            raise ValueError(
                f'operator {op_id!r}: dim_spec result term {term!r} has a bad weight'
            ) from exc
        if number == 0 and operator == '/':
            raise ValueError(
                f'operator {op_id!r}: dim_spec result term {term!r} divides by zero'
            )
        factor = number if operator == '*' else 1.0 / number
        factors[index] = sign * coeff * factor
    return factors


def parse_dim_spec(text, arity, op_id):
    raw = text if isinstance(text, str) else '' if text is None else str(text)
    clauses = [clause.strip() for clause in raw.split(';') if clause.strip()]
    if not clauses:
        raise ValueError(
            f"operator {op_id!r}: dim_spec must declare exactly one 'result ...' "
            f'clause (e.g. {_DIM_CLAUSE_EXAMPLES})'
        )

    drop_spec = same_spec = dimless_spec = result_clause = None

    def ensure_unique(existing, label):
        if existing is not None:
            raise ValueError(f'operator {op_id!r}: dim_spec has two {label} clauses')

    for clause in clauses:
        if (match := _DROP_RE.match(clause)):
            ensure_unique(drop_spec, "'drop(...)'")
            drop_spec = _parse_idx_list(match.group('args'), arity, op_id, 'drop')
        elif (match := _REQUIRE_RE.match(clause)):
            which = 'same' if match.group('kind').lower() == 'same' else 'dimless'
            parsed = _parse_idx_list(match.group('args'), arity, op_id, which)
            if which == 'same':
                ensure_unique(same_spec, "'require same(...)'")
                same_spec = parsed
            else:
                ensure_unique(dimless_spec, "'require dimless(...)'")
                dimless_spec = parsed
        elif (match := _RESULT_RE.match(clause)):
            ensure_unique(result_clause, "'result ...'")
            result_clause = match.group('body').strip()
        else:
            raise ValueError(
                f'operator {op_id!r}: dim_spec clause {clause!r} is unknown '
                f'(expected {_DIM_CLAUSE_EXAMPLES})'
            )
    if result_clause is None:
        raise ValueError(
            f"operator {op_id!r}: dim_spec must declare exactly one 'result ...' "
            f'clause (e.g. {_DIM_CLAUSE_EXAMPLES})'
        )

    lowered, spec = result_clause.lower(), {}
    if lowered == 'same':
        if same_spec is None:
            raise ValueError(
                f"operator {op_id!r}: 'result same' needs 'require same(...)' "
                "(e.g. 'require same(all); result same')"
            )
        spec['factors'], spec['equal'], result_kind = 1, same_spec, 'same'
    elif lowered == 'any':
        if same_spec is not None:
            raise ValueError(
                f"operator {op_id!r}: 'result any' cannot be combined with "
                "'require same(...)'"
            )
        spec['factors'], result_kind = 1, 'any'
    elif lowered == 'zero':
        if same_spec is not None:
            raise ValueError(
                f"operator {op_id!r}: 'result zero' cannot be combined with "
                "'require same(...)' (same(...) already fixes the result)"
            )
        spec['factors'], result_kind = [0] * arity, 'zero'
    else:
        if same_spec is not None:
            raise ValueError(
                f"operator {op_id!r}: 'require same(...)' needs 'result same' "
                f"(a linear 'result {result_clause}' cannot also return the "
                'common vector)'
            )
        spec['factors'] = _parse_result_expr(result_clause, arity, op_id)
        result_kind = 'expr'
    if dimless_spec is not None:
        spec['dimensionless'] = dimless_spec
    if drop_spec is not None:
        spec['placeholders'] = (
            list(range(arity)) if drop_spec is True else list(drop_spec)
        )
    _validate_dim_spec(spec, arity, op_id)
    spec['_result'] = result_kind
    return spec


def _is_broadcast(factor):
    return type(factor) in (int, float)


def _norm_indexes(value, arity, op_id, what, allow_true=True):
    if value is None:
        return set()
    if value is True and allow_true:
        return set(range(arity))
    if isinstance(value, list) and all(type(i) is int for i in value):
        return {_wrap_dim_index(i, arity, op_id, what) for i in value}
    raise ValueError(
        f'operator {op_id!r}: dim_spec {what} must be true or a list of indexes'
    )


def _validate_dim_spec(spec, arity, op_id):
    factors = spec.get('factors', 1)
    valid_factors = _is_broadcast(factors) or (
        isinstance(factors, list)
        and len(factors) == arity
        and all(_is_broadcast(f) or _is_value_ref(f) for f in factors)
    )
    if not valid_factors:
        raise ValueError(
            f'operator {op_id!r}: dim_spec factors must be a number or a list '
            f'of {arity} numbers / value_of refs'
        )
    for factor in factors if isinstance(factors, list) else []:
        if isinstance(factor, dict):
            normalized = (
                factor['value_of'] + arity
                if factor['value_of'] < 0 else factor['value_of']
            )
            if not 0 <= normalized < arity:
                raise ValueError(
                    f'operator {op_id!r}: dim_spec value_of index {normalized} '
                    f'outside arity {arity}'
                )
    for key in ('equal', 'dimensionless'):
        _norm_indexes(spec.get(key), arity, op_id, key)
    _norm_indexes(
        spec.get('placeholders') or [], arity, op_id, 'placeholders',
        allow_true=False,
    )


def _is_value_ref(factor):
    return (
        isinstance(factor, dict)
        and set(factor) <= {'value_of', 'invert'}
        and type(factor.get('value_of')) is int
        and isinstance(factor.get('invert', False), bool)
    )


def _is_zero(vec):
    return all(abs(value) <= DIM_TOLERANCE for value in vec)


def _resolve_factor(factor, child_infos, op_id):
    if _is_broadcast(factor):
        return float(factor)
    index = factor['value_of']
    index += len(child_infos) if index < 0 else 0
    if not 0 <= index < len(child_infos):
        raise ValueError(f'operator {op_id!r}: value_of index outside operands')
    info = child_infos[index]
    if info.get('kind') == 'number' and info.get('value') is not None:
        if factor.get('invert'):
            if info['value'] == 0:
                raise ValueError('exponent must be non-zero for reciprocal scaling')
            return 1.0 / info['value']
        return float(info['value'])
    raise ValueError(f"exponent must be a number; got kind={info.get('kind')!r}")


def _try_resolve_factor(factor, child_infos, op_id):
    if isinstance(factor, dict) and 'value_of' in factor:
        index = factor['value_of']
        index += len(child_infos) if index < 0 else 0
        if 0 <= index < len(child_infos):
            info = child_infos[index]
            if not (info.get('kind') == 'number' and info.get('value') is not None):
                return None
    return _resolve_factor(factor, child_infos, op_id)


def apply_dim_spec(spec, child_dims, child_infos, op_id):
    count = len(child_dims)
    width = len(child_dims[0]) if child_dims else 0
    spec = spec or {}
    raw = spec.get('factors', 1)
    arity = len(raw) if isinstance(raw, list) else count
    placeholders = spec.get('placeholders') or []
    kept = [
        i for i in range(count)
        if not (child_infos[i].get('placeholder') and i in placeholders)
    ]

    def as_set(value):
        if value is True:
            return set(kept)
        return {
            i for i in _norm_indexes(value, arity, op_id, 'indexes')
            if i in kept
        }

    for i in as_set(spec.get('dimensionless')):
        if not _is_zero(child_dims[i]):
            raise ValueError(
                f'argument of {op_id} must be dimensionless; '
                f'got {list(child_dims[i])}'
            )

    equal = as_set(spec.get('equal'))
    if spec.get('equal') is not None:
        if not equal:
            return [0.0] * width
        ordered = sorted(equal)
        first = list(child_dims[ordered[0]])
        for i in ordered[1:]:
            if any(
                abs(a - b) > DIM_TOLERANCE
                for a, b in zip(first, child_dims[i])
            ):
                raise ValueError(
                    f'operands of {op_id} have mismatched dimensions: '
                    f'{first} vs {list(child_dims[i])}'
                )
        return first

    if _is_broadcast(raw):
        weights = [float(raw)] * count
    elif len(raw) != count:
        raise ValueError(
            f'operator {op_id!r}: {len(raw)} factors for {count} operands'
        )
    else:
        weights = [
            _try_resolve_factor(factor, child_infos, op_id) for factor in raw
        ]
        if any(weight is None for weight in weights):
            result_dims = []
            for i in range(width):
                bad_index = next(
                    (
                        j for j, weight in enumerate(weights)
                        if weight is None and abs(child_dims[j][i]) > DIM_TOLERANCE
                    ),
                    None,
                )
                if bad_index is not None:
                    raise ValueError(
                        "exponent must be a number; got "
                        f"kind={child_infos[bad_index].get('kind')!r}"
                    )
                result_dims.append(sum(
                    weight * vec[i]
                    for weight, vec in zip(weights, child_dims)
                    if weight is not None
                ))
            return result_dims
    return [
        sum(weight * vec[i] for weight, vec in zip(weights, child_dims))
        for i in range(width)
    ]
