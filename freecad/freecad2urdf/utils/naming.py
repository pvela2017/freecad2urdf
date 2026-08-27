"""URDF name sanitization.

Deliberately has no `FreeCAD` import (unlike `fc_utils.py`) so it can be
unit-tested with plain `pytest`, without a FreeCAD installation — the same
testability principle the `urdf/` package (Phase 6) is built around.
"""

from __future__ import annotations

import re

_INVALID_URDF_NAME_CHARS = re.compile(r'[^A-Za-z0-9_]')


def urdf_safe_name(name: str) -> str:
    """Sanitize `name` into a valid URDF/XML `name` attribute value.

    URDF link/joint names must not contain whitespace or characters outside
    `[A-Za-z0-9_]`, and should not start with a digit. Non-conforming
    characters are replaced with `_`; an empty or all-invalid result falls
    back to `'unnamed'`.
    """
    safe = _INVALID_URDF_NAME_CHARS.sub('_', name.strip())
    if not safe:
        return 'unnamed'
    if safe[0].isdigit():
        safe = f'_{safe}'
    return safe
