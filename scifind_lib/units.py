import html
import json
import re

from markupsafe import Markup

from scifind_lib.constants import DEFAULT_VISIBLE_EXPONENTS
from scifind_lib.db import in_clause
from scifind_lib.i18n import (
    localise,
    locale_unit_words,
    unit_exponent_word,
    wrap_symbol_in_latex,
)
from scifind_lib.util import anchor, request_cached, safe_json_list


def parse_compound_unit(json_text):
    """Parse compound_unit JSON into [(unit_id, exponent)] (or [] when invalid)."""
    return [
        (unit_id, exponent)
        for unit_id, exponent, _prefix in parse_compound_unit_parts(json_text)
    ]


def _as_triple(entry):
    """One compound-unit entry as (unit_id, exponent, prefix_or_None), or None."""
    if not isinstance(entry, dict):
        return None
    unit_id, exponent = entry.get('unit'), entry.get('exponent')
    if not isinstance(unit_id, str) or not isinstance(exponent, (int, float)):
        return None
    prefix = entry.get('prefix')
    if prefix is not None:
        try:
            prefix = int(prefix)
        except (TypeError, ValueError):
            prefix = None
    return unit_id, exponent, prefix


def parse_compound_unit_parts(json_text):
    if not json_text:
        return []
    parsed = safe_json_list(json_text)
    triples = [_as_triple(entry) for entry in parsed]
    return [] if any(triple is None for triple in triples) else triples


def split_numerator_denominator(items):
    numerators = [item for item in items if item[1] >= 0]
    denominators = [
        (unit_id, -exponent, prefix)
        for unit_id, exponent, prefix in items
        if exponent < 0
    ]
    return numerators, denominators


def _fraction_parts(json_text):
    """(numerators, denominators) triples, or None when empty/unparseable."""
    parts = parse_compound_unit_parts(json_text)
    return split_numerator_denominator(parts) if parts else None


def si_prefix_factor(exp):
    """SI prefix multiplier (si_prefix.id is the power of 10)."""
    return 10 ** exp


def _is_dimensionless(conn, quantity_id):
    row = conn.execute(
        'SELECT * FROM quantity WHERE id = ?', (quantity_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f'unknown quantity: {quantity_id!r}')
    return all(
        (row[column] or 0) == 0
        for column in row.keys()
        if column.startswith('dim_') and column not in ('dim_symbol', 'dim_position')
    )


def _canon_num(number):
    """Slug-safe numeric token, preserving fractional values."""
    value = float(number)
    if value == int(value):
        integer = int(value)
        return f'm{-integer}' if integer < 0 else str(integer)
    return ('m' if value < 0 else '') + str(abs(value)).replace('.', 'p')


def _exp_str(number):
    value = float(number)
    return str(int(value)) if value == int(value) else str(value)


def _part_slug(unit_id, exponent, prefix):
    exp = float(exponent)
    token = unit_id if prefix is None else f'{unit_id}_p{_canon_num(prefix)}'
    forms = {
        1: token,
        -1: f'per_{token}',
        2: f'{token}_squared',
        3: f'{token}_cubed',
    }
    return forms.get(exp, f'{token}_e{_canon_num(exp)}')


def compound_unit_slug(quantity_id, unit_json):
    entries = parse_compound_unit_parts(unit_json)
    if not entries:
        return ''
    try:
        canonical = [
            (unit_id, float(exponent), prefix)
            for unit_id, exponent, prefix in entries
        ]
    except (TypeError, ValueError):
        return ''
    if len(canonical) == 1:
        base = _part_slug(*canonical[0])
    else:
        numerators, denominators = split_numerator_denominator(canonical)

        def join(parts):
            return '_'.join(
                _part_slug(unit_id, exponent, prefix)
                for unit_id, exponent, prefix in parts
            )

        if numerators and denominators:
            base = f'{join(numerators)}_per_{join(denominators)}'
        else:
            base = join(numerators + denominators)
    if not base or not quantity_id:
        return base
    return f'{base}_{quantity_id}'


def _lower_first_html(fragment):
    """Lowercase the first text character of an HTML fragment (tags preserved)."""
    return re.sub(
        r'((?:<[^>]*>|\s)*)(\S)',
        lambda match: match.group(1) + match.group(2).lower(),
        fragment,
        count=1,
    )


def format_compound_unit_html(
    json_text,
    unit_url=None,
    unit_name=None,
    locale='en-us',
    unit_quantity_map=None,
    quantity_pers=None,
    unit_accusatives=None,
    prefix_name=None,
):
    split = _fraction_parts(json_text)
    if split is None:
        return ''
    numerators, denominators = split
    words = locale_unit_words(locale)

    def render(items, **kwargs):
        return _render_unit_group(
            items,
            unit_url,
            unit_name,
            locale,
            unit_accusatives=unit_accusatives,
            prefix_name=prefix_name,
            **kwargs,
        )

    numerator_html = render(numerators, decline=False, case='nom')
    if not denominators:
        return numerator_html
    if not numerator_html:
        reciprocal = words.get('reciprocal') or ''
        return (
            f'{reciprocal} '
            f"{_lower_first_html(render(denominators, decline=False, case='nom'))}"
        ).strip()

    use_special, per_word = False, words.get('per') or ''
    if unit_quantity_map and quantity_pers:
        for unit_id, _exponent, _prefix in denominators:
            quantity_id = unit_quantity_map.get(unit_id)
            override = (
                localise(quantity_pers.get(quantity_id) or '', locale)
                if quantity_id else ''
            )
            if override:
                use_special, per_word = True, override
                break
    return (
        f"{numerator_html} {per_word} "
        f"{render(denominators, use_special_exponents=use_special, case='acc')}"
    )


def _render_symbol_items(items, unit_symbol, prefix_symbol):
    """(unit_id, exponent, prefix) triples as LaTeX factors joined with \\cdot."""

    def factor(unit_id, exponent, prefix):
        symbol = unit_symbol(unit_id) if unit_symbol else unit_id
        if prefix is not None and prefix_symbol:
            symbol = prefix_symbol(prefix) + symbol
        symbol_latex = wrap_symbol_in_latex(symbol) if symbol else ''
        if exponent == 1:
            return symbol_latex
        return f'{symbol_latex}^{{{_exp_str(exponent)}}}'

    return ' \\cdot '.join(factor(*item) for item in items)


def format_compound_unit_symbol(json_text, unit_symbol=None, prefix_symbol=None):
    split = _fraction_parts(json_text)
    if split is None:
        return ''
    numerators, denominators = split
    numerator = _render_symbol_items(numerators, unit_symbol, prefix_symbol)
    denominator = _render_symbol_items(denominators, unit_symbol, prefix_symbol)
    if not denominator:
        return numerator
    if len(denominators) > 1:
        denominator = f'({denominator})'
    if not numerator:
        return f'1 / {denominator}'
    return f'{numerator} / {denominator}'


def _lower_first(text):
    return text[:1].lower() + text[1:] if text else text


def strip_compound_html(text):
    """Plain text from compound-unit HTML (tags stripped, escapes resolved)."""
    return html.unescape(re.sub('<[^>]+>', '', text or '')).strip()


def compound_overwrite_cell(
    overwrite_text,
    unit_json,
    locale,
    *,
    unit_names,
    unit_quantity_map=None,
    quantity_pers=None,
    unit_accusatives=None,
    prefix_names=None,
):
    """Table-cell HTML for a name overwrite: ``overwrite (linked parts)``."""
    linked_parts = format_compound_unit_html(
        unit_json,
        locale=locale,
        unit_name=unit_name_callback(unit_names),
        unit_url=lambda unit_id: f'/unit/{unit_id}' if unit_id in unit_names else None,
        unit_quantity_map=unit_quantity_map,
        quantity_pers=quantity_pers,
        unit_accusatives=unit_accusatives,
        prefix_name=prefix_name_callback(prefix_names or {}),
    ).strip()
    parts_text = strip_compound_html(linked_parts).strip()
    if (
        linked_parts
        and parts_text
        and parts_text.lower() != (overwrite_text or '').lower()
    ):
        return Markup(f'{html.escape(overwrite_text)} ({linked_parts})')
    return Markup(html.escape(overwrite_text or ''))


def _render_unit_group(
    items,
    url_func,
    name_func=None,
    locale='en-us',
    use_special_exponents=False,
    unit_accusatives=None,
    prefix_name=None,
    decline=True,
    case='nom',
):
    """Render (unit_id, exponent, prefix) triples as HTML with natural-language exponents."""
    words = locale_unit_words(locale)
    fragments = []
    for index, (unit_id, exponent, prefix) in enumerate(items):
        label = name_func(unit_id) if name_func else unit_id
        accusative = (
            localise((unit_accusatives or {}).get(unit_id) or '', locale)
            if unit_accusatives else ''
        )
        feminine = bool(accusative) and accusative.lower() != label.lower()
        link = url_func(unit_id) if url_func else None
        prefix_text = ''

        if prefix is not None and prefix_name:
            prefix_label = prefix_name(prefix) or ''
            if index == 0:
                label = _lower_first(label)
            else:
                prefix_label = _lower_first(prefix_label)
            if link:
                prefix_text = prefix_label
            else:
                label = prefix_label + label

        if decline and accusative:
            label = accusative
        if index > 0:
            label = _lower_first(label)

        attribute_key = (
            'square' if exponent == 2
            else 'cubic' if exponent == 3
            else ''
        )
        attribute = (
            None if use_special_exponents else words.get(attribute_key)
        )

        rendered_label = anchor(link, label) if link else html.escape(label)
        if attribute:
            if link and prefix_text:
                prefix_text = _lower_first(prefix_text)
            else:
                label = _lower_first(label)
                rendered_label = anchor(link, label) if link else html.escape(label)
            fragments.append(f'{attribute} {prefix_text}{rendered_label}')
            continue

        word = unit_exponent_word(
            exponent, locale, denominator=use_special_exponents
        )
        if not use_special_exponents and feminine and abs(exponent) == 3:
            key = 'cubed_f_acc' if case == 'acc' else 'cubed_f_nom'
            word = words.get(key) or word
        fragment = prefix_text + rendered_label
        if word:
            fragment += ' ' + html.escape(word)
        fragments.append(fragment)
    return ' '.join(fragments)


def _column_map(conn, table, column):
    return {
        row['id']: row[column]
        for row in conn.execute(f'SELECT id, {column} FROM {table}').fetchall()
    }


def unit_name_map(conn, locale):
    return {
        row['id']: localise(row['name'], locale)
        for row in conn.execute('SELECT id, name FROM unit').fetchall()
    }


def unit_symbol_map(conn):
    return _column_map(conn, 'unit', 'symbol')


def unit_quantity_map(conn):
    return _column_map(conn, 'unit', 'quantity_id')


def quantity_per_map(conn):
    return _column_map(conn, 'quantity', 'per_overwrite')


def unit_accusative_map(conn):
    return _column_map(conn, 'unit', 'name_accusative')


def _build_compound_slug_map(conn):
    """{canonical id: row} for compound units (ids derived from parts, never stored)."""
    slug_map = {}
    for row in conn.execute('SELECT * FROM compound_unit').fetchall():
        row_dict = dict(row)
        slug = compound_unit_slug(row_dict.get('quantity_id'), row_dict.get('unit'))
        if slug:
            slug_map.setdefault(
                slug,
                {'kind': 'compound_unit', **row_dict, 'id': slug},
            )
    return slug_map


def _compound_slug_map(conn):
    return request_cached(
        '_compound_slug_map',
        lambda: _build_compound_slug_map(conn),
    )


def compound_unit_by_slug(conn, slug, quantity_id=None):
    if not slug:
        return None
    hit = _compound_slug_map(conn).get(slug)
    if hit is None or (
        quantity_id is not None and hit.get('quantity_id') != quantity_id
    ):
        return None
    return dict(hit)


def compound_slug_is_base(conn, slug):
    hit = compound_unit_by_slug(conn, slug) if slug else None
    return bool(hit and hit.get('is_base'))


def resolve_base_unit(conn, unit_id=None, compound_id=None, fallback_qid=None, system='SI'):
    """Single base-unit resolve path: explicit unit/compound id, else fallback."""
    if unit_id:
        from scifind_lib.fetch import fetch_unit

        row = fetch_unit(conn, unit_id)
        if row:
            return {'kind': 'unit', **dict(row)}
        raise ValueError(f'unknown unit: {unit_id!r}')
    if compound_id:
        base = compound_unit_by_slug(conn, compound_id, fallback_qid)
        if base:
            return base
    if fallback_qid:
        return select_base_unit_with_fallback(conn, fallback_qid, system)
    return None


def resolve_constant_base(conn, constant, system='SI'):
    """Base row for a constant: explicit ``unit`` JSON wins, else quantity base."""
    unit_json = constant.get('unit')
    quantity_id = (
        constant.get('quantity_id') or constant.get('related_quantity_id')
    )
    if unit_json:
        slug = compound_unit_slug(quantity_id, unit_json)
        if not slug:
            return None
        return compound_unit_by_slug(conn, slug, quantity_id) or {
            'kind': 'compound_unit',
            'id': slug,
            'unit': unit_json,
            'quantity_id': quantity_id,
            'system': 'SI',
        }
    if quantity_id:
        return select_base_unit_with_fallback(conn, quantity_id, system)
    return None


def select_base_unit(conn, quantity_id, system):
    if not quantity_id:
        return None
    return select_base_units_batched(conn, [quantity_id], system).get(quantity_id)


def select_base_unit_with_fallback(conn, quantity_id, system):
    """select_base_unit, falling back to SI when the system has no base."""
    if system != 'SI':
        return (
            select_base_unit(conn, quantity_id, system)
            or select_base_unit(conn, quantity_id, 'SI')
        )
    return select_base_unit(conn, quantity_id, system)


def select_base_units_batched(conn, quantity_ids, system):
    """{quantity_id: base row} for many quantities with <= 4 queries."""
    quantity_ids = list(dict.fromkeys(quantity_ids))
    if not quantity_ids:
        return {}

    def load(ids, system_name):
        marks, params = in_clause(ids)
        sql = (
            f'SELECT * FROM {{}} WHERE quantity_id IN ({marks}) '
            'AND system = ? AND is_base = 1'
        )
        found = {}
        for row in conn.execute(
            sql.format('compound_unit'), params + (system_name,)
        ).fetchall():
            compound_row = {'kind': 'compound_unit', **dict(row)}
            slug = compound_unit_slug(
                compound_row.get('quantity_id'),
                compound_row.get('unit'),
            )
            if slug:
                found.setdefault(
                    compound_row['quantity_id'],
                    {**compound_row, 'id': slug},
                )
        for row in conn.execute(
            sql.format('unit'), params + (system_name,)
        ).fetchall():
            found.setdefault(
                row['quantity_id'],
                {'kind': 'unit', **dict(row)},
            )
        return found

    base_by_quantity = load(quantity_ids, system)
    missing = [
        quantity_id for quantity_id in quantity_ids
        if quantity_id not in base_by_quantity
    ]
    if missing and system != 'SI':
        base_by_quantity.update(load(missing, 'SI'))
    return base_by_quantity


def unit_name_callback(names):
    first = True

    def unit_name(unit_id):
        nonlocal first
        name = names.get(unit_id, unit_id).lower()
        if first:
            first = False
            return name.capitalize()
        return name

    return unit_name


def prefix_name_callback(pname_map):
    return lambda exp: pname_map.get(exp, '')


def _normalise_prefix_symbol(prefix_sym, next_token):
    """Separate a backslash-command prefix from a following letter token."""
    if not prefix_sym or not next_token:
        return prefix_sym
    if not next_token[0].isalnum() and next_token[0] != '_':
        return prefix_sym
    if prefix_sym.endswith(' '):
        return prefix_sym
    stripped = prefix_sym.rstrip()
    if not stripped.endswith('\\') and '\\' in stripped:
        last_backslash = stripped.rfind('\\')
        tail = stripped[last_backslash + 1:]
        if tail and tail.isalpha():
            return prefix_sym + ' '
    if stripped.endswith('\\') or stripped.endswith('}'):
        return prefix_sym + ' '
    return prefix_sym


def _build_compound_sym_latex(unit_syms, prefix_sym, primary_uid, parts):
    """Prefixed compound LaTeX with the prefix on the primary prefixable part."""
    primary_raw = unit_syms.get(primary_uid, primary_uid)
    combined = _normalise_prefix_symbol(prefix_sym, primary_raw) + primary_raw
    entries = [
        {'unit': unit_id, 'exponent': exponent}
        for unit_id, exponent in parts
    ]
    return format_compound_unit_symbol(
        json.dumps(entries),
        unit_symbol=lambda unit_id: (
            combined if unit_id == primary_uid
            else unit_syms.get(unit_id, unit_id)
        ),
    )


def _swapped_entries(parts_with_prefix, part_uid, exp):
    """Parts with `part_uid`'s prefix swapped to `exp` (0 strips it)."""
    entries = []
    for unit_id, exponent, old_prefix in parts_with_prefix:
        prefix = exp if unit_id == part_uid else old_prefix
        entry = {'unit': unit_id, 'exponent': exponent}
        if prefix is not None and (unit_id != part_uid or prefix != 0):
            entry['prefix'] = int(prefix)
        entries.append(entry)
    return entries


def _db_prefix_entries(conn, quantity_id):
    from scifind_lib.fetch import fetch_compound_units

    found = {}
    for row in fetch_compound_units(conn, quantity_id, only_non_base=True):
        for entry in safe_json_list(row['unit']):
            if (
                not isinstance(entry, dict)
                or not entry.get('unit')
                or entry.get('prefix') is None
            ):
                continue
            try:
                exp = int(entry['prefix'])
            except (ValueError, TypeError):
                continue
            found.setdefault(entry['unit'], {}).setdefault(exp, row)
    return found


def _prefixable_parts(conn, parts_with_prefix):
    from scifind_lib.fetch import fetch_prefixable_base_units

    prefixable = fetch_prefixable_base_units(conn)
    base_prefix = {}
    for unit_id, _exponent, prefix in parts_with_prefix:
        if prefix is not None and unit_id not in base_prefix:
            base_prefix[unit_id] = int(prefix)
    return [
        (unit_id, exponent, base_prefix.get(unit_id, 0))
        for unit_id, exponent, _prefix in parts_with_prefix
        if unit_id in prefixable
    ]


def _prefix_exps(prefix_rows, base_prefix):
    """Prefix exps except the base's own, plus implicit 0 when prefixed."""
    exps = [exp for exp in prefix_rows if exp != base_prefix]
    if base_prefix != 0:
        exps.append(0)
    return exps


def _finalize_rows(rows, fallback='si_base'):
    visible = set(DEFAULT_VISIBLE_EXPONENTS)
    for row in rows:
        exp = row['exp']
        row['collapsed'] = (
            not row.get('is_db_entry', False)
            and exp not in visible
            and exp != 0
        )
        row['payload_id'] = row['id'] or fallback
    rows.sort(key=lambda row: row['exp'], reverse=True)
    return rows


def inject_si_prefix_nodes(graph, conn, quantity_id, locale, *, unit_syms):
    from scifind_lib.fetch import fetch_si_prefixes, fetch_unit

    if _is_dimensionless(conn, quantity_id):
        return
    base = select_base_unit_with_fallback(conn, quantity_id, 'SI')
    if not base:
        return
    prefixes = fetch_si_prefixes(conn)
    if base['kind'] == 'unit':
        base_id = base['id']
        base_unit_row = fetch_unit(conn, base_id)
        if base_unit_row is None:
            return
        base_symbol = base_unit_row['symbol']
        for prefix in prefixes:
            exp = int(prefix['id'])
            prefix_id = f"si_{prefix['id']}"
            graph.edges[prefix_id] = graph.make_edge(
                base_id, si_prefix_factor(exp)
            )
            prefix_symbol = _normalise_prefix_symbol(
                localise(prefix['symbol'], locale),
                base_symbol,
            )
            graph.unit_rows[prefix_id] = {
                'id': prefix_id,
                'symbol': prefix_symbol + base_symbol,
                'system': 'SI',
                'quantity_id': quantity_id,
                'is_base': 0,
            }
        return

    parts_with_prefix = parse_compound_unit_parts(base['unit'])
    parts = [
        (unit_id, exponent)
        for unit_id, exponent, _prefix in parts_with_prefix
    ]
    if not parts:
        return
    prefixable_parts = _prefixable_parts(conn, parts_with_prefix)
    if not prefixable_parts:
        return
    prefix_rows = {int(prefix['id']): prefix for prefix in prefixes}
    for part_uid, _part_exp, base_prefix in prefixable_parts:
        for exp in _prefix_exps(prefix_rows, base_prefix):
            prefix_id = f'si_{exp}_{part_uid}'
            row = prefix_rows.get(exp)
            prefix_symbol = '' if row is None else localise(row['symbol'], locale)
            graph.compound_rows[prefix_id] = {
                'id': prefix_id,
                'unit': json.dumps(
                    _swapped_entries(parts_with_prefix, part_uid, exp)
                ),
                'symbol_overwrite': _build_compound_sym_latex(
                    unit_syms, prefix_symbol, part_uid, parts
                ),
                'system': 'SI',
                'quantity_id': quantity_id,
                'is_base': 0,
            }


def _composition_key(parts_with_prefix):
    """Canonical composition key: sorted (unit_id, exponent, prefix-or-0) triples."""
    return tuple(sorted(
        (
            unit_id,
            int(exponent),
            int(prefix) if prefix is not None else 0,
        )
        for unit_id, exponent, prefix in parts_with_prefix
    ))


def _authoritative_compositions(conn, quantity_id):
    keys = set()
    for row in conn.execute(
        'SELECT id FROM unit WHERE quantity_id = ?', (quantity_id,)
    ):
        keys.add(((row['id'], 1, 0),))
    for row in conn.execute(
        'SELECT unit FROM compound_unit WHERE quantity_id = ?', (quantity_id,)
    ):
        parts = parse_compound_unit_parts(row['unit'])
        if parts:
            keys.add(_composition_key(parts))
    return keys


def si_prefix_sections(
    conn,
    quantity_id,
    locale,
    *,
    unit_names,
    unit_syms,
    prefix_names,
    prefix_syms,
    quantity_pers=None,
    unit_accusatives=None,
):
    from scifind_lib.fetch import fetch_si_prefixes, fetch_unit

    if _is_dimensionless(conn, quantity_id):
        return None
    base = select_base_unit_with_fallback(conn, quantity_id, 'SI')
    if not base:
        return None
    is_plain = base['kind'] == 'unit'
    if is_plain:
        base_id = base['id']
        base_unit_row = fetch_unit(conn, base_id)
        if base_unit_row is None:
            return None
        parts_with_prefix = [(base_id, 1, None)]
        parts = [(base_id, 1)]
        prefixable_parts = [(base_id, 1, 0)]
    else:
        parts_with_prefix = parse_compound_unit_parts(base['unit'])
        parts = [
            (unit_id, exponent)
            for unit_id, exponent, _prefix in parts_with_prefix
        ]
        if not parts:
            return None
        prefixable_parts = _prefixable_parts(conn, parts_with_prefix)
        if not prefixable_parts:
            return None

    base_id = base.get('id')
    prefix_map = _db_prefix_entries(conn, quantity_id)
    prefix_rows = {int(p['id']): p for p in fetch_si_prefixes(conn)}
    unit_quantities = unit_quantity_map(conn)
    per_overrides = quantity_pers or quantity_per_map(conn)
    accusatives = unit_accusatives or unit_accusative_map(conn)
    prefix_name = prefix_name_callback(prefix_names)

    def unit_url(unit_id):
        return f'/unit/{unit_id}' if unit_id in unit_names else None

    def html_for(unit_json):
        return format_compound_unit_html(
            unit_json,
            locale=locale,
            unit_name=unit_name_callback(unit_names),
            unit_url=unit_url,
            unit_quantity_map=unit_quantities,
            quantity_pers=per_overrides,
            unit_accusatives=accusatives,
            prefix_name=prefix_name,
        )

    def unit_symbol(unit_id):
        return unit_syms.get(unit_id, unit_id)

    def prefix_symbol(exp):
        return prefix_syms.get(exp, str(exp))

    if is_plain:
        base_symbol_latex = wrap_symbol_in_latex(base_unit_row['symbol'])
        base_name_html = localise(base_unit_row['name'], locale)
    else:
        base_symbol_latex = base.get('symbol_overwrite') or (
            format_compound_unit_symbol(
                base['unit'],
                unit_symbol=unit_symbol,
                prefix_symbol=prefix_symbol,
            )
        )
        base_name_html = html_for(base['unit'])
    authoritative = _authoritative_compositions(conn, quantity_id)

    def make_component_section(part_uid, base_prefix):
        db_prefix_entries = prefix_map.get(part_uid, {})
        prefixed = [{
            'id': base_id if is_plain else f'{base_id}_{part_uid}_base',
            'exp': base_prefix,
            'symbol_latex': base_symbol_latex,
            'name': base_name_html,
            'label': strip_compound_html(base_name_html),
            'system_key': 'detail.si_base',
            'link_unit_id': base_id if is_plain else None,
        }]

        for exp in _prefix_exps(prefix_rows, base_prefix):
            prefix = prefix_rows.get(exp)
            if exp in db_prefix_entries:
                db_entry = db_prefix_entries[exp]
                overwrite = localise(db_entry['name_overwrite'] or '', locale)
                if overwrite:
                    db_entry_name = compound_overwrite_cell(
                        overwrite,
                        db_entry['unit'],
                        locale,
                        unit_names=unit_names,
                        unit_quantity_map=unit_quantities,
                        quantity_pers=per_overrides,
                        unit_accusatives=accusatives,
                        prefix_names=prefix_names,
                    )
                    db_entry_label = overwrite
                else:
                    db_entry_name = (
                        html_for(db_entry['unit'])
                        or html.escape(db_entry['id'])
                    )
                    db_entry_label = strip_compound_html(db_entry_name)
                if db_entry['symbol_overwrite']:
                    db_symbol_latex = db_entry['symbol_overwrite']
                else:
                    db_parts = parse_compound_unit(db_entry['unit'])
                    if db_parts and prefix is not None:
                        db_symbol_latex = _build_compound_sym_latex(
                            unit_syms,
                            localise(prefix['symbol'], locale),
                            part_uid,
                            db_parts,
                        )
                    else:
                        db_symbol_latex = format_compound_unit_symbol(
                            db_entry['unit'],
                            unit_symbol=unit_symbol,
                            prefix_symbol=prefix_symbol,
                        )
                prefixed.append({
                    'id': db_entry['id'],
                    'exp': exp,
                    'symbol_latex': db_symbol_latex,
                    'name': db_entry_name,
                    'label': db_entry_label,
                    'system_key': None,
                    'link_unit_id': None,
                    'is_db_entry': True,
                })
                continue

            current_prefix_symbol = (
                '' if prefix is None else localise(prefix['symbol'], locale)
            )
            swapped = _swapped_entries(parts_with_prefix, part_uid, exp)
            if _composition_key((
                (entry['unit'], entry['exponent'], entry.get('prefix'))
                for entry in swapped
            )) in authoritative:
                continue
            prefixed_name_html = html_for(json.dumps(swapped))
            prefixed.append({
                'id': f'si_{exp}' if is_plain else f'si_{exp}_{part_uid}',
                'exp': exp,
                'symbol_latex': _build_compound_sym_latex(
                    unit_syms, current_prefix_symbol, part_uid, parts
                ),
                'name': prefixed_name_html,
                'label': strip_compound_html(prefixed_name_html),
                'system_key': None,
                'link_unit_id': None,
            })
        return _finalize_rows(
            prefixed,
            base_id if is_plain else f'{base_id}_{part_uid}',
        )

    sections = {}
    for part_uid, _part_exp, base_prefix in prefixable_parts:
        if is_plain:
            label = base_name_html
        else:
            part_unit_row = fetch_unit(conn, part_uid)
            label = (
                localise(part_unit_row['name'], locale)
                if part_unit_row else part_uid
            )
        sections[part_uid] = {
            'component': part_uid,
            'label': label,
            'rows': make_component_section(part_uid, base_prefix),
        }
    return sections
