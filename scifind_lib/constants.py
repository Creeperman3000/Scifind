import re
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
LOCALE_DIR = PROJECT_DIR / 'locales'
SUPERSCRIPT_DIGITS = str.maketrans('0123456789-', '⁰¹²³⁴⁵⁶⁷⁸⁹⁻')
FILTER_OPS = ('eq', 'geq', 'leq')
DEFAULT_VISIBLE_EXPONENTS = frozenset({0, 3, -3})


def is_slug(value):
    return isinstance(value, str) and re.fullmatch(
        '[a-z0-9]+(?:_[a-z0-9]+)*', value
    ) is not None
