"""Resource file lookup (icons, .ui forms) for this workbench."""

from __future__ import annotations

import os

_RESOURCES_DIR = os.path.dirname(os.path.abspath(__file__))
ICONS_DIR = os.path.join(_RESOURCES_DIR, 'icons')
UI_DIR = os.path.join(_RESOURCES_DIR, 'ui')


def icon_path(filename: str) -> str:
    """Return the absolute path to an icon shipped under `resources/icons/`."""
    return os.path.join(ICONS_DIR, filename)


def ui_path(filename: str) -> str:
    """Return the absolute path to a Qt Designer form shipped under `resources/ui/`."""
    return os.path.join(UI_DIR, filename)
