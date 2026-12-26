import html as html_module
import json
import logging
import os
import re
import secrets
import sqlite3
import sys
from pathlib import Path

from flask import Flask, Response, g, redirect, request, send_file, session
from pylatexenc.latex2text import LatexNodes2Text

_PROJECT_DIR = Path(__file__).resolve().parent
_LOCALE_DIR = _PROJECT_DIR / 'locales'
_BUILD_DIR = _PROJECT_DIR / 'web' / 'build'
if str(_PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(_PROJECT_DIR))

from scifind_lib.constants import SUPERSCRIPT_DIGITS
from scifind_lib.conversion import UnitGraph, convert_value, validate_graph
from scifind_lib.db import (
    database_connection,
    database_has_formula_table,
    database_path,
    initialize_database,
    open_database,
)
from scifind_lib.display import (
    expand_quantity_markers,
    marker_ids_in,
    quantity_units_table,
    render_compound_unit,
    render_variable_symbol,
    unit_name_link,
    units_column,
)
from scifind_lib.export import (
    build_create_sql,
    build_formula_insert_sql,
    export_payload,
)
from scifind_lib.fetch import (
    DEFAULT_FORMULA_SORT,
    DEFAULT_QUANTITY_SORT,
    DEFAULT_SEARCH_SORT,
    FORMULA_SORT_KEYS,
    MAX_DIFFICULTY,
    MIN_DIFFICULTY,
    QUANTITY_SORT_KEYS,
    SEARCH_SORT_KEYS,
    fetch_all_constants,
    fetch_all_formulas,
    fetch_all_operators,
    fetch_all_quantities,
    fetch_constant,
    fetch_constant_formulas,
    fetch_detail_items,
    fetch_formula,
    fetch_formula_relations,
    fetch_formula_token_quantities,
    fetch_formulas_filtered,
    fetch_formulas_with_quantities,
    fetch_quantities_by_ids,
    fetch_quantities_filtered,
    fetch_quantity,
    fetch_quantity_constants,
    fetch_quantity_formulas_by_side,
    fetch_quantity_related_formulas,
    fetch_quantity_units,
    fetch_search_meta,
    fetch_unit,
    normalize_sort,
    parse_filter_state,
    search_entities,
    sort_formulas,
    sort_quantities,
    sort_search_rows,
)
from scifind_lib.formula import (
    build_dimension_symbol_triplet,
    compute_all_formula_dimensions,
    compute_formula_dimensions,
    constant_dimensions,
    dimension_columns,
    dimension_matches,
    dimension_quantity_ids,
    dimension_symbols,
    dimensions_from_row,
    format_dimensions_latex,
    parse_and_preview_equation,
    render_formula_latex,
    render_formulas_latex_batched,
    render_tokens_latex,
)
from scifind_lib.i18n import (
    locale_chain,
    locale_sibilants,
    localise,
    wrap_symbol_in_latex,
)
from scifind_lib.operators import (
    operand_info,
    render_template as render_op_template,
)
from scifind_lib.parser import (
    check_equation_length,
    parse_equation,
    quantity_token_key,
    reduce_rpn_to_tree,
)
from scifind_lib.selection import (
    compact_to_token_dicts,
    decode_selection,
    encode_selection,
    normalize_selection_payload,
    token_dicts_to_compact,
)
from scifind_lib.tree import (
    build_tree_indices,
    compress_selection,
    expand_selection,
    load_tree,
    topic_name_map,
    topic_path,
    topic_tree_order,
    walk_tree,
)
from scifind_lib.units import (
    parse_compound_unit,
    resolve_base_unit,
    resolve_constant_base,
    select_base_unit,
    select_base_units_batched,
)
from scifind_lib.util import (
    entity_link,
    format_sci_parts,
    parse_int_or,
    render_sci_latex,
    request_cached,
    safe_json_list,
)

app = Flask(__name__)


def _secret_key():
    if (env_key := os.environ.get('SCIFIND_SECRET_KEY')):
        return env_key
    key_file = Path(app.instance_path) / 'secret_key'
    try:
        stored = key_file.read_text(encoding='utf-8').strip()
    except OSError:
        stored = ''
    if stored:
        return stored
    try:
        key_file.parent.mkdir(parents=True, exist_ok=True)
        key_file.write_text(secrets.token_hex(32), encoding='utf-8')
    except OSError:
        pass
    try:
        return key_file.read_text(encoding='utf-8').strip()
    except OSError:
        return secrets.token_hex(24)


app.secret_key = _secret_key()
app.config.update(
    MAX_CONTENT_LENGTH=(
        max(1, parse_int_or(os.environ.get('SCIFIND_MAX_UPLOAD_MB', '1'), 1))
        * 1024 * 1024
    ),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_SECURE=(
        os.environ.get('SCIFIND_COOKIE_SECURE', '').lower()
        in ('1', 'true', 'yes')
    ),
)
SEARCH_QUERY_MAX_LENGTH = 200
SUGGEST_QUERY_MAX_LENGTH = 50
CREATE_EQUATION_MAX_LENGTH = 2000
logger = logging.getLogger('scifind')


def _json(payload, status=200, max_age=None):
    resp = app.response_class(
        response=json.dumps(
            payload, ensure_ascii=False, default=str, allow_nan=False
        ),
        status=status,
        mimetype='application/json',
    )
    if max_age:
        resp.headers.setdefault(
            'Cache-Control', f'private, max-age={max_age}'
        )
    return resp


def _err_json(key, status=400):
    return _json({'error': _ui_lookup(_current_locale(), key)}, status)


def _attach_breadcrumbs_batched(
    rows, locale, tree, name_map=None, parent_map=None
):
    if name_map is None:
        name_map = topic_name_map(tree, locale)
    if parent_map is None:
        parent_map = build_tree_indices(tree)['parent']
    for row in rows:
        ids = topic_path(tree, row.get('topic'), _parent_map=parent_map)
        row['breadcrumbs'] = (
            [{'id': nid, 'name': name_map.get(nid, nid)} for nid in ids]
            if ids else []
        )
    return rows


def _passes_topic_difficulty(item, topic_filter, fs):
    if topic_filter and item.get('topic') not in topic_filter:
        return False
    diff = item.get('difficulty')
    return diff is None or fs.diff_min <= diff <= fs.diff_max


def _cached_tree(conn):
    return request_cached('_tree', lambda: load_tree(conn))


def _cached_indices(tree):
    return request_cached('_tree_indices', lambda: build_tree_indices(tree))


def _cached_name_map(tree, locale):
    return request_cached(
        '_topic_name_map_' + str(locale),
        lambda: topic_name_map(tree, locale),
    )


def _list_base(request_args, allowed_sorts, default_sort):
    conn = get_db()
    fs = parse_filter_state(request_args, conn)
    tree = _cached_tree(conn)
    indices = _cached_indices(tree)
    compressed = compress_selection(tree, fs.topic_ids, _indices=indices)
    valid = set(indices['id_to_node'])
    sort_key = normalize_sort(request_args.get('sort'), allowed_sorts, default_sort)
    topic_filter = expand_selection(
        tree,
        [tid for tid in fs.topic_ids if tid in valid],
        _indices=indices,
    )
    return conn, fs, tree, compressed, sort_key, topic_filter


def _latex_to_unicode(latex):
    if not isinstance(latex, str) or not latex.strip():
        return ''
    try:
        return LatexNodes2Text().latex_to_text(f'${latex.strip()}$')
    except Exception as exc:
        logger.warning('latex_to_unicode failed for %r: %s', latex, exc)
        return latex


def _operator_display_symbols(conn):
    if getattr(g, '_operator_display_symbols', None) is None:
        try:
            rows = conn.execute('SELECT id, aliases FROM operator').fetchall()
            g._operator_display_symbols = {
                row['id']: next(
                    (
                        alias for alias in safe_json_list(row['aliases'])
                        if isinstance(alias, str) and alias
                    ),
                    None,
                ) or row['id']
                for row in rows
            }
        except sqlite3.OperationalError:
            return {}
    return g._operator_display_symbols


LOCALES = {}
if _LOCALE_DIR.is_dir():
    for _path in sorted(_LOCALE_DIR.glob('*.json')):
        try:
            LOCALES[_path.stem] = json.loads(
                _path.read_text(encoding='utf-8')
            )
        except (OSError, ValueError):
            continue
LOCALES.setdefault(
    'en-us',
    {'meta': {'name': 'US English', 'acceptLanguage': 'en-US'}, 'ui': {}},
)


@app.before_request
def detect_locale():
    locale = (
        request.args.get('locale')
        or request.cookies.get('sf_locale')
        or session.get('locale')
    )
    g.locale = session['locale'] = (
        locale if locale in LOCALES else 'en-us'
    )
    unit_system = (
        request.args.get('unit_system')
        or request.cookies.get('sf_unit_system')
        or session.get('unit_system')
        or 'SI'
    )
    g.unit_system = session['unit_system'] = (
        unit_system if unit_system in ('SI', 'CGS', 'Imperial') else 'SI'
    )
    dim_mode = (
        request.cookies.get('sf_dim_mode')
        or session.get('dim_mode')
        or 'dim'
    )
    g.dim_mode = session['dim_mode'] = (
        dim_mode if dim_mode in ('dim', 'var', 'unit') else 'dim'
    )


def _current_locale():
    return getattr(g, 'locale', 'en-us')


def _ui_lookup(locale, key):
    cat, sep, child = key.partition('.')
    if not sep:
        return key
    for code in locale_chain(locale):
        val = (
            LOCALES.get(code, {})
            .get('ui', {})
            .get(cat, {})
            .get(child)
        )
        if val is not None:
            return val
    logger.warning('l10n: key %r fell back (locale %s)', key, locale)
    return key


def _(blob_or_key):
    locale = _current_locale()
    result = (
        localise(blob_or_key, locale)
        if blob_or_key and blob_or_key.strip().startswith('{') else None
    )
    return result or _ui_lookup(locale, blob_or_key)


with database_connection() as _conn:
    if not database_has_formula_table(_conn):
        initialize_database()
        logger.info('Database initialised at %s', database_path())
try:
    with database_connection() as _conn:
        validate_graph(_conn)
except Exception as exc:
    raise RuntimeError(
        f'Unit reference graph broken: {exc}. '
        'Fix seed.sql before serving traffic.'
    ) from exc


def get_db():
    if 'db' not in g:
        g.db = open_database()
    return g.db


@app.teardown_appcontext
def close_db(exc):
    db = g.pop('db', None)
    if db is not None:
        db.close()


@app.before_request
def ensure_db_open():
    path = request.path or ''
    if not (path.startswith('/api/') or path == '/export'):
        return
    try:
        has_table = database_has_formula_table(get_db())
    except sqlite3.DatabaseError as exc:
        logger.warning('Database open failed: %s', exc)
        has_table = False
    if not has_table:
        return _json(
            {
                'error': _ui_lookup(
                    _current_locale(), 'error.not_initialised_title'
                ),
                'detail': _ui_lookup(
                    _current_locale(), 'error.not_initialised_body'
                ),
                'path': os.environ.get('SCIFIND_DB', 'scifind.db'),
            },
            503,
        )


def _build_heading(view_label, compressed, tree, locale, fs, conn):
    textcmd_re = re.compile(r'\\(?:mathrm|text)\{([^}]*)\}')

    def ui(key):
        return _ui_lookup(locale, key)

    def join(names, conj_key='heading.and'):
        if not names:
            return ''
        if len(names) == 1:
            return names[0]
        if len(names) == 2:
            return f'{names[0]} {ui(conj_key)} {names[1]}'
        return f"{', '.join(names[:-1])} {ui(conj_key)} {names[-1]}"

    sibilants = locale_sibilants(locale)
    sibilant_chars = sibilants.get('chars')
    prep_suffix = sibilants.get('preposition', {}).get('suffix', '')

    def prep(word, preposition):
        if (
            sibilant_chars and prep_suffix and word
            and word[0].lower() in sibilant_chars
        ):
            return preposition + prep_suffix
        return preposition

    def strip(text):
        return textcmd_re.sub(r'\1', text)

    parts = [view_label]
    name_map = _cached_name_map(tree, locale)
    if compressed:
        order = topic_tree_order(conn)
        gen_map = {}
        if locale == 'cs-cz':
            def collect_gen(node):
                gen = (node.get('translations') or {}).get('cs-cz-gen')
                if gen:
                    gen_map[node['id']] = gen

            walk_tree(tree, collect_gen)
        topic_names = list(dict.fromkeys(
            gen_map.get(nid) or name_map.get(nid, nid)
            for nid in sorted(
                compressed,
                key=lambda nid: order.get(nid, float('inf')),
            )
        ))
        if topic_names:
            joined = join(topic_names)
            parts.append(f"{prep(joined, ui('heading.from'))} {joined}")
    if fs.quantity_ids:
        names_by_id = fetch_quantities_by_ids(conn, fs.quantity_ids)
        active = [
            localise(names_by_id[qid], locale)
            for qid in fs.quantity_ids
            if qid in names_by_id
        ]
        if active:
            q_label = ui(
                'heading.quantity' if len(active) == 1
                else 'heading.quantities'
            )
            joined = join(
                active,
                'heading.or' if fs.quantity_mode == 'or' else 'heading.and',
            )
            parts.append(
                f"{prep(joined, ui('heading.with'))} {q_label} {joined}"
            )
    clauses = []
    if fs.diff_min > MIN_DIFFICULTY or fs.diff_max < MAX_DIFFICULTY:
        diff = (
            str(fs.diff_min) if fs.diff_min == fs.diff_max
            else f'{fs.diff_min}–{fs.diff_max}'
        )
        clauses.append(f"{ui('heading.where_difficulty_is')} {diff}")
    var_map, unit_map, dim_map = {}, {}, {}
    try:
        var_map, unit_map, dim_map = build_dimension_symbol_triplet(conn)
    except sqlite3.OperationalError as exc:
        logger.warning('Dimension symbol lookup failed: %s', exc)
    x_map = {
        'var': var_map,
        'unit': unit_map,
        'dim': dim_map,
    }.get(g.get('dim_mode', 'dim'), {})
    op_symbols = _operator_display_symbols(conn)
    dim_parts = []
    for symbol in dimension_symbols(conn):
        dim_entry = fs.dimension_filter.get(symbol, {})
        if dim_entry.get('val') is None:
            continue
        op_code = dim_entry.get('op', 'eq')
        op = op_symbols.get(op_code, op_code)
        value = str(dim_entry['val']).translate(SUPERSCRIPT_DIGITS)
        dim_parts.append(
            f"{strip(x_map.get(symbol, symbol))} {op} "
            f"{strip(unit_map.get(symbol, symbol))}{value}"
        )
    if dim_parts:
        clauses.append(
            f"{ui('heading.where_dimensions_are')} "
            f"{join(dim_parts, 'heading.or' if fs.dim_mode == 'or' else 'heading.and')}"
        )
    if clauses:
        parts.append(f" {ui('heading.and')} ".join(clauses))
    heading = ' '.join(parts)
    return (
        heading[0].upper() + heading[1:]
        if heading else f"{ui('heading.all')} {view_label}"
    )


def _dim_latex(conn, dims):
    try:
        if callable(dims):
            try:
                dims = dims(conn)
            except Exception:
                dims = [None] * len(dimension_columns(conn))
        if dims is None:
            return _ui_lookup(_current_locale(), 'error.render_error')
        try:
            var_map, unit_map, dim_map = build_dimension_symbol_triplet(conn)
        except sqlite3.OperationalError as exc:
            logger.warning('Dimension symbol lookup failed: %s', exc)
            var_map = unit_map = dim_map = {}
        return format_dimensions_latex(
            *dims,
            symbols=dimension_symbols(conn),
            variable_symbols=var_map,
            unit_symbols=unit_map,
            dim_symbols=dim_map,
            mode=g.get('dim_mode', 'dim'),
        )
    except Exception:
        return _ui_lookup(_current_locale(), 'error.render_error')


def _with_latex(conn, rows, locale, id_key='id'):
    rows = [dict(row) for row in rows]
    ids = [
        row.get(id_key) for row in rows
        if row.get(id_key) and not row.get('latex')
    ]
    latex_map = (
        render_formulas_latex_batched(conn, ids, locale=locale) if ids else {}
    )
    return [
        row | {
            'latex': (
                latex_map.get(row.get(id_key), '')
                or row.get('latex')
                or ''
            ),
        }
        for row in rows
    ]


def _loc(row, field, locale):
    if (
        isinstance(row, dict)
        and isinstance(row.get(field), str)
        and row[field].strip().startswith('{')
    ):
        row[field] = localise(row[field], locale) or row[field]
    return row


def _loc_all(rows, fields, locale):
    for row in rows:
        for field in fields:
            _loc(row, field, locale)
    return rows


def _render_base(base, locale=None):
    if base is None:
        return (None, '', '')
    name_html, symbol_latex = render_compound_unit(
        base, locale or g.locale
    )
    return (base, name_html, symbol_latex)


def _units_ctx(conn, quantity_id, ref_unit_id=None):
    table = quantity_units_table(
        conn,
        quantity_id,
        g.unit_system,
        ref_unit_id=ref_unit_id,
        tr=_,
    )
    return {
        'units': table['units'],
        'table_data': table['payload'],
        'si_prefixes': table['si_prefixes'],
        'si_prefix_sections': table['si_prefix_sections'],
    }


def _detail_payload(fetch_fn, entity_id, label_key):
    conn = get_db()
    row = fetch_fn(conn, entity_id)
    if not row:
        return (
            None,
            _json(
                {
                    'error': (
                        f"{_ui_lookup(g.locale, label_key)} "
                        f"{_ui_lookup(g.locale, 'error.not_found_detail')}"
                    ),
                },
                404,
            ),
        )
    row = dict(row)
    _attach_breadcrumbs_batched([row], g.locale, _cached_tree(conn))
    return (row, None)


def _build_formula_detail_items(conn, formula_id, locale, tokens=None):
    items = (
        [dict(row) for row in fetch_formula_token_quantities(conn, formula_id)]
        if tokens is None else fetch_detail_items(conn, tokens)
    )
    detail_items = []
    for item in items:
        qid = item.get('quantity_id')
        if not qid:
            cid = item.get('constant_id')
            if not cid:
                continue
            cname = localise(item.get('constant_name') or '', locale) or cid
            rq_id = item.get('related_quantity_id')
            rq_name = (
                localise(item.get('related_quantity_name') or '', locale)
                or rq_id or ''
            )
            rq_symbol = (item.get('related_quantity_symbol') or '').strip()
            if rq_name and rq_symbol:
                paren_html = (
                    f"(${html_module.escape(rq_symbol)}$ "
                    f"{entity_link('quantity', rq_id, rq_name)})"
                )
            elif rq_name:
                paren_html = (
                    f"({entity_link('quantity', rq_id, rq_name)})"
                )
            else:
                paren_html = ''
            base = resolve_constant_base(
                conn,
                {
                    'unit': item.get('constant_unit'),
                    'quantity_id': rq_id,
                },
                system=g.unit_system,
            )
            detail_items.append(_detail_row(
                item.get('constant_symbol') or '',
                entity_link('constant', cid, cname),
                paren_html,
                base,
                locale,
            ))
            continue
        qty_name = localise(item.get('quantity_name') or '', locale) or qid
        orig_symbol = (item.get('quantity_symbol') or '').strip()
        overwrite = localise(item.get('symbol_overwrite') or '', locale)
        has_overwrite = bool(
            overwrite and orig_symbol and overwrite != orig_symbol
        )
        name_override = localise(item.get('name_overwrite') or '', locale)
        quantity_link = entity_link('quantity', qid, qty_name)
        paren_parts = (
            [f'${orig_symbol}$']
            if has_overwrite and orig_symbol else []
        )
        if name_override and qid in marker_ids_in(name_override):
            name_html = expand_quantity_markers(name_override)
        elif name_override:
            name_html = html_module.escape(name_override)
            if has_overwrite and orig_symbol:
                paren_parts.append(quantity_link)
        else:
            name_html = quantity_link
        paren_html = f"({' '.join(paren_parts)})" if paren_parts else ''
        base = resolve_base_unit(
            conn, None, None, qid, system=g.unit_system
        )
        row = _detail_row(
            render_variable_symbol(item, locale),
            name_html,
            paren_html,
            base,
            locale,
        )
        row['qid'] = qid
        detail_items.append(row)
    return detail_items


def _detail_row(symbol_latex, name_html, paren_html, base, locale):
    unit_html, unit_sym = render_compound_unit(base, locale)
    return {
        'symbol_latex': symbol_latex,
        'name_html': str(name_html) if name_html else '',
        'paren_html': str(paren_html) if paren_html else '',
        'default_unit_html': unit_html,
        'default_unit_symbol_latex': unit_sym,
    }


def _format_constant_value(value):
    if value is None:
        return ''
    display_parts = format_sci_parts(value)
    digits = (
        f"{display_parts['int']}.{display_parts['dec']}"
        if display_parts['dec'] else display_parts['int']
    )
    if display_parts['exp'] is None:
        return f"{display_parts['sign']}{digits}"
    return render_sci_latex(
        display_parts['sign'], digits, display_parts['exp']
    )


def _selection_payload_from_request():
    try:
        return normalize_selection_payload(
            decode_selection((request.args.get('sel') or '').strip())
        )
    except ValueError:
        return normalize_selection_payload({})


def _active_ids(payload, key, off_key):
    return [
        item_id for item_id in payload.get(key, [])
        if item_id not in (payload.get(off_key) or {})
    ]


def _show_ids(name):
    payload = _selection_payload_from_request()
    is_formulas = name == 'selected_formulas'
    ids = _active_ids(
        payload,
        'f' if is_formulas else 'q',
        'off' if is_formulas else 'qoff',
    )
    off_key, custom_key = (
        ('off', 'cf') if is_formulas else ('qoff', 'cq')
    )
    has_custom = any(
        entry.get('i') not in (payload.get(off_key) or {})
        for entry in payload.get(custom_key, [])
    )
    return (
        ids,
        request.args.get('show_selected') == '1'
        and 'sel' in request.args
        and bool(ids or has_custom),
        payload,
    )


def _custom_entries(conn, payload, locale, kind):
    is_formula = kind == 'f'
    id_key, over_key, custom_key = (
        ('f', 'fo', 'cf') if is_formula else ('q', 'qo', 'cq')
    )
    wanted = (
        set(payload.get(id_key) or [])
        | {entry.get('i') for entry in payload.get(custom_key) or []}
    )

    def build(sid, snap):
        name = (snap.get('n') or '').strip() or sid
        if not is_formula:
            return {
                'id': sid,
                'name': name,
                'symbol': snap.get('s') or '',
                'unit_latex': wrap_symbol_in_latex(snap.get('u') or ''),
            }
        tokens = compact_to_token_dicts(snap.get('t') or [])
        if not tokens:
            return None
        try:
            latex = render_tokens_latex(conn, tokens, locale=locale)
        except Exception:
            return None
        return {'id': sid, 'name': name, 'latex': latex} if latex else None

    seen = {}
    for item in payload.get(custom_key, []):
        sid = item.get('i')
        if sid and sid in wanted and sid not in seen:
            seen[sid] = build(sid, item)
    customs = [entry for entry in seen.values() if entry is not None]
    modified = {
        sid: entry
        for sid, snap in (payload.get(over_key) or {}).items()
        if sid in wanted and (entry := build(sid, snap)) is not None
    }
    return (customs, modified)


def _order_by_ids(rows, ids):
    by_id = {row.get('id'): row for row in rows}
    return [by_id[item_id] for item_id in ids if item_id in by_id]


def _fetch_by_ids(conn, table, ids):
    if not ids:
        return []
    marks = ','.join(('?' for _ in ids))
    extra = ' AND hidden = 0' if table == 'quantity' else ''
    cols = 'id, name, symbol' if table == 'quantity' else 'id, name'
    rows = conn.execute(
        f'SELECT {cols} FROM {table} WHERE id IN ({marks}){extra}',
        ids,
    )
    return _order_by_ids([dict(row) for row in rows], ids)


def _enrich_quantities(conn, rows, locale, system):
    rows = [dict(row) for row in rows]
    base_map = select_base_units_batched(
        conn, [row['id'] for row in rows], system
    )
    return [
        row | {
            'unit_latex': render_compound_unit(
                base_map.get(row['id']), locale
            )[1],
        }
        for row in rows
    ]


def _loc_name(item, locale):
    return localise(item.get('name'), locale) or item['id']


def _quantity_row(row, locale):
    return {
        'id': row['id'],
        'name': _loc_name(row, locale),
        'symbol': row.get('symbol') or '',
        'unit_latex': row.get('unit_latex') or '',
    }


def _filtered_formulas(conn, fs, topic_filter):
    use_filtered = (
        (topic_filter or fs.diff_min > MIN_DIFFICULTY
         or fs.diff_max < MAX_DIFFICULTY)
        and not fs.has_dimension_filter
        and not fs.quantity_ids
    )
    formulas = [dict(row) for row in (
        fetch_formulas_filtered(
            conn,
            topic_ids=topic_filter or None,
            diff_min=fs.diff_min,
            diff_max=fs.diff_max,
        ) if use_filtered else fetch_all_formulas(conn)
    )]
    formulas = [
        formula for formula in formulas
        if _passes_topic_difficulty(formula, topic_filter, fs)
    ]
    if fs.has_dimension_filter:
        dim_map = compute_all_formula_dimensions(
            conn, {formula['id'] for formula in formulas}
        )
        formulas = [
            formula for formula in formulas
            if dimension_matches(
                dim_map.get(formula['id'], {}),
                fs.dimension_filter,
                fs.dim_mode,
                conn,
            )
        ]
    if fs.quantity_ids:
        matching_ids = fetch_formulas_with_quantities(
            conn, fs.quantity_ids, fs.quantity_mode
        )
        if matching_ids is not None:
            formulas = [
                formula for formula in formulas
                if formula['id'] in matching_ids
            ]
    return formulas


def _filtered_quantities(conn, fs, topic_filter):
    dim_qty_ids = (
        set(dimension_quantity_ids(conn).values())
        if fs.base_quantity_only else None
    )
    use_filtered = (
        (topic_filter or fs.diff_min > MIN_DIFFICULTY
         or fs.diff_max < MAX_DIFFICULTY)
        and not fs.has_dimension_filter
        and not fs.quantity_ids
        and dim_qty_ids is None
    )
    all_rows = [dict(row) for row in (
        fetch_quantities_filtered(
            conn,
            topic_ids=topic_filter or None,
            diff_min=fs.diff_min,
            diff_max=fs.diff_max,
        ) if use_filtered else fetch_all_quantities(conn)
    )]
    return [
        quantity for quantity in all_rows
        if _passes_topic_difficulty(quantity, topic_filter, fs)
        and (
            not fs.has_dimension_filter
            or dimension_matches(
                quantity, fs.dimension_filter, fs.dim_mode, conn
            )
        )
        and (
            not fs.quantity_ids or quantity['id'] in fs.quantity_ids
        )
        and (dim_qty_ids is None or quantity['id'] in dim_qty_ids)
    ]


def _pagination_params(args):
    DEFAULT_PER_PAGE = 100
    MAX_PER_PAGE = 500
    per_page = max(
        1,
        min(
            parse_int_or(args.get('per_page'), DEFAULT_PER_PAGE),
            MAX_PER_PAGE,
        ),
    )
    page = max(parse_int_or(args.get('page'), 1), 1)
    return (page, per_page)


def _paginate_list(items, page, per_page):
    total = len(items)
    total_pages = max(1, (total + per_page - 1) // per_page)
    page = max(1, min(page, total_pages))
    start = (page - 1) * per_page
    return (
        items[start:start + per_page],
        {
            'page': page,
            'per_page': per_page,
            'total': total,
            'total_pages': total_pages,
        },
    )


def _page_batch(rows, locale, tree):
    page, per_page = _pagination_params(request.args)
    page_items, pagination = _paginate_list(rows, page, per_page)
    _attach_breadcrumbs_batched(
        page_items,
        locale,
        tree,
        name_map=_cached_name_map(tree, locale),
        parent_map=_cached_indices(tree)['parent'],
    )
    return (page_items, pagination)


def _json_body(*, force=False):
    try:
        body = request.get_json(silent=True, force=force)
        return body if isinstance(body, dict) else None
    except Exception:
        return None


def _equation_overrides():
    overrides = (_json_body() or {}).get('overrides')
    if not isinstance(overrides, dict):
        return {}
    return {
        key: value for key, value in overrides.items()
        if isinstance(value, dict)
    }


def _formula_variables(conn, tokens, locale):
    ids = [
        token['quantity_id'] for token in tokens
        if token.get('token_kind') == 'quantity'
    ]
    by_id = {}
    variables = []
    if ids:
        marks = ','.join(('?' for _ in ids))
        by_id = {
            row['id']: dict(row)
            for row in conn.execute(
                f'SELECT id, name, symbol FROM quantity '
                f'WHERE id IN ({marks})',
                ids,
            )
        }
    for pos, tok in enumerate(tokens, start=1):
        if tok.get('token_kind') != 'quantity':
            continue
        row = by_id.get(tok['quantity_id'])
        if row is None:
            continue
        qid = tok['quantity_id']
        variables.append({
            'key': quantity_token_key(qid, tok.get('label'), pos),
            'id': qid,
            'alias': tok.get('label') or '',
            'symbol': row.get('symbol') or '',
            'name': localise(row.get('name'), locale) or qid,
            'symbol_overwrite': tok.get('symbol_overwrite') or '',
            'name_overwrite': tok.get('name_overwrite') or '',
        })
    return variables


@app.route('/api/bootstrap')
def bootstrap():
    conn = get_db()
    locale = g.locale
    var_map, unit_map, dim_map = {}, {}, {}
    dim_qty_names = {}
    try:
        var_map, unit_map, dim_map = build_dimension_symbol_triplet(conn)
    except sqlite3.OperationalError as exc:
        logger.warning('Dimension symbol lookup failed: %s', exc)
    try:
        qty_ids = dimension_quantity_ids(conn)
        if qty_ids:
            qid_to_name = {
                qid: localise(name, locale)
                for qid, name in fetch_quantities_by_ids(
                    conn, qty_ids.values()
                ).items()
            }
            dim_qty_names = {
                sym: qid_to_name.get(qid, '')
                for sym, qid in qty_ids.items()
            }
    except sqlite3.OperationalError as exc:
        logger.warning('Base dimension names unavailable: %s', exc)
    try:
        dim_symbol_list = dimension_symbols(conn)
    except sqlite3.OperationalError:
        dim_symbol_list = []
    merged_ui = {}
    for code in reversed(locale_chain(locale)):
        for cat, children in LOCALES.get(code, {}).get('ui', {}).items():
            merged_ui.setdefault(cat, {}).update(children)
    seo_description = seo_keywords = ''
    for code in locale_chain(locale):
        meta = LOCALES.get(code, {}).get('meta', {})
        if meta.get('seoDescription') or meta.get('seoKeywords'):
            seo_description = meta.get('seoDescription', '')
            seo_keywords = meta.get('seoKeywords', '')
            break
    return _json({
        'locale': locale,
        'seo_description': seo_description,
        'seo_keywords': seo_keywords,
        'locales': [
            {
                'code': code,
                'name': loc.get('meta', {}).get('name', code),
            }
            for code, loc in sorted(LOCALES.items())
        ],
        'ui': merged_ui,
        'dim_symbols': {
            'var': var_map,
            'unit': unit_map,
            'dim': dim_map,
        },
        'dimension_symbol_list': dim_symbol_list,
        'dim_qty_names': dim_qty_names,
        'filter_op_symbols': _operator_display_symbols(conn),
        'unit_system': g.unit_system,
        'dim_mode': g.dim_mode,
        'export_format': request.cookies.get('sf_export_format', 'csv'),
    })


@app.route('/api/tree')
def tree_data():
    conn = get_db()
    fs = parse_filter_state(request.args, conn)
    tree = _cached_tree(conn)
    indices = _cached_indices(tree)
    compressed = compress_selection(tree, fs.topic_ids, _indices=indices)
    name_map = _cached_name_map(tree, g.locale)
    if (
        not compressed
        and not fs.exclude_all
        and not fs.topic_ids_provided
    ):
        compressed = {row['id'] for row in tree} if tree else set()

    def conv(node):
        return {
            'id': node['id'],
            'name': name_map.get(node['id'], node['id']),
            'state': {'checked': node['id'] in compressed},
            'children': [
                conv(child) for child in node.get('children') or []
            ],
        }

    return _json({
        'nodes': [conv(root) for root in tree] if tree else [],
    })


@app.route('/api/formulas')
def api_formulas():
    allowed, default = (FORMULA_SORT_KEYS, DEFAULT_FORMULA_SORT)
    conn, fs, tree, compressed, sort_key, topic_filter = _list_base(
        request.args, allowed, default
    )
    locale = g.locale
    if fs.exclude_all or (fs.topic_ids_provided and not fs.topic_ids):
        return _json({
            'items': [],
            'heading': _ui_lookup(locale, 'detail.formulas_no_results'),
            'sort': sort_key,
            'available_sorts': allowed,
            'default_sort': default,
            'pagination': {
                'page': 1,
                'per_page': 0,
                'total': 0,
                'total_pages': 1,
            },
        })
    filtered = _filtered_formulas(conn, fs, topic_filter)
    sel, show_only, payload = _show_ids('selected_formulas')
    if show_only:
        customs, modified = _custom_entries(conn, payload, locale, 'f')
        filtered = _order_by_ids(
            [dict(row) for row in fetch_all_formulas(conn)], sel
        )
        existing = {row['id'] for row in filtered}
        off = payload.get('off') or {}
        filtered += [
            entry for entry in customs
            if entry['id'] not in off and entry['id'] not in existing
        ]
    else:
        modified = {}
        filtered = sort_formulas(conn, filtered, sort_key, locale)
    page_items, pagination = _page_batch(filtered, locale, tree)
    page_items = _with_latex(conn, page_items, locale)
    _loc_all(page_items, ('name', 'description'), locale)
    for row in page_items:
        if (entry := modified.get(row.get('id'))) is not None:
            row.update(name=entry['name'], latex=entry['latex'])
    heading = (
        f"{_('select.show_selected_only')} ({len(filtered)})"
        if show_only
        else _build_heading(
            _('nav.formulas'), compressed, tree, locale, fs, conn
        )
    )
    return _json({
        'items': page_items,
        'heading': heading,
        'sort': sort_key,
        'available_sorts': allowed,
        'default_sort': default,
        'pagination': pagination,
    })


@app.route('/api/quantities')
def api_quantities():
    conn, fs, tree, compressed, sort_key, topic_filter = _list_base(
        request.args, QUANTITY_SORT_KEYS, DEFAULT_QUANTITY_SORT
    )
    locale = g.locale
    fs.quantity_mode = 'or'
    if fs.exclude_all or (fs.topic_ids_provided and not fs.topic_ids):
        return _json({
            'items': [],
            'heading': _ui_lookup(locale, 'detail.quantities_no_results'),
            'sort': sort_key,
            'available_sorts': QUANTITY_SORT_KEYS,
            'default_sort': DEFAULT_QUANTITY_SORT,
            'pagination': {
                'page': 1,
                'per_page': 0,
                'total': 0,
                'total_pages': 1,
            },
        })
    filtered = _filtered_quantities(conn, fs, topic_filter)
    qsel, show_only, payload = _show_ids('selected_quantities')
    if show_only:
        qoff = payload.get('qoff') or {}
        qcustoms, qmodified = _custom_entries(conn, payload, locale, 'q')
        filtered = _order_by_ids(
            [dict(row) for row in fetch_all_quantities(conn)], qsel
        )
        for row in filtered:
            if (entry := qmodified.get(row.get('id'))) is not None:
                row.update(
                    name=entry['name'],
                    symbol=entry['symbol'],
                    _snapshot_unit_latex=entry.get('unit_latex') or '',
                )
        existing = {row['id'] for row in filtered}
        filtered += [
            {
                'id': custom['id'],
                'name': custom['name'],
                'symbol': custom['symbol'],
                '_snapshot_unit_latex': custom.get('unit_latex') or '',
            }
            for custom in qcustoms
            if custom['id'] not in qoff and custom['id'] not in existing
        ]
    else:
        filtered = sort_quantities(conn, filtered, sort_key, locale)
    page_items, pagination = _page_batch(filtered, locale, tree)
    system = g.unit_system
    base_map = select_base_units_batched(
        conn,
        [
            quantity['id'] for quantity in page_items
            if '_snapshot_unit_latex' not in quantity
        ],
        system,
    )
    for quantity in page_items:
        _loc(quantity, 'name', locale)
        snap = quantity.pop('_snapshot_unit_latex', None)
        if snap is not None:
            quantity['default_unit_symbol_latex'] = snap
            quantity.setdefault('default_unit_html', '')
        else:
            (
                quantity['default_unit_html'],
                quantity['default_unit_symbol_latex'],
            ) = render_compound_unit(base_map.get(quantity['id']), locale)
    if show_only:
        heading = f"{_('select.show_selected_only')} ({len(filtered)})"
    elif fs.base_quantity_only:
        heading = _('detail.base_quantities')
    else:
        heading = _build_heading(
            _('detail.quantities'), compressed, tree, locale, fs, conn
        )
    return _json({
        'items': page_items,
        'heading': heading,
        'sort': sort_key,
        'available_sorts': QUANTITY_SORT_KEYS,
        'default_sort': DEFAULT_QUANTITY_SORT,
        'pagination': pagination,
    })


@app.route('/api/search')
def api_search():
    query = request.args.get('q', '').strip()[:SEARCH_QUERY_MAX_LENGTH]
    conn = get_db()
    locale = g.locale
    sort_key = normalize_sort(
        request.args.get('sort'), SEARCH_SORT_KEYS, DEFAULT_SEARCH_SORT
    )
    hits = search_entities(conn, query, locale=locale)
    meta_by_kind = fetch_search_meta(conn, hits)
    hits = sort_search_rows(conn, hits, sort_key, locale, meta_by_kind)
    meta = {
        kind: meta_by_kind.get(kind, {})
        for kind in ('formula', 'quantity', 'unit', 'constant')
    }
    detail_keys = {
        'formula': 'detail.formula',
        'quantity': 'detail.quantity',
        'unit': 'detail.unit',
        'constant': 'detail.constant',
    }
    ids = [
        entity_id for kind, entity_id, _ in hits if kind == 'formula'
    ]
    latex_map = (
        render_formulas_latex_batched(conn, ids, locale=locale)
        if ids else {}
    )
    results = []
    for kind, entity_id, display_name in hits:
        if kind not in meta:
            continue
        item_meta = meta[kind].get(entity_id, {})
        item = {
            'kind': kind,
            'id': entity_id,
            'href': f'/{kind}/{entity_id}',
            'relation': _ui_lookup(locale, detail_keys[kind]),
        }
        if kind == 'formula':
            item['latex'] = latex_map.get(entity_id, '') or ''
            item['name'] = (
                display_name or item_meta.get('name_en') or ''
            )
        else:
            item['symbol'] = item_meta.get('symbol') or ''
            if (
                kind == 'unit' and not display_name
                and item_meta.get('name')
            ):
                item['name'] = localise(item_meta['name'], locale)
            else:
                item['name'] = display_name or ''
        results.append(item)
    page, per_page = _pagination_params(request.args)
    page_results, pagination = _paginate_list(results, page, per_page)
    return _json({
        'query': query,
        'items': page_results,
        'pagination': pagination,
        'sort': sort_key,
        'available_sorts': SEARCH_SORT_KEYS,
        'default_sort': DEFAULT_SEARCH_SORT,
    })


@app.route('/api/search-suggestions')
def search_suggestions():
    query = request.args.get('q', '').strip()[:SUGGEST_QUERY_MAX_LENGTH]
    suggestions = search_entities(
        get_db(), query, limit=8, locale=_current_locale()
    )
    return _json(
        {
            'suggestions': [
                {
                    'id': hit[1],
                    'kind': hit[0],
                    'heading': hit[2] or hit[1],
                }
                for hit in suggestions
            ],
        },
        max_age=60,
    )


@app.route('/api/quantities-filter')
def quantities_filter_data():
    locale = _current_locale()
    try:
        rows = fetch_all_quantities(get_db())
    except sqlite3.OperationalError:
        rows = []
    return _json(
        {
            'quantities': [
                {
                    'id': quantity['id'],
                    'name': localise(quantity['name'], locale),
                    'symbol': quantity['symbol'] or '',
                }
                for quantity in rows
            ],
        },
        max_age=3600,
    )


@app.route('/api/latex2unicode')
def latex2unicode():
    return _json(
        {
            'unicode': _latex_to_unicode(request.args.get('tex', '')[:4000]),
        },
        max_age=86400,
    )


@app.route('/api/units-column')
def units_column_data():
    qid = (request.args.get('quantity') or '').strip()[:100]
    ref = (request.args.get('ref') or '').strip()[:200]
    ids = [
        item_id for item_id in request.args.getlist('id')
        if re.fullmatch('[A-Za-z0-9_-]+', item_id or '')
    ][:300]
    if (
        not qid
        or not re.fullmatch('[A-Za-z0-9_-]+', qid)
        or not ref
        or not ids
    ):
        return _err_json('error.params_required')
    try:
        column = units_column(
            get_db(), qid, ref, ids, _current_locale()
        )
    except ValueError as exc:
        return _json({'error': str(exc)[:200]}, 400)
    return _json({'ref': ref, 'column': column}, max_age=3600)


@app.route('/api/formula/<formula_id>')
def api_formula_detail(formula_id):
    conn = get_db()
    locale = g.locale
    row, err = _detail_payload(
        fetch_formula, formula_id, 'detail.formula'
    )
    if err:
        return err
    formula_sql, token_sql = build_formula_insert_sql(conn, formula_id)
    latex = render_formula_latex(conn, formula_id, locale=locale)
    relations = _with_latex(
        conn,
        fetch_formula_relations(conn, formula_id),
        locale,
        id_key='related_id',
    )
    _loc_all(relations, ('name',), locale)
    _loc(row, 'name', locale)
    _loc(row, 'description', locale)
    return _json({
        'formula': row,
        'latex': latex,
        'latex_unicode': _latex_to_unicode(latex),
        'relations': relations,
        'detail_items': _build_formula_detail_items(
            conn, formula_id, locale
        ),
        'dim_latex': _dim_latex(
            conn, lambda c: compute_formula_dimensions(c, formula_id)
        ),
        'links': safe_json_list(row.get('links')),
        'formula_sql': formula_sql,
        'token_sql': token_sql,
    })


@app.route('/api/quantity/<quantity_id>')
def api_quantity_detail(quantity_id):
    conn = get_db()
    locale = g.locale
    quantity, err = _detail_payload(
        fetch_quantity, quantity_id, 'detail.quantity'
    )
    if err:
        return err
    primary, non_primary = fetch_quantity_formulas_by_side(conn, quantity_id)
    constants = []
    for const_row in fetch_quantity_constants(conn, quantity_id):
        constant = dict(const_row)
        _loc(constant, 'name', locale)
        constant['value_latex'] = _format_constant_value(constant['value'])
        constant['unit_symbol_latex'] = _render_base(
            resolve_constant_base(
                conn, constant, system=g.unit_system
            ),
            locale,
        )[2]
        constants.append(constant)
    _loc(quantity, 'name', locale)
    _loc(quantity, 'description', locale)
    return _json({
        'quantity': quantity,
        'primary_formulas': _loc_all(
            _with_latex(conn, primary, locale), ('name',), locale
        ),
        'nonprimary_formulas': _loc_all(
            _with_latex(conn, non_primary, locale), ('name',), locale
        ),
        'related_formulas': _loc_all(
            _with_latex(
                conn,
                fetch_quantity_related_formulas(conn, quantity_id),
                locale,
            ),
            ('name',),
            locale,
        ),
        'constants': constants,
        'dim_latex': _dim_latex(
            conn, dimensions_from_row(quantity, conn)
        ),
        **_units_ctx(conn, quantity_id),
    })


@app.route('/api/constant/<constant_id>')
def api_constant_detail(constant_id):
    conn = get_db()
    locale = g.locale
    constant, err = _detail_payload(
        fetch_constant, constant_id, 'detail.constant'
    )
    if err:
        return err
    if constant.get('related_quantity_id'):
        constant['quantity_name_localized'] = (
            localise(constant.get('related_quantity_name'), locale)
            or constant.get('related_quantity_id')
        )
    _loc(constant, 'name', locale)
    _loc(constant, 'description', locale)
    constant_value = constant.get('value')
    base, default_unit_html, unit_symbol_latex = _render_base(
        resolve_constant_base(conn, constant, system=g.unit_system),
        locale,
    )
    constant_qid = (
        constant.get('quantity_id') or constant.get('related_quantity_id')
    )
    constant_unit = constant.get('unit')
    display = (
        format_sci_parts(constant_value)
        if constant_value is not None else None
    )
    value_latex = ''
    if display:
        parts = [
            '\\htmlClass{cv-int}{'
            + display['sign']
            + (display['int'] or '0')
            + '}',
        ]
        if display['dec']:
            parts.append('\\htmlClass{cv-dot}{.}')
            parts.extend(
                f'\\htmlClass{{cv-dec}}{{{digit}}}'
                for digit in display['dec']
            )
        if display['exp'] is not None:
            parts.append(
                '\\htmlClass{cv-times}{\\times}10^{'
                + str(display['exp'])
                + '}'
            )
        value_latex = ''.join(parts)
    units_rows = []
    if constant_value is not None and (constant_qid or constant_unit):
        if base:
            units_rows.append({
                'symbol_latex': unit_symbol_latex,
                'name_html': default_unit_html,
                'system': base.get('system') or None,
                'value_latex': _format_constant_value(constant_value),
            })
        seen_values = (
            {units_rows[0]['value_latex']} if units_rows else set()
        )
        if base and constant_qid:
            base_unit_ids = (
                {
                    unit_id
                    for unit_id, _ in parse_compound_unit(base['unit'])
                }
                if base['kind'] == 'compound_unit' else {base['id']}
            )
            graph = UnitGraph(conn, constant_qid, locale)
            for unit_row in fetch_quantity_units(conn, constant_qid):
                unit = dict(unit_row)
                if unit['id'] in base_unit_ids:
                    continue
                converted = convert_value(
                    constant_value, base['id'], unit['id'], graph
                )
                if converted is None:
                    continue
                converted_latex = _format_constant_value(converted)
                if converted_latex in seen_values:
                    continue
                seen_values.add(converted_latex)
                units_rows.append({
                    'symbol_latex': wrap_symbol_in_latex(unit['symbol']),
                    'name_html': unit_name_link(unit['id']),
                    'system': unit.get('system') or None,
                    'value_latex': converted_latex,
                })
    return _json({
        'constant': constant,
        'links': safe_json_list(constant.get('links')),
        'formulas': _loc_all(
            _with_latex(
                conn,
                fetch_constant_formulas(conn, constant_id),
                locale,
            ),
            ('name',),
            locale,
        ),
        'dim_latex': _dim_latex(
            conn,
            lambda c: constant_dimensions(c, constant_qid, constant_unit),
        ),
        'display': display,
        'value_latex': value_latex,
        'unit_symbol_latex': unit_symbol_latex,
        'units': units_rows,
    })


@app.route('/api/unit/<unit_id>')
def api_unit_detail(unit_id):
    conn = get_db()
    unit, err = _detail_payload(fetch_unit, unit_id, 'detail.unit')
    if err:
        return err
    locale = g.locale
    qty = fetch_quantity(conn, unit['quantity_id'])
    unit['quantity_name_localized'] = (
        localise(qty['name'], locale) if qty
        else unit.get('quantity_id', '')
    )
    unit['name_localized'] = localise(unit['name'], locale) or unit_id
    if qty:
        ctx = _units_ctx(
            conn, unit['quantity_id'], ref_unit_id=unit_id
        )
        dim_latex = _dim_latex(conn, dimensions_from_row(qty, conn))
        difficulty = qty['difficulty']
    else:
        ctx = {
            'units': None,
            'table_data': None,
            'si_prefixes': None,
            'si_prefix_sections': None,
        }
        dim_latex = ''
        difficulty = None
    return _json({
        'unit': unit,
        'fixed_ref': True,
        'quantity': (
            {
                'id': qty['id'],
                'name': localise(qty['name'], locale),
                'difficulty': difficulty,
            }
            if qty else None
        ),
        'dim_latex': dim_latex,
        **ctx,
    })


@app.route('/export')
def export():
    fmt = (
        request.args.get('format')
        or request.cookies.get('sf_export_format', 'csv')
    )
    if fmt not in ('csv', 'zip', 'xlsx', 'ods', 'sql'):
        return _err_json('error.unknown_format')
    payload, mimetype, filename = export_payload(
        get_db(), 'zip' if fmt == 'csv' else fmt
    )
    resp = Response(
        payload,
        mimetype=mimetype,
        headers={
            'Content-Disposition': f'attachment; filename="{filename}"',
        },
    )
    resp.set_cookie(
        'sf_export_format',
        fmt,
        max_age=365 * 24 * 3600,
        path='/',
        httponly=True,
        samesite='Lax',
        secure=app.config.get('SESSION_COOKIE_SECURE', False),
    )
    return resp


@app.route('/api/selection-preview', methods=['GET', 'POST'])
def selection_preview():
    conn = get_db()
    locale = _current_locale()
    system = g.unit_system
    payload = None
    if request.method == 'POST' and (body := _json_body()) is not None:
        if isinstance(body.get('sel'), str) and body.get('sel'):
            try:
                payload = decode_selection(body['sel'])
            except ValueError:
                payload = normalize_selection_payload(body)
        elif body:
            payload = normalize_selection_payload(body)
    if payload is None:
        payload = _selection_payload_from_request()
    f_ids = _active_ids(payload, 'f', 'off')
    q_ids = _active_ids(payload, 'q', 'qoff')
    formulas = _with_latex(
        conn, _fetch_by_ids(conn, 'formula', f_ids), locale
    )
    q_rows = _enrich_quantities(
        conn,
        _fetch_by_ids(conn, 'quantity', q_ids),
        locale,
        system,
    )
    customs, modified = _custom_entries(conn, payload, locale, 'f')
    qcustoms, qmodified = _custom_entries(conn, payload, locale, 'q')
    for row in q_rows:
        if (entry := qmodified.get(row.get('id'))) is not None:
            row.update(
                name=entry['name'],
                symbol=entry['symbol'],
                unit_latex=entry.get('unit_latex') or '',
            )
    active_customs = [
        custom for custom in customs
        if custom['id'] not in (payload.get('off') or {})
    ]
    for formula in formulas:
        if (entry := modified.get(formula.get('id'))) is not None:
            formula.update(latex=entry['latex'], name=entry['name'])
    existing = {formula['id'] for formula in formulas}
    formulas += [
        custom for custom in active_customs
        if custom['id'] not in existing
    ]
    db_qids = {row['id'] for row in q_rows}
    custom_quantities = [
        custom for custom in qcustoms
        if custom['id'] not in (payload.get('qoff') or {})
        and custom['id'] not in db_qids
    ]
    new_quantities = []
    if f_ids:
        marks = ','.join(('?' for _ in f_ids))
        seen_rows = [
            dict(row)
            for row in conn.execute(
                'SELECT DISTINCT q.id, q.name, q.symbol '
                'FROM formula_token ft '
                'JOIN quantity q ON q.id = ft.quantity_id '
                f'WHERE ft.formula_id IN ({marks}) AND q.hidden = 0',
                f_ids,
            )
        ]
        qset = set(q_ids) | {
            custom['id'] for custom in custom_quantities
        }
        new_quantities = sorted(
            (
                row
                for row in _enrich_quantities(
                    conn, seen_rows, locale, system
                )
                if row['id'] not in qset
            ),
            key=lambda row: _loc_name(row, locale),
        )
    return _json(
        {
            'formulas': [
                {
                    'id': formula['id'],
                    'name': _loc_name(formula, locale),
                    'latex': formula.get('latex') or '',
                }
                for formula in formulas
            ],
            'quantities': [
                _quantity_row(row, locale) for row in q_rows
            ],
            'custom_quantities': [
                _quantity_row(row, locale)
                for row in custom_quantities
            ],
            'in_formula_new': [
                _quantity_row(row, locale)
                for row in new_quantities
            ],
        },
        max_age=60,
    )


@app.route('/api/selection-share', methods=['POST'])
def selection_share():
    if (body := _json_body(force=True)) is None:
        return _err_json('error.params_required')
    try:
        token = encode_selection(body)
    except ValueError as exc:
        return _json({'error': str(exc)[:200]}, 400)
    return _json({'sel': token}, max_age=60)


@app.route('/api/selection-resolve', methods=['GET', 'POST'])
def selection_resolve():
    token = ''
    if request.method == 'POST' and (body := _json_body()) is not None:
        sel = body.get('sel')
        if not isinstance(sel, str):
            return _json({'error': 'sel must be a string'}, 400)
        token = sel.strip()
    if not token:
        token = (request.args.get('sel') or '').strip()
    try:
        payload = decode_selection(token)
    except ValueError as exc:
        return _json({'error': str(exc)[:200]}, 400)
    return _json(payload, max_age=60)


@app.route('/api/formula-tokens')
def formula_tokens():
    sid = (request.args.get('id') or '').strip()[:80]
    if not sid:
        return _err_json('error.params_required')
    conn = get_db()
    locale = _current_locale()
    row = fetch_formula(conn, sid)
    if row is None:
        return _err_json('error.not_found', 404)
    tokens = []
    rows = conn.execute(
        'SELECT * FROM formula_token WHERE formula_id = ? '
        'ORDER BY position',
        (sid,),
    ).fetchall()
    for token_row in rows:
        kind = token_row['token_kind']
        if kind == 'quantity':
            entry = {
                'token_kind': 'quantity',
                'quantity_id': token_row['quantity_id'],
            }
            symbol_overwrite = localise(
                token_row['symbol_overwrite'] or '', locale
            )
            if symbol_overwrite:
                entry['symbol_overwrite'] = symbol_overwrite
            name_overwrite = localise(
                token_row['name_overwrite'] or '', locale
            )
            if name_overwrite:
                entry['name_overwrite'] = name_overwrite
            tokens.append(entry)
        elif kind in ('constant', 'number', 'operator'):
            if kind == 'number':
                tokens.append({
                    'token_kind': kind,
                    'value': token_row['value'],
                })
            else:
                tokens.append({
                    'token_kind': kind,
                    f'{kind}_id': token_row[f'{kind}_id'],
                })
    if not tokens:
        return _err_json('error.not_found', 404)

    def node_to_equation(node):
        if node.kind == 'quantity':
            label = node.label or ''
            if label and ']' not in label and '[' not in label:
                return f'{node.quantity_id}[{label}]'
            return node.quantity_id
        if node.kind in ('constant', 'number'):
            if node.kind == 'constant':
                return node.constant_id
            return repr(node.value)
        operator_id = node.operator_id
        kids = [node_to_equation(child) for child in node.children]
        if node.fixity == 'prefix':
            return f"({operator_id} {' '.join(kids)})"
        if node.fixity == 'postfix':
            return f'({kids[0]} {operator_id})'
        parts = [kids[0]]
        for child in kids[1:]:
            parts.append(operator_id)
            parts.append(child)
        return f"({' '.join(parts)})"

    try:
        equation = node_to_equation(reduce_rpn_to_tree(conn, tokens))
    except ValueError as exc:
        return _json({'error': str(exc)[:200]}, 400)
    return _json(
        {
            'id': sid,
            'name': localise(row['name'], locale) or sid,
            'equation': equation,
            'tokens': token_dicts_to_compact(tokens),
            'variables': _formula_variables(conn, tokens, locale),
        },
        max_age=3600,
    )


@app.route('/api/formula-parse', methods=['POST'])
def formula_parse():
    body = _json_body() or {}
    equation = body.get('equation')
    if not isinstance(equation, str):
        return _json({'error': 'equation must be a string'}, 400)
    error = check_equation_length(
        equation, CREATE_EQUATION_MAX_LENGTH
    )[1]
    if error:
        return _json({'error': error}, 400)
    conn = get_db()
    locale = _current_locale()
    try:
        tokens = parse_equation(conn, equation)
    except ValueError as exc:
        return _json({'error': str(exc)[:200]}, 400)
    if not tokens:
        return _err_json('error.params_required')
    overrides = _equation_overrides()
    for pos, tok in enumerate(tokens, start=1):
        if tok.get('token_kind') != 'quantity':
            continue
        key = quantity_token_key(
            tok.get('quantity_id'), tok.get('label'), pos
        )
        ov = overrides.get(key) or {}
        tok.update({
            key_name: value
            for key_name, value in (
                ('symbol_overwrite', ov.get('symbol')),
                ('name_overwrite', ov.get('name')),
            )
            if value
        })
    try:
        latex = render_tokens_latex(conn, tokens, locale=locale)
    except Exception as exc:
        return _json({'error': str(exc)[:200]}, 400)
    if not latex:
        return _err_json('error.not_found', 400)
    return _json(
        {
            'latex': latex,
            'tokens': token_dicts_to_compact(tokens),
            'variables': _formula_variables(conn, tokens, locale),
        },
        max_age=60,
    )


@app.route('/api/quantity-fields')
def quantity_fields():
    sid = (request.args.get('id') or '').strip()[:80]
    if not sid:
        return _err_json('error.params_required')
    conn = get_db()
    locale = _current_locale()
    row = fetch_quantity(conn, sid)
    if row is None:
        return _err_json('error.not_found', 404)
    base = select_base_unit(
        conn, sid, getattr(g, 'unit_system', None) or 'SI'
    )
    if base is not None:
        if base.get('kind') != 'compound_unit':
            unit = base.get('symbol') or ''
        else:
            unit = base.get('symbol_overwrite') or ''
    else:
        unit = ''
    return _json(
        {
            'id': sid,
            'name': localise(row['name'], locale) or sid,
            'symbol': row['symbol'] or '',
            'unit': unit,
        },
        max_age=3600,
    )


@app.route('/api/filter-ids')
def filter_ids():
    view = request.args.get('view')
    locale = _current_locale()
    if view == 'formulas':
        conn, fs, tree, compressed, sort_key, topic_filter = _list_base(
            request.args, FORMULA_SORT_KEYS, DEFAULT_FORMULA_SORT
        )
        ids = [
            formula['id']
            for formula in sort_formulas(
                conn,
                _filtered_formulas(conn, fs, topic_filter),
                sort_key,
                locale,
            )
        ]
    elif view == 'quantities':
        conn, fs, tree, compressed, sort_key, topic_filter = _list_base(
            request.args, QUANTITY_SORT_KEYS, DEFAULT_QUANTITY_SORT
        )
        ids = [
            quantity['id']
            for quantity in sort_quantities(
                conn,
                _filtered_quantities(conn, fs, topic_filter),
                sort_key,
                locale,
            )
        ]
    else:
        return _err_json('error.params_required')
    return _json({'ids': ids}, max_age=60)


@app.route('/api/create/preview', methods=['POST'])
def create_preview():
    body = _json_body() or {}
    equation = body.get('equation')
    if not isinstance(equation, str):
        return _json({'error': 'equation must be a string'}, 400)
    error = check_equation_length(
        equation, CREATE_EQUATION_MAX_LENGTH
    )[1]
    if error:
        return _json({'error': error}, 400)
    conn = get_db()
    result = parse_and_preview_equation(
        conn,
        equation.strip(),
        locale=g.locale,
        dim_caches=None,
        overrides=_equation_overrides(),
        dim_mode=g.get('dim_mode', 'dim'),
    )
    if result.get('error') or not result.get('latex'):
        return _json(result)
    for variable in result.get('variables') or []:
        _loc(variable, 'name', g.locale)
    result['detail_items'] = _build_formula_detail_items(
        conn, None, g.locale, tokens=result['tokens']
    )
    return _json(result)


@app.route('/api/create/token-sidebar')
def create_token_sidebar():
    conn, locale = (get_db(), g.locale)
    sections = []
    sources = (
        ('detail.quantities', 'qty', fetch_all_quantities(conn)),
        ('nav.constants', 'const', fetch_all_constants(conn)),
        ('nav.operators', 'op', fetch_all_operators(conn)),
    )
    for key, kind, rows in sources:
        items = []
        for row in rows:
            item = dict(row)
            if kind == 'op':
                try:
                    arity = max(min(int(item.get('arity') or 2), 4), 1)
                except (TypeError, ValueError):
                    arity = 2
                try:
                    sym_text = render_op_template(
                        item.get('latex_template') or '[[0]] [[1]]',
                        ['x', 'y', 'z', 'w'][:arity],
                        [operand_info('operator')] * arity,
                        item.get('id'),
                    )
                except (ValueError, KeyError, TypeError):
                    sym_text = item.get('symbol') or item.get('id') or ''
                insert = item.get('symbol') or item['id']
                name = item['id']
                search = f"{item['id']} {item.get('symbol') or ''}"
                aliases = safe_json_list(item.get('aliases'))
                display_symbol = next(
                    (
                        alias for alias in aliases
                        if isinstance(alias, str) and alias
                    ),
                    '',
                ) or item['id']
            else:
                sym_text = item.get('symbol') or ''
                name = localise(item.get('name') or '', locale)
                insert = item['id']
                search = (
                    f"{item['id']} {item.get('symbol') or ''} "
                    f"{item.get('name') or ''}"
                )
                aliases = None
                display_symbol = item.get('symbol') or ''
            items.append({
                'id': item['id'],
                'kind': kind,
                'symbol': item.get('symbol') or '',
                'display_symbol': display_symbol,
                'name': name,
                'insert': insert,
                'latex': sym_text,
                'search': search.lower(),
                'arity': item.get('arity') if kind == 'op' else None,
                'aliases': aliases,
            })
        sections.append({
            'id': f'token-{kind}',
            'label': _(key),
            'kind': kind,
            'items': items,
        })
    return _json({
        'sections': sections,
        'search_placeholder': _('create.search_placeholder'),
        'no_results': _('create.no_results'),
    })


@app.route('/api/create/languages')
def create_languages():
    items = [
        {'code': code, 'name': loc.get('meta', {}).get('name', code)}
        for code, loc in sorted(LOCALES.items())
    ]
    return _json({
        'current': _current_locale(),
        'locales': items,
        'repo': os.environ.get(
            'SCIFIND_GITHUB_REPO', 'Creeperman3000/Scifind'
        ),
    })


@app.route('/api/create/build-sql', methods=['POST'])
def create_build_sql():
    body = _json_body() or {}
    equation = body.get('equation')
    if not isinstance(equation, str):
        return _json(
            {
                'error': 'equation must be a string',
                'code': 'invalid-equation',
            },
            400,
        )
    error = check_equation_length(
        equation, CREATE_EQUATION_MAX_LENGTH
    )[1]
    if error:
        return _json(
            {'error': error, 'code': 'equation-too-long'}, 400
        )
    translations = body.get('translations')
    if translations is not None and not isinstance(translations, dict):
        return _json(
            {
                'error': 'translations must be an object',
                'code': 'invalid-translations',
            },
            400,
        )
    for loc, tr in (translations or {}).items():
        if not isinstance(tr, dict):
            return _json(
                {
                    'error': f'translation for {loc} must be an object',
                    'code': 'invalid-translation',
                },
                400,
            )
        for field in ('name', 'description'):
            val = tr.get(field)
            if val is not None and not isinstance(val, str):
                return _json(
                    {
                        'error': (
                            f'translation {loc}.{field} must be a string'
                        ),
                        'code': 'invalid-translation',
                    },
                    400,
                )
        ov = tr.get('overrides')
        if ov is not None and not isinstance(ov, dict):
            return _json(
                {
                    'error': (
                        f'translation {loc}.overrides must be an object'
                    ),
                    'code': 'invalid-translation',
                },
                400,
            )

    def field_value(name):
        value = body.get(name)
        return value.strip() if isinstance(value, str) else ''

    overrides_raw = body.get('overrides')
    overrides = (
        overrides_raw if isinstance(overrides_raw, dict) else {}
    )
    overrides = {
        key: value for key, value in overrides.items()
        if isinstance(value, dict)
    }
    tr_top, tr_ov = {}, {}
    for loc, tr in (body.get('translations') or {}).items():
        if not isinstance(tr, dict):
            continue
        if tr.get('name') or tr.get('description'):
            tr_top[loc] = {
                key: tr[key]
                for key in ('name', 'description')
                if tr.get(key)
            }
        if isinstance(tr.get('overrides'), dict) and tr['overrides']:
            tr_ov[loc] = {
                key: value
                for key, value in tr['overrides'].items()
                if isinstance(value, dict)
            }
    translations = {}
    for loc in set(tr_top) | set(tr_ov):
        entry = {
            key: tr_top[loc][key]
            for key in ('name', 'description')
            if key in tr_top.get(loc, {})
        }
        if loc in tr_ov:
            entry['overrides'] = tr_ov[loc]
        if entry:
            translations[loc] = entry
    links_raw = body.get('links')
    links = (
        [
            link.strip() for link in links_raw
            if isinstance(link, str) and link.strip()
        ]
        if isinstance(links_raw, list) else []
    ) or None
    try:
        formula_sql, token_sql = build_create_sql(
            get_db(),
            name_en=field_value('name_en'),
            topic=field_value('topic'),
            difficulty=field_value('difficulty') or '2',
            equation=body.get('equation') or '',
            overrides=overrides,
            description=field_value('description') or None,
            links=links,
            translations=translations,
            formula_id=field_value('formula_id'),
        )
    except ValueError as exc:
        return _json({'error': str(exc)[:200], 'code': 'error'}, 400)
    return _json({
        'formula_sql': formula_sql,
        'token_sql': token_sql,
    })


_IMMUTABLE_RE = re.compile('_app/immutable/')


@app.route('/', defaults={'path': ''})
@app.route('/<path:path>')
def spa(path):
    if not path:
        return redirect('/formulas')
    if (
        path == 'api' or path.startswith('api/')
        or path == 'export' or path.startswith('export/')
    ):
        return _err_json('error.not_found', 404)
    target = (_BUILD_DIR / path).resolve()
    parent = _BUILD_DIR.resolve()
    try:
        target.relative_to(parent)
    except ValueError:
        return _err_json('error.not_found', 404)
    target = (
        target if target.is_file() else _BUILD_DIR / 'index.html'
    )
    if not target.is_file():
        return Response(
            '<h1>Scifind</h1><p>Frontend build not found. Run '
            '<code>cd web &amp;&amp; bun install &amp;&amp; bun run build'
            '</code> to create <code>web/build</code>.</p>'
            '<p>The JSON API is still live under <code>/api/</code>.</p>',
            status=503,
            mimetype='text/html',
        )
    resp = send_file(target, conditional=True)
    rel = target.relative_to(_BUILD_DIR).as_posix()
    resp.headers['Cache-Control'] = (
        'public, max-age=31536000, immutable'
        if _IMMUTABLE_RE.search(rel) or '.immutable.' in rel
        else 'no-cache'
    )
    return resp


if __name__ == '__main__':
    host = os.environ.get('SCIFIND_HOST', '127.0.0.1')
    port = parse_int_or(os.environ.get('SCIFIND_PORT', '5000'), 5000)
    app.run(host=host, port=port)


