"""Reading FreeCAD material cards (`.FCMat` files).

v1 reads and parses `.FCMat` files directly as YAML rather than going
through the `Materials` module's manager API. Two separate, unrelated bugs
in that API forced this, both confirmed by direct testing rather than
assumed:

- `Materials.MaterialManager().getMaterialByPath()`/`importFCMat.read()`
  intermittently raised `LookupError('Material not found')` for a card's
  own absolute file path once other FreeCAD documents had been created in
  the same session.
- `materialtools.cardutils.import_materials()` (what FreeCAD's own stock
  `MaterialEditor` dialog uses to populate its material list) keys its
  result dict by `f'{mat.LibraryRoot}/{mat.Directory}'`, which collapses
  many materials that share a `Directory` grouping into one entry - out of
  200 real cards in this system's library, it returned only 17. Scanning
  `.FCMat` files directly (`list_material_cards()`) finds all 200.

Since `.FCMat` is just YAML, reading it directly sidesteps both of these
entirely. See docs/architecture.md design decision #5.
"""

from __future__ import annotations

import glob
import os

import FreeCAD as fc
import yaml

from .material_parsing import find_density_in_models


def _read_card(card_path: str) -> dict:
    with open(card_path, encoding='utf-8') as f:
        return yaml.safe_load(f) or {}


def list_material_cards() -> list[tuple[str, str]]:
    """Return `(display_name, card_path)` for every `.FCMat` card in FreeCAD's material libraries.

    Scans the library root directories FreeCAD itself is configured with
    (`Materials.MaterialManager().MaterialLibraries` - typically a "System"
    library bundled with FreeCAD and a "User" one) rather than asking the
    manager to enumerate materials itself - see module docstring for why.
    Sorted by name, case-insensitively. A card whose YAML fails to parse
    still appears, named after its filename.
    """
    import Materials
    manager = Materials.MaterialManager()

    cards: list[tuple[str, str]] = []
    for _library_name, library_root, _icon in manager.MaterialLibraries:
        pattern = os.path.join(library_root, '**', '*.FCMat')
        for path in glob.glob(pattern, recursive=True):
            try:
                name = _read_card(path).get('General', {}).get('Name')
            except Exception:
                name = None
            cards.append((name or os.path.splitext(os.path.basename(path))[0], path))

    cards.sort(key=lambda item: item[0].lower())
    return cards


def read_density_string(card_path: str) -> str:
    """Return the `Density` field (e.g. `'1060 kg/m^3'`) of the `.FCMat` card at `card_path`.

    Raises `ValueError` if the path is empty/missing, the card can't be
    parsed, has no `Density` field anywhere under `Models`, or the density
    isn't a positive quantity.
    """
    if not card_path or not os.path.isfile(card_path):
        raise ValueError(f'Material card not found: "{card_path}".')

    card = _read_card(card_path)

    density = find_density_in_models(card.get('Models', {}))
    if not density:
        name = card.get('General', {}).get('Name', card_path)
        raise ValueError(f'Material card "{name}" has no Density - choose a different material.')
    if fc.Units.Quantity(density).Value <= 0:
        raise ValueError(f'Material card has a non-positive Density: "{density}".')
    return density


def density_kg_per_m3(density_string: str) -> float:
    """Parse a density string (e.g. `'1060 kg/m^3'`) into a plain float in kg/m^3."""
    return float(fc.Units.Quantity(density_string).getValueAs('kg/m^3'))
