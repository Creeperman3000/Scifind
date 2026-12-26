from __future__ import annotations

import math
from collections import deque

from scifind_lib.i18n import localise, wrap_symbol_in_latex
from scifind_lib.units import (
    compound_unit_by_slug,
    compound_unit_slug,
    format_compound_unit_symbol,
    parse_compound_unit_parts,
    si_prefix_factor,
)
from scifind_lib.util import (
    SCI_LARGE_THRESHOLD,
    SCI_SMALL_THRESHOLD,
    as_int as _as_int,
    render_sci_latex,
    split_sci_mantissa,
)


class UnitGraphError(Exception):
    pass


def _nv(value, default):
    return default if value is None else value


class UnitGraph:
    """Per-quantity unit reference graph; cross-quantity refs load lazily."""

    _EDGE_COLS = (
        'reference_unit_id', 'factor_numerator', 'factor_denominator',
        'constant_id', 'constant_power', 'constant_shift', 'offset',
    )
    _UNIT_COLS = 'id, symbol, system, is_base, ' + ', '.join(_EDGE_COLS)
    _COMPOUND_COLS = 'quantity_id, unit, symbol_overwrite, system, is_base'

    def __init__(self, conn, quantity_id, locale='en-us'):
        self.conn = conn
        self.quantity_id = quantity_id
        self.locale = locale
        self.unit_rows = {}
        self.compound_rows = {}
        self.edges = {}
        self._const_cache = {}
        self._rev_cache = None
        for in_unit, table, columns in (
            (True, 'unit', self._UNIT_COLS),
            (False, 'compound_unit', self._COMPOUND_COLS),
        ):
            rows = conn.execute(
                f'SELECT {columns} FROM {table} WHERE quantity_id = ?',
                (quantity_id,),
            ).fetchall()
            for row in rows:
                self._install(row, in_unit=in_unit)

    def _install(self, row, *, in_unit):
        row_dict = dict(row)
        self._rev_cache = None
        if in_unit:
            self.unit_rows[row_dict['id']] = row_dict
            self.edges[row_dict['id']] = self.make_edge(
                row_dict['reference_unit_id'],
                row_dict['factor_numerator'],
                row_dict['factor_denominator'],
                row_dict['constant_id'],
                _nv(row_dict['constant_power'], 1.0),
                _nv(row_dict['constant_shift'], 0.0),
                _nv(row_dict['offset'], 0.0),
            )
        else:
            unit_id = row_dict.get('id') or compound_unit_slug(
                row_dict.get('quantity_id'),
                row_dict.get('unit'),
            )
            row_dict['id'] = unit_id
            self.compound_rows[unit_id] = row_dict

    @staticmethod
    def make_edge(
        reference_unit_id,
        factor_numerator=None,
        factor_denominator=None,
        constant_id=None,
        constant_power=1.0,
        constant_shift=0.0,
        offset=0.0,
    ):
        return (
            reference_unit_id,
            factor_numerator,
            factor_denominator,
            constant_id,
            constant_power,
            constant_shift,
            offset,
        )

    def _ensure_unit_loaded(self, unit_id):
        if unit_id in self.edges:
            return self.edges[unit_id]
        if unit_id in self.compound_rows:
            return None
        row = self.conn.execute(
            f'SELECT {self._UNIT_COLS} FROM unit WHERE id = ?',
            (unit_id,),
        ).fetchone()
        if row is not None:
            self._install(row, in_unit=True)
            return self.edges[unit_id]
        row = compound_unit_by_slug(self.conn, unit_id)
        if row is not None:
            self._install(row, in_unit=False)
        return None

    def _constant_value(self, constant_id):
        if not constant_id:
            return 1.0
        if constant_id in self._const_cache:
            return self._const_cache[constant_id]
        row = self.conn.execute(
            'SELECT value FROM constant WHERE id = ? AND value IS NOT NULL',
            (constant_id,),
        ).fetchone()
        value = float(row['value']) if row else float('nan')
        self._const_cache[constant_id] = value
        return value

    def _edge_coeffs(
        self,
        factor_numerator,
        factor_denominator,
        constant_id,
        constant_power=1.0,
        constant_shift=0.0,
    ):
        """(M, shift) with `x_ref = M * (x_row + offset) + shift`, or None."""
        numerator = 1.0 if factor_numerator is None else factor_numerator
        denominator = 1.0 if factor_denominator is None else factor_denominator
        if (
            not math.isfinite(numerator)
            or not math.isfinite(denominator)
            or numerator == 0
            or denominator == 0
        ):
            return None
        multiplier, shift = numerator / denominator, 0.0
        if not constant_id:
            return multiplier, shift
        constant = self._constant_value(constant_id)
        if not math.isfinite(constant):
            return None
        if constant_power:
            if constant == 0 and constant_power < 0:
                return None
            try:
                scaled = constant ** constant_power
            except (ValueError, ZeroDivisionError, OverflowError, TypeError):
                return None
            if not isinstance(scaled, (int, float)) or not math.isfinite(scaled):
                return None
            multiplier *= scaled
            if multiplier == 0:
                return None
        if constant_shift:
            shift += constant_shift * constant
        return multiplier, shift

    def _quantity_of(self, unit_id):
        row = self.unit_rows.get(unit_id) or self.compound_rows.get(unit_id)
        if not row:
            return None
        return row.get('quantity_id') or self.quantity_id

    def path_to_root(self, unit_id):
        """[unit_id, ..., root] or None on cycle/orphan; compounds are terminals."""
        seen, path = set(), []
        while True:
            if unit_id in seen:
                return None
            seen.add(unit_id)
            path.append(unit_id)
            if unit_id in self.compound_rows:
                return path
            edge = self._ensure_unit_loaded(unit_id)
            if edge is None:
                return path if unit_id in self.compound_rows else None
            if edge[0] is None:
                return path
            unit_id = edge[0]

    def root_value(self, unit_id):
        """Ratio of `1 unit_id` in the root unit, multiplicative only."""
        affine = _affine_to_root(self, unit_id)
        return affine[0] if affine else None

    def compound_parts_value(self, compound_slug):
        """Root value of a compound in raw unit-parts (offsets never apply)."""
        row = self.compound_rows.get(compound_slug)
        parts = parse_compound_unit_parts(row['unit']) if row else None
        if not parts:
            return None
        product = 1.0
        for unit_id, exponent, prefix in parts:
            value = self.root_value(unit_id)
            if value is None or not math.isfinite(value):
                return None
            if prefix is not None:
                try:
                    value *= float(si_prefix_factor(prefix))
                except (TypeError, ValueError):
                    return None
            product *= value ** exponent
        return product


def validate_graph(conn):
    for row in conn.execute('SELECT DISTINCT quantity_id FROM unit').fetchall():
        quantity_id = row['quantity_id']
        graph = UnitGraph(conn, quantity_id)
        for unit_id in list(graph.unit_rows):
            if graph.path_to_root(unit_id) is None:
                raise UnitGraphError(
                    f"quantity '{quantity_id}' unit '{unit_id}' has no path to "
                    'root (cycle or orphan — graph integrity violated)'
                )


def _edge_affine(graph, edge):
    """Per-edge (M, c) with `x_ref = M * x_row + c`; None when degenerate."""
    coeffs = graph._edge_coeffs(edge[1], edge[2], edge[3], edge[4], edge[5])
    if coeffs is None:
        return None
    multiplier, shift = coeffs
    return multiplier, multiplier * (edge[6] or 0.0) + shift


def _affine_to_root(graph, unit_id):
    path = graph.path_to_root(unit_id)
    if path is None:
        return None
    multiplier, offset = 1.0, 0.0
    for current in path[:-1]:
        edge = graph._ensure_unit_loaded(current)
        if edge is None:
            return None
        affine = _edge_affine(graph, edge)
        if affine is None:
            return None
        edge_multiplier, edge_offset = affine
        if not math.isfinite(edge_multiplier) or edge_multiplier == 0:
            return None
        multiplier, offset = (
            edge_multiplier * multiplier,
            edge_multiplier * offset + edge_offset,
        )
    if path[-1] in graph.compound_rows:
        compound_root = graph.compound_parts_value(path[-1])
        if not compound_root or not math.isfinite(compound_root):
            return None
        multiplier *= compound_root
    return multiplier, offset


def convert_value(value, from_id, to_id, graph):
    if from_id == to_id:
        return value
    from_affine = _affine_to_root(graph, from_id)
    to_affine = _affine_to_root(graph, to_id)
    if from_affine is None or to_affine is None or to_affine[0] == 0:
        return None
    return (
        from_affine[0] * value + from_affine[1] - to_affine[1]
    ) / to_affine[0]


def path_between(graph, from_id, to_id):
    if from_id == to_id:
        return [from_id]
    reverse = graph._rev_cache
    if (
        reverse is None
        or getattr(graph, '_rev_cache_size', -1) != len(graph.edges)
    ):
        reverse = {}
        for owner, edge in graph.edges.items():
            if edge[0] is not None and owner != edge[0]:
                reverse.setdefault(edge[0], []).append(owner)
        graph._rev_cache = reverse
        graph._rev_cache_size = len(graph.edges)
    previous = {from_id: None}
    queue = deque([from_id])
    while queue:
        current = queue.popleft()
        edge = graph.edges.get(current)
        next_ids = list(reverse.get(current, []))
        if edge is not None and edge[0] is not None:
            next_ids.append(edge[0])
        for next_id in next_ids:
            if next_id not in previous:
                previous[next_id] = current
                if next_id == to_id:
                    path, node = [to_id], to_id
                    while previous[node] is not None:
                        node = previous[node]
                        path.append(node)
                    return path[::-1]
                queue.append(next_id)
    return None


def _unit_symbol(graph, unit_id):
    if unit_id in graph.unit_rows:
        return graph.unit_rows[unit_id].get('symbol') or unit_id
    row = graph.compound_rows.get(unit_id)
    if row is None:
        return unit_id
    if row.get('symbol_overwrite'):
        return row['symbol_overwrite']
    parts = parse_compound_unit_parts(row['unit'])
    if not parts:
        return unit_id
    cache = {}

    def symbol(uid):
        if uid not in cache:
            if uid in graph.unit_rows:
                cache[uid] = graph.unit_rows[uid].get('symbol') or uid
            else:
                hit = graph.conn.execute(
                    'SELECT symbol FROM unit WHERE id = ?', (uid,)
                ).fetchone()
                cache[uid] = hit['symbol'] if hit else uid
        return cache[uid]

    def prefix_symbol(exp):
        hit = graph.conn.execute(
            'SELECT symbol FROM si_prefix WHERE id = ?',
            (str(int(exp)),),
        ).fetchone()
        return localise(hit['symbol'], graph.locale) if hit else ''

    return format_compound_unit_symbol(
        row['unit'],
        unit_symbol=symbol,
        prefix_symbol=prefix_symbol,
    )


def _render_sci(x, *, decimals=4):
    if x == 0:
        return '0'
    sign = '-' if x < 0 else ''
    mantissa, exponent = split_sci_mantissa(abs(x))
    if abs(mantissa - 1.0) <= 1e-06:
        return f'{sign}10^{{{exponent}}}'
    if abs(mantissa - 10.0) <= 1e-06:
        return f'{sign}10^{{{exponent + 1}}}'
    mantissa = round(mantissa, 6)
    if mantissa >= 9.9999995:
        mantissa, exponent = 1.0, exponent + 1
    if abs(mantissa - round(mantissa)) < 1e-09:
        mantissa_text = str(int(round(mantissa)))
    else:
        mantissa_text = f'{mantissa:.{decimals}f}'.rstrip('0').rstrip('.')
    return render_sci_latex(sign, mantissa_text, exponent)


def _pretty_factor(x):
    if x == 0:
        return '0'
    if math.isinf(x):
        return '\\infty'
    absolute = abs(x)
    if absolute >= SCI_LARGE_THRESHOLD or absolute < SCI_SMALL_THRESHOLD:
        return _render_sci(x, decimals=6)
    if (integer := _as_int(x)) is not None:
        return str(integer)
    return f'{x:.6g}'


def _factor_value_text(value):
    if value == 0:
        return '0'
    if value > 0 and value != 1:
        reciprocal = _as_int(1.0 / value)
        if reciprocal is not None and reciprocal > 1:
            if reciprocal < 10000:
                return f'1\\div {reciprocal}'
            log10 = math.log10(reciprocal)
            if abs(log10 - round(log10)) < 1e-09:
                return f'1\\div 10^{{{int(round(log10))}}}'
    return _pretty_factor(value)


def _nice_num(x):
    """Render a coefficient readably: int, fraction, <=2 dp, else .6g."""
    if x == 0:
        return '0'
    if (integer := _as_int(x)) is not None and integer != 0:
        return str(integer)
    for denominator in range(2, 21):
        product = x * denominator
        numerator = round(product)
        if (
            abs(product - numerator) < 1e-09
            and abs(numerator) <= 1000
            and numerator != 0
        ):
            return f'{int(numerator)}\\div {denominator}'
    absolute = abs(x)
    if absolute > 100000000000000.0 or absolute < 1e-05:
        return _render_sci(x)
    rounded = round(x, 2)
    if abs(x - rounded) < 1e-06:
        return f'{rounded:.2f}'.rstrip('0').rstrip('.')
    if absolute >= SCI_LARGE_THRESHOLD or absolute < SCI_SMALL_THRESHOLD:
        return _render_sci(x)
    return f'{x:.6g}'


def render_equation(graph, row_id, ref_id):
    if row_id == ref_id:
        return None
    row_quantity, ref_quantity = (
        graph._quantity_of(row_id),
        graph._quantity_of(ref_id),
    )
    if row_quantity is None or row_quantity != ref_quantity:
        return _render_numeric_equation(graph, row_id, ref_id)
    path = path_between(graph, row_id, ref_id)
    if path is not None:
        return _render_chain(graph, path)
    return _render_numeric_equation(graph, row_id, ref_id)


def _hop_factor(graph, edge, inverted):
    """Per-hop (M, c) with x_ref = M * x_row + c; inverted uses exact inverse."""
    affine = _edge_affine(graph, edge)
    if affine is None:
        return None
    multiplier, offset = affine
    if inverted:
        multiplier, offset = 1.0 / multiplier, -offset / multiplier
    power = edge[4]
    if power is None:
        power = 1.0
    if inverted:
        power = -power
    return {
        'M': multiplier,
        'c': offset,
        'cid': edge[3],
        'p': power if edge[3] else 0.0,
        'raw_num': edge[2] if inverted else edge[1],
        'raw_den': edge[1] if inverted else edge[2],
        'off': edge[6] or 0.0,
    }


def _render_chain(graph, path):
    row_symbol = wrap_symbol_in_latex(_unit_symbol(graph, path[0]))
    ref_symbol = wrap_symbol_in_latex(_unit_symbol(graph, path[-1]))
    hops = []
    for index in range(len(path) - 1):
        current, next_id = path[index], path[index + 1]
        edge = graph.edges.get(current)
        hop_inverted = False
        if edge is None or edge[0] != next_id:
            edge, hop_inverted = graph.edges.get(next_id), True
        if edge is None:
            edge = (
                graph._ensure_unit_loaded(current)
                or graph._ensure_unit_loaded(next_id)
            )
        if edge is None:
            return None
        hop = _hop_factor(graph, edge, hop_inverted)
        if hop is None:
            return None
        hops.append(hop)
    if any(abs(hop['c']) > 1e-12 for hop in hops):
        return _render_affine_equation(hops, row_symbol, ref_symbol, graph)
    if any(hop['cid'] for hop in hops):
        return _render_chain_with_constant(
            graph, hops, row_symbol, ref_symbol
        )
    return _render_chain_numeric(hops, row_symbol, ref_symbol)


def _hop_display_text(hop):
    """Per-hop text preferring stored fraction; large fractions use decimals."""
    numerator = 1.0 if hop.get('raw_num') is None else hop['raw_num']
    denominator = 1.0 if hop.get('raw_den') is None else hop['raw_den']
    if (
        not (numerator == 1.0 and denominator == 1.0)
        and abs(numerator) < 1000000.0
        and abs(denominator) < 1000000.0
    ):
        numerator_int = _as_int(numerator)
        denominator_int = _as_int(denominator)
        if (
            numerator_int is not None
            and denominator_int is not None
            and denominator_int != 0
        ):
            if denominator_int == 1:
                return str(numerator_int)
            divisor = math.gcd(abs(numerator_int), abs(denominator_int))
            simple_numerator = numerator_int // divisor
            simple_denominator = denominator_int // divisor
            if max(abs(simple_numerator), abs(simple_denominator)) < 10000:
                return f'{simple_numerator}\\div {simple_denominator}'
    return _factor_value_text(hop['M'])


def _join_chain(fragments):
    """Join hop fragments; wrap ÷-fragments in parens when order could confuse."""
    if len(fragments) <= 1:
        return fragments[0] if fragments else ''
    return ' \\times '.join(
        f'({text})' if '\\div' in text and not text.startswith('(') else text
        for text in fragments
    )


def _needs_power_parens(fragment):
    return fragment.startswith('-') or any(
        token in fragment
        for token in ('\\div', '\\times', '\\cdot', '^{', ' ', '/')
    )


def _collapse_repeats(fragments):
    collapsed = []
    index = 0
    while index < len(fragments):
        end = index
        while end < len(fragments) and fragments[end] == fragments[index]:
            end += 1
        count = end - index
        if count >= 2:
            text = fragments[index]
            if _needs_power_parens(text):
                collapsed.append(f'({text})^{{{count}}}')
            else:
                collapsed.append(f'{text}^{{{count}}}')
        else:
            collapsed.append(fragments[index])
        index = end
    return collapsed


def _cancelled_single(hops):
    """Single fraction when stored numerators/denominators cancel across hops."""
    numerator, denominator, cancelled = 1, 1, 1
    for hop in hops:
        raw_numerator = 1.0 if hop.get('raw_num') is None else hop['raw_num']
        raw_denominator = 1.0 if hop.get('raw_den') is None else hop['raw_den']
        numerator_int = _as_int(raw_numerator)
        denominator_int = _as_int(raw_denominator)
        if numerator_int is None or denominator_int is None or denominator_int == 0:
            return None, False
        divisor = math.gcd(abs(numerator_int), abs(denominator_int))
        numerator *= abs(numerator_int) // divisor
        denominator *= abs(denominator_int) // divisor
        cancelled *= divisor
        if numerator > 10 ** 12 or denominator > 10 ** 12:
            return None, False
    divisor = math.gcd(numerator, denominator)
    numerator //= divisor
    denominator //= divisor
    if cancelled <= 1 or max(numerator, denominator) >= 10000:
        return None, False
    return (
        str(numerator) if denominator == 1
        else f'{numerator}\\div {denominator}',
        True,
    )


def _render_chain_numeric(hops, row_symbol, ref_symbol):
    """Pure numeric factor chain (unity hops omitted)."""
    hops = [hop for hop in hops if abs(hop['M'] - 1.0) >= 1e-12]
    if not hops:
        return f'1\\,{row_symbol} = 1\\,{ref_symbol}'
    if len(hops) == 1:
        factor = _hop_display_text(hops[0])
        return f'1\\,{row_symbol} = {factor}\\,{ref_symbol}'
    single, cancelled = _cancelled_single(hops)
    if cancelled:
        return f'1\\,{row_symbol} = {single}\\,{ref_symbol}'
    fragments = _collapse_repeats([
        _hop_display_text(hop) for hop in hops
    ])
    chain = _join_chain(fragments)
    product = math.prod(hop['M'] for hop in hops)
    return (
        f'1\\,{row_symbol} = {chain} = '
        f'{_factor_value_text(product)}\\,{ref_symbol}'
    )


def _const_multiplier_fragment(symbol, multiplier, constant_value):
    """LaTeX chunk whose value equals `multiplier` for a constant hop."""

    def is_small_int(value):
        rounded = round(value)
        return (
            1 <= rounded < 10 ** 18
            and abs(value - rounded) <= 1e-09 * max(1.0, abs(value))
        )

    if multiplier == constant_value:
        return symbol
    if 1.0 / constant_value == multiplier:
        return f'1\\div {symbol}'
    best = None
    candidates = (
        (multiplier / constant_value, '{sym}', '{k} \\times {sym}'),
        (constant_value / multiplier, '{sym}', '{sym} \\div {k}'),
        (multiplier * constant_value, '{sym}', '{k} \\div {sym}'),
        (
            1.0 / (multiplier * constant_value),
            '1\\div {sym}',
            '1\\div ({sym} \\times {k})',
        ),
    )
    for factor, single, multiple in candidates:
        factor_int = int(round(factor))
        if is_small_int(factor) and (best is None or factor_int < best[0]):
            template = single if factor_int == 1 else multiple
            best = (factor_int, template.format(sym=symbol, k=factor_int))
    return best[1] if best else _factor_value_text(multiplier)


def _numeric_hop_text(hop):
    """Stored-fraction text for a hop whose constant cancels (None when unity)."""
    numerator = 1.0 if hop.get('raw_num') is None else hop['raw_num']
    denominator = 1.0 if hop.get('raw_den') is None else hop['raw_den']
    if numerator == 1.0 and denominator == 1.0:
        return None
    if abs(numerator) < 1000000.0 and abs(denominator) < 1000000.0:
        numerator_int = _as_int(numerator)
        denominator_int = _as_int(denominator)
        if numerator_int is not None and denominator_int is not None:
            if denominator_int == 1:
                return str(numerator_int)
            return f'{numerator_int}\\div {denominator_int}'
    return _factor_value_text(numerator / denominator)


def _render_chain_with_constant(graph, hops, row_symbol, ref_symbol):
    """Chain with >=1 constant edge; each fragment equals the hop's effective M."""
    net = {}
    for hop in hops:
        if hop.get('cid') and hop.get('p'):
            net[hop['cid']] = net.get(hop['cid'], 0.0) + hop['p']
    cancelled = {constant_id for constant_id, exp in net.items() if exp == 0.0}
    fragments = []
    for hop in hops:
        multiplier = hop['M']
        if abs(multiplier - 1.0) < 1e-12:
            continue
        if hop['cid'] and hop['cid'] in cancelled:
            fragment = _numeric_hop_text(hop)
            if fragment is not None:
                fragments.append(fragment)
            continue
        if hop['cid']:
            hit = graph.conn.execute(
                'SELECT symbol FROM constant WHERE id = ?', (hop['cid'],)
            ).fetchone()
            symbol = hit['symbol'] if hit else hop['cid']
            fragments.append(_const_multiplier_fragment(
                symbol,
                multiplier,
                graph._constant_value(hop['cid']),
            ))
        else:
            fragments.append(_factor_value_text(multiplier))
    shown = [hop for hop in hops if abs(hop['M'] - 1.0) >= 1e-12]
    if not fragments:
        return f'1\\,{row_symbol} = 1\\,{ref_symbol}'
    chain = _join_chain(_collapse_repeats(fragments))
    if len(shown) <= 1:
        return f'1\\,{row_symbol} = {chain}\\,{ref_symbol}'
    product = math.prod(hop['M'] for hop in hops)
    return (
        f'1\\,{row_symbol} = {chain} = '
        f'{_factor_value_text(product)}\\,{ref_symbol}'
    )


def _render_affine_equation(hops, row_symbol, ref_symbol, graph=None):
    """Affine form for offset chains; composes each hop's (M, c) in order."""
    multiplier, offset = 1.0, 0.0
    scale = 0.0
    for hop in hops:
        multiplier, offset = (
            hop['M'] * multiplier,
            hop['M'] * offset + hop['c'],
        )
        scale = max(scale, abs(offset), abs(hop['c']))
    if not math.isfinite(multiplier) or multiplier == 0:
        return None
    if abs(offset) <= 1e-09 * max(scale, abs(multiplier), abs(offset)):
        offset = 0.0
    lhs, body = f'x\\,{ref_symbol}', f'x\\,{row_symbol}'
    if abs(multiplier - 1.0) < 1e-09:
        if offset == 0:
            return f'{lhs} = {body}'
        if offset < 0:
            return f'{lhs} = {body} - {_nice_num(-offset)}'
        return f'{lhs} = {body} + {_nice_num(offset)}'
    if offset == 0:
        return f'{lhs} = {_nice_num(multiplier)} \\times {body}'
    center = -offset / multiplier
    if (
        1e-06 <= abs(center) < 1000
        and (
            abs(center - round(center)) < 1e-09
            or abs(center - round(center, 2)) < 1e-06
        )
    ):
        allowed = _as_int(center) is not None
        if not allowed and graph is not None:
            for hop in hops:
                if hop.get('cid'):
                    value = graph._constant_value(hop['cid'])
                    if (
                        math.isfinite(value)
                        and abs(abs(center) - abs(value))
                        <= 1e-06 * max(1.0, abs(value))
                    ):
                        allowed = True
                        break
                hop_offset = abs(hop.get('off') or 0.0)
                if (
                    not allowed
                    and math.isfinite(hop_offset)
                    and hop_offset > 1e-12
                    and abs(abs(center) - hop_offset)
                    <= 1e-06 * max(1.0, hop_offset)
                ):
                    allowed = True
                    break
        if allowed:
            if center < 0:
                return (
                    f'{lhs} = ({body} + {_nice_num(-center)}) '
                    f'\\times {_nice_num(multiplier)}'
                )
            return (
                f'{lhs} = ({body} - {_nice_num(center)}) '
                f'\\times {_nice_num(multiplier)}'
            )
    equation = f'{lhs} = {_nice_num(multiplier)} \\times {body}'
    if offset != 0:
        if offset < 0:
            equation += f' - {_nice_num(-offset)}'
        else:
            equation += f' + {_nice_num(offset)}'
    return equation


def _render_numeric_equation(graph, row_id, ref_id):
    if row_id == ref_id:
        return None
    row_value = graph.root_value(row_id)
    ref_value = graph.root_value(ref_id)
    if row_value is None or ref_value is None or ref_value == 0:
        return None
    ratio = row_value / ref_value
    row_symbol = wrap_symbol_in_latex(_unit_symbol(graph, row_id))
    ref_symbol = wrap_symbol_in_latex(_unit_symbol(graph, ref_id))
    if not math.isfinite(ratio) or (ratio == 0 and row_value != 0):
        try:
            decade = round(
                math.log10(abs(row_value)) - math.log10(abs(ref_value))
            )
        except ValueError:
            return None
        sign = '-' if (row_value < 0) != (ref_value < 0) else ''
        return f'1\\,{row_symbol} = {sign}10^{{{decade}}}\\,{ref_symbol}'
    if ratio == 1:
        return f'1\\,{row_symbol} = 1\\,{ref_symbol}'
    return (
        f'1\\,{row_symbol} = '
        f'{_factor_value_text(ratio)}\\,{ref_symbol}'
    )
