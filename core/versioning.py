"""Version parsing and comparison for release tags such as ``v1.2.0``, ``1.0.18`` or ``2.0.0-beta.1``."""
from __future__ import annotations

import re

from packaging.version import InvalidVersion, Version

_TAG_PREFIX = re.compile(r"^(?:release[-_ ]?|version[-_ ]?|v)", re.IGNORECASE)
_NUMERIC = re.compile(r"\d+(?:\.\d+)*(?:[-._]?(?:a|alpha|b|beta|rc|pre|preview|dev)[-._]?\d*)?", re.IGNORECASE)


def clean(tag: str | None) -> str:
    """'v1.2.0' -> '1.2.0'; 'Flow Presenter 1.2.1' -> '1.2.1'."""
    if not tag:
        return ""
    t = _TAG_PREFIX.sub("", tag.strip())
    m = _NUMERIC.search(t)
    return m.group(0) if m else t


def parse(tag: str | None) -> Version | None:
    c = clean(tag)
    if not c:
        return None
    try:
        return Version(c)
    except InvalidVersion:
        return None


def compare(a: str | None, b: str | None) -> int:
    """-1 if a < b, 0 if equal/unknown, 1 if a > b."""
    va, vb = parse(a), parse(b)
    if va is None or vb is None:
        return 0
    return (va > vb) - (va < vb)


def is_newer(candidate: str | None, installed: str | None) -> bool:
    if not installed:
        return False
    return compare(candidate, installed) > 0


def is_prerelease(tag: str | None) -> bool:
    v = parse(tag)
    return bool(v and v.is_prerelease)
