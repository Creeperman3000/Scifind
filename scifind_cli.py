#!/usr/bin/env python3
import argparse
import json
import os
import sqlite3
import sys
import textwrap
import traceback
from pathlib import Path

_PROJECT_DIR = Path(__file__).resolve().parent
if str(_PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(_PROJECT_DIR))

from scifind_lib import (
    database_connection,
    database_has_formula_table,
    database_path,
    difficulty_to_stars,
    dimension_symbols,
    dimensions_from_row,
    export_to_csv_directory,
    export_to_ods,
    export_to_xlsx,
    fetch_all_quantities,
    fetch_formula,
    fetch_formula_quantities,
    fetch_formula_relations,
    fetch_formulas_filtered,
    fetch_quantity,
    fetch_quantity_formulas,
    fetch_quantity_units,
    fetch_si_prefix_map,
    fetch_units_with_quantity,
    format_dimensions_plain,
    format_unit_symbol_plain,
    group_by_topic,
    initialize_database,
    load_tree,
    localise,
    render_formula_latex,
    search_entities,
    select_base_unit_with_fallback,
    topic_name,
)
from scifind_lib.export import export_payload

_USE_COLOUR = sys.stdout.isatty()
_CODES = {'bold': 1, 'dim': 2, 'yellow': 33, 'cyan': 36}


def _err(message, code=1):
    print(f'error: {message}', file=sys.stderr)
    sys.exit(code)


def _st(style, text):
    return f'\x1b[{_CODES[style]}m{text}\x1b[0m' if _USE_COLOUR else text


def _wrap(text):
    return textwrap.fill(
        text, width=72, initial_indent='  ', subsequent_indent='  '
    )


def _header(title, qualifier=None):
    heading = f"\n  {_st('bold', title)}"
    if qualifier:
        heading += f" for {_st('yellow', qualifier)}"
    print(heading + '\n')


def _unit_row(unit):
    mark = '✓' if unit['is_base'] else ' '
    print(
        f"  [{mark}] ${unit['symbol']}$  {_st('bold', unit['id'])}  "
        f"[{unit['system'] or 'any'}]"
    )


def _base_unit_str(conn, qid, system='SI'):
    base = select_base_unit_with_fallback(conn, qid, system)
    if base is None:
        return ''
    unit_json = (
        base['unit'] if base['kind'] == 'compound_unit'
        else json.dumps([{'unit': base['id'], 'exponent': 1}])
    )
    try:
        prefixes = {
            exp: str(name).lower()
            for exp, name in fetch_si_prefix_map(conn, 'name').items()
        }
    except Exception:
        prefixes = None
    return format_unit_symbol_plain(unit_json, prefixes)


def _dims(conn, qty, system='SI'):
    return (
        format_dimensions_plain(
            *dimensions_from_row(qty, conn), symbols=dimension_symbols(conn)
        ),
        _base_unit_str(conn, qty['id'], system),
    )


def command_init(args):
    if not args.force:
        with database_connection() as existing:
            if database_has_formula_table(existing):
                _err(
                    'database already initialised. Pass --force to '
                    're-initialise (this will wipe existing data).',
                    code=2,
                )
    try:
        if args.force:
            os.environ['SCIFIND_ALLOW_FORCE_INIT'] = '1'
        count = initialize_database(force=args.force)
    except (sqlite3.Error, OSError) as exc:
        _err(f'initialisation failed: {exc}')
    print(f'Database initialised at {database_path()}')
    print(f'  {count} SQL statements executed.')


def _diff_range(raw):
    try:
        lo, *hi = (int(part) for part in raw.split('-'))
        return (lo, hi[0]) if hi else (lo, lo)
    except ValueError:
        _err(f'invalid difficulty range {raw!r} (expected N or N-M)')


def _list_formulas(
    topic=None, difficulty=None, id_width=40, row_indent='    ', topic_suffix=':'
):
    lo = hi = None
    if difficulty:
        lo, hi = _diff_range(difficulty)
    with database_connection() as conn:
        rows = fetch_formulas_filtered(
            conn, topic=topic, diff_min=lo, diff_max=hi
        )
        tree = load_tree(conn)
    if not rows:
        print('No formulas found.')
        return
    for topic_label, formulas in group_by_topic(rows, tree).items():
        print(f"\n  {_st('yellow', topic_label)}{topic_suffix}")
        for formula in formulas:
            print(
                f"{row_indent}{formula['id']:{id_width}s} "
                f"{difficulty_to_stars(formula['difficulty'])}  "
                f"{formula['name_en']}"
            )
    print()


def command_list(args):
    _list_formulas(topic=args.topic, difficulty=args.difficulty)


def command_browse(args):
    _list_formulas(id_width=38, row_indent='      ', topic_suffix='')


def command_show(args):
    with database_connection() as conn:
        row = fetch_formula(conn, args.id)
        if not row:
            _err(f"Formula '{args.id}' not found.")
        related = fetch_formula_relations(conn, args.id)
        quantities = fetch_formula_quantities(conn, args.id)
        latex = render_formula_latex(conn, args.id, locale='en-us')
        tree = load_tree(conn)
    print(
        f"\n  {_st('bold', localise(row['name'], 'en-us'))}  "
        f"{difficulty_to_stars(row['difficulty'])}"
    )
    if (topic := topic_name(row['topic'], tree)):
        print(f"  {_st('cyan', topic)}  (difficulty {row['difficulty']}/10)")
    if latex:
        print(f'\n  $$\n  {latex}\n  $$')
    if (desc := localise(row['description'], 'en-us')):
        print(f"\n  {_st('dim', _wrap(desc))}")
    if quantities:
        print(f"\n  {_st('bold', 'Quantities:')}")
        for qty in quantities:
            print(
                f"    ${qty['symbol']}$  {qty['name_en']}  "
                f"({_st('dim', qty['id'])})"
            )
    if related:
        print(f"\n  {_st('bold', 'Related:')}")
        for rel in related:
            print(
                f"    {_st('dim', rel['relation_type'])} → "
                f"{rel['related_id']}  ({rel['related_name']})"
            )
    print()


def command_search(args):
    with database_connection() as conn:
        rows = search_entities(conn, args.query, args.limit)
    if not rows:
        print('No results.')
        return
    print(
        f"\n  {_st('bold', f'{len(rows)} result(s)')} "
        f"for {_st('yellow', repr(args.query))}\n"
    )
    for kind, id_, name_en in rows:
        print(f'  [{kind}] {name_en}  ({id_})')
    print()


def command_quantities(args):
    system = getattr(args, 'system', None) or 'SI'
    with database_connection() as conn:
        rows = (
            fetch_formula_quantities(conn, args.formula)
            if args.formula else fetch_all_quantities(conn)
        )
        if not rows:
            print('No quantities found.')
            return
        _header('Quantities', args.formula)
        for qty in rows:
            dims, unit = _dims(conn, qty, system)
            print(
                f"  ${qty['symbol']}$  {_st('bold', qty['name_en'])}  "
                f"({_st('dim', qty['id'])})"
            )
            print(
                f"      Dimensions: {_st('dim', dims)}"
                + (f'  default unit: {unit}' if unit else '')
            )
    print()


def command_quantity(args):
    system = getattr(args, 'system', None) or 'SI'
    with database_connection() as conn:
        qty = fetch_quantity(conn, args.id)
        if not qty:
            _err(f"Quantity '{args.id}' not found.")
        units = fetch_quantity_units(conn, args.id)
        formulas = fetch_quantity_formulas(conn, args.id)
        dims, unit = _dims(conn, qty, system)
        name = localise(qty['name'], 'en-us')
        desc = localise(qty['description'], 'en-us')
    label = f"${qty['symbol']}$ — {name}"
    print(f"\n  {_st('bold', label)}  ({_st('dim', qty['id'])})")
    if dims:
        print(f"  Dimensions: {_st('dim', dims)}")
    if unit:
        print(f'  Default unit: {unit}')
    if desc:
        print(f"\n  {_st('dim', _wrap(desc))}")
    if units:
        print(f"\n  {_st('bold', 'Units:')}")
        for unit_row in units:
            _unit_row(unit_row)
    if formulas:
        print(f"\n  {_st('bold', 'Appears in formulas:')}")
        for formula in formulas:
            print(
                f"    {formula['id']:40s} "
                f"{difficulty_to_stars(formula['difficulty'])}  "
                f"{formula['name_en']}"
            )
    print()


def command_units(args):
    with database_connection() as conn:
        rows = fetch_units_with_quantity(conn, args.quantity)
    if not rows:
        print('No units found.')
        return
    _header('Units', args.quantity)
    last_qid = None
    for unit_row in rows:
        if not args.quantity and unit_row['quantity_id'] != last_qid:
            last_qid = unit_row['quantity_id']
            print(
                f"  {_st('yellow', unit_row['quantity_id'])} — "
                f"{unit_row['quantity_name']}"
            )
        _unit_row(unit_row)
    print()


def command_export(args):
    fmt = (args.format or 'csv').lower()
    with database_connection() as conn:
        if fmt == 'csvdir':
            target = args.output or '.'
            export_to_csv_directory(conn, target)
            print(f'Exported per-table CSV files to {target}/')
            return
        if fmt in ('xlsx', 'ods'):
            output = args.output or f'scifind.{fmt}'
            (export_to_xlsx if fmt == 'xlsx' else export_to_ods)(conn, output)
            print(f'Exported to {output}')
            return
        payload, _, _ = export_payload(conn, fmt)
        output = args.output or (None if fmt != 'sql' else 'scifind.sql')
        if output:
            Path(output).write_bytes(payload)
            print(f'Exported to {output}')
        else:
            sys.stdout.write(payload.decode('utf-8'))


def arg_spec(*flags, **kwargs):
    return (flags, kwargs)


_SYSTEM_ARG = arg_spec(
    '--system', '-s',
    choices=['SI', 'CGS', 'Imperial'],
    default='SI',
    help='Unit system for default unit (default: SI)',
)

_SUBCOMMANDS = [
    (
        'init',
        'Create and seed the database',
        [
            arg_spec(
                '--force', action='store_true',
                help='Re-initialise even if database already exists '
                     '(wipes existing data).',
            ),
        ],
    ),
    (
        'list',
        'List formulas',
        [
            arg_spec('--topic', '-t', help='Filter by topic'),
            arg_spec(
                '--difficulty', '-d',
                help='Difficulty range: N or N-M',
            ),
        ],
    ),
    (
        'show',
        'Show formula',
        [arg_spec('id', help='Formula ID')],
    ),
    (
        'search',
        'Full-text search',
        [
            arg_spec('query', help='Search terms'),
            arg_spec(
                '--limit', '-l', type=int, default=20,
                help='Max results',
            ),
        ],
    ),
    (
        'quantities',
        'List quantities',
        [
            arg_spec('--formula', help='Filter by formula ID'),
            _SYSTEM_ARG,
        ],
    ),
    (
        'quantity',
        'Show quantity details',
        [
            arg_spec('id', help='Quantity ID'),
            _SYSTEM_ARG,
        ],
    ),
    (
        'units',
        'List units',
        [arg_spec('--quantity', '-q', help='Filter by quantity ID')],
    ),
    ('browse', 'Browse by branch/topic', []),
    (
        'export',
        'Export all tables',
        [
            arg_spec(
                '--format', '-f',
                choices=['csv', 'csvdir', 'xlsx', 'ods', 'sql'],
                default='csv',
                help='Output format (default: csv)',
            ),
            arg_spec('--output', '-o', help='Output file or directory'),
        ],
    ),
]


def main():
    parser = argparse.ArgumentParser(
        description='Scifind — structured physics formula database',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent('''
            Examples:
              scifind_cli init
              scifind_cli list --difficulty 1-3
              scifind_cli show newtons_second_law
              scifind_cli search "heat work"
              scifind_cli quantity length
              scifind_cli export --format sql -o scifind.sql
        '''),
    )
    parser.add_argument(
        '--db', help=f'Database path (default: {database_path()})'
    )
    subs = parser.add_subparsers(dest='command', required=True)
    for name, help_text, arguments in _SUBCOMMANDS:
        sub = subs.add_parser(name, help=help_text)
        for flags, kwargs in arguments:
            sub.add_argument(*flags, **kwargs)
    args = parser.parse_args()
    if args.db:
        os.environ['SCIFIND_DB'] = args.db
    try:
        globals()[f'command_{args.command}'](args)
    except (sqlite3.Error, OSError) as exc:
        kind = 'database' if isinstance(exc, sqlite3.Error) else 'file'
        _err(f'{kind} error: {exc}')
    except Exception:
        traceback.print_exc()
        sys.exit(1)


if __name__ == '__main__':
    main()
