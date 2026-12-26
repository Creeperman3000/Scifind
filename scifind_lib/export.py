import csv
import io
import json
import zipfile
from pathlib import Path

from scifind_lib.constants import PROJECT_DIR, is_slug
from scifind_lib.db import insert_statement, sql_literal
from scifind_lib.formula import dimension_columns
from scifind_lib.parser import parse_equation, quantity_token_key
from scifind_lib.util import safe_json_dict, slugify_text

QTY_OVERRIDE_FIELDS = ('symbol_overwrite', 'name_overwrite')
_QTY_OVERRIDE_ALIASES = {
    'symbol_overwrite': 'symbol',
    'name_overwrite': 'name',
}
FORMULA_COLUMNS = ['id', 'name', 'topic', 'difficulty', 'description', 'links']
TOKEN_COLUMNS = [
    'formula_id', 'position', 'token_kind', 'quantity_id', 'constant_id',
    'operator_id', 'value', 'symbol_overwrite', 'name_overwrite',
]


def resolve_formula_id(name_en, formula_id=''):
    """Validate an explicit id or slugify it from the English name."""
    formula_id = (formula_id or '').strip()
    if formula_id:
        if not is_slug(formula_id):
            raise ValueError(
                'formula id may only contain lowercase letters and digits '
                'separated by single underscores'
            )
        return formula_id
    slug = slugify_text(name_en)
    if not slug:
        raise ValueError(
            'name must contain at least one alphanumeric character'
        )
    return slug


def merge_locale_value(blob, value, locale):
    localized = safe_json_dict(blob)
    localized[locale] = value
    return json.dumps(localized, ensure_ascii=False)


def build_i18n_override_value(overrides, tr_overrides_by_loc, field, key):
    """None or JSON {locale: value} string for one quantity token override."""
    override = overrides.get(key) or {}
    base = override.get(field)
    if base is None:
        base = override.get(_QTY_OVERRIDE_ALIASES[field])
    per_locale = {
        locale: (locale_overrides.get(key) or {}).get(field)
        for locale, locale_overrides in tr_overrides_by_loc.items()
        if (locale_overrides.get(key) or {}).get(field)
    }
    if not base and not per_locale:
        return None
    localized = {'en-us': base, **per_locale} if base else per_locale
    return json.dumps(localized, ensure_ascii=False)


def token_row_values(
    formula_id,
    position,
    token,
    overrides,
    tr_overrides_by_loc,
):
    """Value list (parallel to TOKEN_COLUMNS) for one parsed token."""
    kind = token['token_kind']
    if kind == 'paren':
        raise ValueError('unbalanced parentheses')
    if kind == 'number':
        return [
            formula_id, position, 'number', None, None, None,
            token['value'], None, None,
        ]
    if kind == 'quantity':
        key = quantity_token_key(
            token['quantity_id'], token.get('label'), position
        )
        override_values = [
            build_i18n_override_value(
                overrides, tr_overrides_by_loc, field, key
            )
            for field in QTY_OVERRIDE_FIELDS
        ]
        return [
            formula_id, position, 'quantity', token['quantity_id'],
            None, None, None, *override_values,
        ]
    if kind == 'constant':
        return [
            formula_id, position, 'constant', None, token['constant_id'],
            None, None, None, None,
        ]
    return [
        formula_id, position, 'operator', None, None,
        token['operator_id'], None, None, None,
    ]


def _format_token_sql(rows):
    if not rows:
        return ''
    values = ',\n'.join(
        f"({', '.join(sql_literal(value) for value in row)})"
        for row in rows
    )
    return (
        'INSERT OR IGNORE INTO formula_token\n'
        f"  ({', '.join(TOKEN_COLUMNS)})\nVALUES\n{values};"
    )


def build_create_sql(
    conn,
    name_en,
    topic,
    difficulty,
    equation,
    overrides=None,
    description=None,
    links=None,
    translations=None,
    formula_id=None,
):
    if not name_en or not name_en.strip():
        raise ValueError('name is required')
    if not topic or not topic.strip():
        raise ValueError('topic is required')
    if not equation or not equation.strip():
        raise ValueError('equation is required')
    try:
        difficulty = (
            int(difficulty) if difficulty not in (None, '') else 2
        )
    except (TypeError, ValueError):
        raise ValueError('difficulty must be 1..10') from None
    if difficulty < 1 or difficulty > 10:
        raise ValueError('difficulty must be 1..10')

    formula_id = resolve_formula_id(name_en, formula_id)
    tokens = parse_equation(conn, equation)
    overrides = overrides or {}
    name_json = json.dumps({'en-us': name_en.strip()}, ensure_ascii=False)
    description_json = (
        json.dumps({'en-us': description}, ensure_ascii=False)
        if description else None
    )
    if links is not None and not isinstance(links, list):
        raise ValueError('links must be a list')
    links_json = json.dumps(links, ensure_ascii=False) if links else None

    tr_overrides_by_loc = {}
    for locale, translation in (translations or {}).items():
        if not isinstance(translation, dict) or locale == 'en-us':
            continue
        name = translation.get('name')
        if isinstance(name, str) and name:
            name_json = merge_locale_value(name_json, name.strip(), locale)
        description_value = translation.get('description')
        if isinstance(description_value, str) and description_value.strip():
            description_json = merge_locale_value(
                description_json, description_value.strip(), locale
            )
        translation_overrides = translation.get('overrides') or {}
        if translation_overrides:
            tr_overrides_by_loc[locale] = translation_overrides

    formula_sql = insert_statement(
        'formula',
        FORMULA_COLUMNS,
        [
            formula_id, name_json, topic, difficulty,
            description_json, links_json,
        ],
    )
    rows = [
        token_row_values(
            formula_id, position, token, overrides, tr_overrides_by_loc
        )
        for position, token in enumerate(tokens, start=1)
    ]
    return formula_sql, _format_token_sql(rows)


EXPORT_TABLE_ORDER = [
    'topic', 'formula', 'formula_token', 'formula_relation', 'operator',
    'constant', 'compound_unit', 'quantity', 'unit', 'si_prefix',
]
EXPORT_TABLE_COLUMNS = {
    'topic': ['id', 'parent_id', 'name', 'name_genative', 'position'],
    'formula': FORMULA_COLUMNS,
    'formula_token': TOKEN_COLUMNS,
    'formula_relation': ['formula_id', 'related_id', 'relation_type', 'description'],
    'operator': [
        'id', 'symbol', 'aliases', 'arity', 'precedence', 'associativity',
        'type', 'latex_template', 'dim_spec',
    ],
    'constant': [
        'id', 'name', 'symbol', 'difficulty', 'description', 'links',
        'value', 'quantity_id', 'unit',
    ],
    'compound_unit': [
        'quantity_id', 'name_overwrite', 'symbol_overwrite', 'unit',
        'system', 'is_base',
    ],
    'quantity': [
        'id', 'name', 'symbol', 'symbol_overwrite', 'topic', 'difficulty',
        'description', 'links', 'per_overwrite', 'hidden', 'dim_symbol',
        'dim_position',
    ],
    'si_prefix': ['id', 'name', 'symbol'],
    'unit': [
        'id', 'name', 'name_accusative', 'symbol', 'quantity_id', 'system',
        'is_base', 'reference_unit_id', 'factor_numerator',
        'factor_denominator', 'constant_id', 'constant_power',
        'constant_shift', 'offset',
    ],
}


def _iter_export_tables(conn):
    for table in EXPORT_TABLE_ORDER:
        columns = list(EXPORT_TABLE_COLUMNS[table])
        if table == 'quantity':
            insert_at = columns.index('hidden') + 1
            columns[insert_at:insert_at] = dimension_columns(conn)
        rows = conn.execute(
            f"SELECT {','.join(columns)} FROM {table} ORDER BY rowid"
        ).fetchall()
        yield table, columns, [
            [row[column] for column in columns]
            for row in rows
        ]


def _rows_insert_sql(table, columns, rows):
    return ''.join(
        insert_statement(table, columns, row) + '\n'
        for row in rows
    )


def _csv_text(columns, rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(columns)
    writer.writerows(rows)
    return buffer.getvalue()


def export_to_csv(conn):
    buffer = io.StringIO()
    for table, columns, rows in _iter_export_tables(conn):
        buffer.write(f'=== {table} ===\n')
        buffer.write(_csv_text(columns, rows))
        buffer.write('\n')
    return buffer.getvalue()


def export_to_csv_directory(conn, directory):
    out_dir = Path(directory)
    out_dir.mkdir(parents=True, exist_ok=True)
    for table, columns, rows in _iter_export_tables(conn):
        (out_dir / f'{table}.csv').write_text(
            _csv_text(columns, rows), encoding='utf-8'
        )


def export_to_csv_zip(conn):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for table, columns, rows in _iter_export_tables(conn):
            archive.writestr(f'{table}.csv', _csv_text(columns, rows))
    return buffer.getvalue()


def export_to_xlsx(conn, output):
    from openpyxl import Workbook

    workbook = Workbook()
    for index, (table, columns, rows) in enumerate(_iter_export_tables(conn)):
        sheet = (
            workbook.active if index == 0 else workbook.create_sheet()
        )
        sheet.title = table[:31]
        sheet.append(columns)
        for row in rows:
            sheet.append(row)
    workbook.save(output)


def export_to_ods(conn, output):
    from odf.opendocument import OpenDocumentSpreadsheet
    from odf.table import Table, TableCell, TableRow
    from odf.text import P

    document = OpenDocumentSpreadsheet()
    for table, columns, rows in _iter_export_tables(conn):
        sheet = Table(name=table[:31])
        document.spreadsheet.addElement(sheet)
        for row_data in [columns] + rows:
            row = TableRow()
            for value in row_data:
                cell = TableCell()
                cell.addElement(
                    P(text=str(value) if value is not None else '')
                )
                row.addElement(cell)
            sheet.addElement(row)
    document.save(output)


def build_formula_insert_sql(conn, formula_id):
    columns = list(EXPORT_TABLE_COLUMNS['formula'])
    formula_sql = _rows_insert_sql(
        'formula',
        columns,
        [
            [row[column] for column in columns]
            for row in conn.execute(
                f"SELECT {','.join(columns)} FROM formula WHERE id = ?",
                (formula_id,),
            )
        ],
    )
    token_sql = _format_token_sql([
        [row[column] for column in TOKEN_COLUMNS]
        for row in conn.execute(
            f"SELECT {','.join(TOKEN_COLUMNS)} FROM formula_token "
            'WHERE formula_id = ? ORDER BY position',
            (formula_id,),
        )
    ])
    return formula_sql, token_sql


def export_to_sql(conn):
    schema = (PROJECT_DIR / 'schema.sql').read_text(encoding='utf-8')
    parts = [
        '-- Scifind SQL export\n'
        '-- Restore with: sqlite3 scifind.db < this_file.sql\n\n',
        schema.rstrip('\n'),
        '\nPRAGMA foreign_keys = OFF;\n',
        'BEGIN TRANSACTION;\n',
    ]
    for table, columns, rows in _iter_export_tables(conn):
        parts.append(f'\n-- table: {table}\n')
        parts.append(_rows_insert_sql(table, columns, rows))
    parts.append('\nCOMMIT;\n')
    return ''.join(parts)


EXPORT_META = {
    'sql': ('application/sql', 'scifind.sql'),
    'xlsx': (
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'scifind.xlsx',
    ),
    'ods': ('application/vnd.oasis.opendocument.spreadsheet', 'scifind.ods'),
    'zip': ('application/zip', 'scifind_csv.zip'),
    'csv': ('text/csv', 'scifind.csv'),
}


def export_payload(conn, fmt):
    fmt = (fmt or 'csv').lower()
    if fmt == 'sql':
        payload = export_to_sql(conn).encode('utf-8')
    elif fmt in ('xlsx', 'ods'):
        buffer = io.BytesIO()
        (export_to_xlsx if fmt == 'xlsx' else export_to_ods)(conn, buffer)
        payload = buffer.getvalue()
    elif fmt == 'zip':
        payload = export_to_csv_zip(conn)
    else:
        fmt = 'csv'
        payload = export_to_csv(conn).encode('utf-8')
    mimetype, filename = EXPORT_META[fmt]
    return payload, mimetype, filename
