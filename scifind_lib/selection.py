import base64
import binascii
import gzip
import json
import math
import re
import zlib

SEL_TOKEN_PREFIX = 's3.'
SEL_TOKEN_MAX_CHARS = 8000
SELECTION_VERSION = 3
SEL_ID_RE = re.compile(r'^[A-Za-z0-9_.\-]{1,80}$')

_LIST_KEYS = ('f', 'q', 'cf', 'cq')
_PAYLOAD_KEYS = ('f', 'q', 'fo', 'cf', 'qo', 'cq', 'off', 'qoff')
_FORMULA_SNAPSHOT_FIELDS = (('n', 200), ('t', 0), ('e', 2000))
_QUANTITY_SNAPSHOT_FIELDS = (('n', 200), ('s', 100), ('u', 200))
_SIMPLE_TOKEN_FIELDS = {
    'constant': ('c', 'constant_id'),
    'operator': ('o', 'operator_id'),
    'number': ('n', 'value'),
}
_QUANTITY_OVERRIDE_FIELDS = (
    (2, 'symbol_overwrite', 100),
    (3, 'name_overwrite', 200),
    (4, 'label', 200),
)


def _valid_id(value):
    return isinstance(value, str) and bool(SEL_ID_RE.match(value))


def _text(value, limit):
    return value.strip()[:limit] if isinstance(value, str) else ''


def _empty_payload():
    return {
        'v': SELECTION_VERSION,
        **{key: ([] if key in _LIST_KEYS else {}) for key in _PAYLOAD_KEYS},
    }


def _clean_ids(raw):
    if isinstance(raw, str):
        raw = raw.split(',')
    values = raw if isinstance(raw, (list, tuple)) else []
    ids = (
        sid
        for value in values
        if (sid := value.strip() if isinstance(value, str) else '') and SEL_ID_RE.match(sid)
    )
    return list(dict.fromkeys(ids))[:5000]


def _clean_token(tok):
    if not isinstance(tok, (list, tuple)) or not tok:
        return None
    kind = tok[0]
    count = len(tok)
    arg = tok[1] if count > 1 else None

    if kind == 'q':
        if not (2 <= count <= 5 and _valid_id(arg)):
            return None
        parts = [
            _text(tok[index], limit) if count > index else ''
            for index, _field, limit in _QUANTITY_OVERRIDE_FIELDS
        ]
        last = max((i for i, part in enumerate(parts, 1) if part), default=0)
        return ['q', arg, *parts[:last]]

    if kind in ('c', 'o'):
        return [kind, arg] if count == 2 and _valid_id(arg) else None

    if kind == 'n':
        valid_number = (
            count == 2
            and not isinstance(arg, bool)
            and isinstance(arg, (int, float))
            and math.isfinite(arg)
        )
        return ['n', arg] if valid_number else None

    return None


def _clean_tokens(raw):
    if not isinstance(raw, (list, tuple)) or not raw or len(raw) > 500:
        return None
    cleaned = [_clean_token(tok) for tok in raw]
    return None if any(tok is None for tok in cleaned) else cleaned


def _clean_snapshot(value, fields, need_tokens=False):
    if not isinstance(value, dict):
        return None
    snapshot = {}
    for key, limit in fields:
        if key == 't' and (raw_tokens := value.get('t')) is not None:
            tokens = _clean_tokens(raw_tokens)
            if tokens is None:
                return None
            snapshot['t'] = tokens
        elif key != 't' and (text := _text(value.get(key), limit)):
            snapshot[key] = text
    if not snapshot or (need_tokens and 't' not in snapshot):
        return None
    return snapshot


def _clean_map(raw, fields, need_tokens=False):
    if not isinstance(raw, dict):
        return {}
    cleaned = {}
    for key, value in list(raw.items())[:5000]:
        if not _valid_id(key):
            continue
        snapshot = _clean_snapshot(value, fields, need_tokens)
        if snapshot is not None:
            cleaned[key] = snapshot
    return cleaned


def _clean_flags(raw):
    if not isinstance(raw, dict):
        return {}
    return {
        item_id: 1
        for item_id, flag in list(raw.items())[:5000]
        if _valid_id(item_id) and flag
    }


def _clean_list(raw, fields, need_tokens=False):
    if not isinstance(raw, list):
        return []
    entries = []
    for item in raw[:500]:
        if not isinstance(item, dict):
            continue
        item_id = item.get('i')
        if not _valid_id(item_id):
            continue
        snapshot = _clean_snapshot(item, fields, need_tokens)
        if snapshot is not None:
            entries.append({'i': item_id, **snapshot})
    seen = set()
    unique = []
    for entry in entries:
        if entry['i'] not in seen:
            seen.add(entry['i'])
            unique.append(entry)
    return unique


def normalize_selection_payload(raw):
    try:
        if not isinstance(raw, dict):
            raw = {}
        return {
            'v': SELECTION_VERSION,
            'f': _clean_ids(raw.get('f')),
            'q': _clean_ids(raw.get('q')),
            'fo': _clean_map(raw.get('fo'), _FORMULA_SNAPSHOT_FIELDS),
            'cf': _clean_list(raw.get('cf'), _FORMULA_SNAPSHOT_FIELDS, need_tokens=True),
            'qo': _clean_map(raw.get('qo'), _QUANTITY_SNAPSHOT_FIELDS),
            'cq': _clean_list(raw.get('cq'), _QUANTITY_SNAPSHOT_FIELDS),
            'off': _clean_flags(raw.get('off')),
            'qoff': _clean_flags(raw.get('qoff')),
        }
    except (AttributeError, TypeError, ValueError, OverflowError):
        return _empty_payload()


def encode_selection(payload):
    encoded = json.dumps(
        normalize_selection_payload(payload),
        ensure_ascii=False,
        separators=(',', ':'),
        sort_keys=True,
        allow_nan=False,
    ).encode('utf-8')
    token = SEL_TOKEN_PREFIX + base64.urlsafe_b64encode(encoded).decode('ascii').rstrip('=')
    if len(token) > SEL_TOKEN_MAX_CHARS:
        raise ValueError(f'selection too large for a share link ({len(token)} chars)')
    return token


def _decode(token, prefix, legacy=False):
    if not isinstance(token, str) or not token.startswith(prefix):
        raise ValueError('not a selection share token')
    body = token[len(prefix):]
    if not body:
        raise ValueError('malformed selection token')
    if len(token) > len(prefix) + SEL_TOKEN_MAX_CHARS:
        raise ValueError('selection token too large')

    try:
        raw = base64.urlsafe_b64decode((body + '=' * (-len(body) % 4)).encode('ascii'))
        if legacy:
            raw = gzip.decompress(raw)
    except (binascii.Error, ValueError, OSError, EOFError, zlib.error) as exc:
        raise ValueError(f'malformed selection token: {exc}') from exc

    if len(raw) > 2 * 1024 * 1024:
        raise ValueError('selection payload too large')

    def reject_constant(value):
        raise ValueError(f'non-finite number: {value}')

    try:
        payload = json.loads(raw.decode('utf-8'), parse_constant=reject_constant)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError(f'malformed selection payload: {exc}') from exc
    if not isinstance(payload, dict):
        raise ValueError('malformed selection payload')
    return normalize_selection_payload(payload)


def decode_selection(token):
    if isinstance(token, str) and token.startswith(SEL_TOKEN_PREFIX):
        return _decode(token, SEL_TOKEN_PREFIX)
    return _decode(token, 's2.', legacy=True)


def compact_to_token_dicts(tokens):
    result = []
    for tok in tokens or []:
        kind = tok[0] if tok else None
        if kind == 'q':
            entry = {'token_kind': 'quantity', 'quantity_id': tok[1]}
            for index, key, _limit in _QUANTITY_OVERRIDE_FIELDS:
                if len(tok) > index and tok[index]:
                    entry[key] = tok[index]
            result.append(entry)
        elif kind in ('c', 'o'):
            token_kind = 'constant' if kind == 'c' else 'operator'
            result.append({'token_kind': token_kind, f'{token_kind}_id': tok[1]})
        elif kind == 'n':
            result.append({'token_kind': 'number', 'value': tok[1]})
    return result


def token_dicts_to_compact(tokens):
    def compact_row(tok):
        kind = tok.get('token_kind')
        if kind == 'quantity':
            parts = [
                _text(tok.get(field), limit)
                for _index, field, limit in _QUANTITY_OVERRIDE_FIELDS
            ]
            last = max((i for i, part in enumerate(parts, 1) if part), default=0)
            return ['q', tok['quantity_id'], *parts[:last]]
        if kind in _SIMPLE_TOKEN_FIELDS:
            short_kind, id_field = _SIMPLE_TOKEN_FIELDS[kind]
            return [short_kind, tok[id_field]]
        return None

    return [
        row
        for tok in tokens or []
        if (row := compact_row(tok)) is not None
    ]
