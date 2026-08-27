"""Parsing FreeCAD `.FCMat` material card YAML content.

No `FreeCAD` import - unit-testable with plain `pytest`, unlike
`material_utils.py`, which reads the file and validates the density with
FreeCAD's own unit system.
"""

from __future__ import annotations


def find_density_in_models(models: dict) -> str | None:
    """Search a card's `Models` dict tree for a `Density` field, at any depth.

    `.FCMat` cards nest physical properties under a model name (e.g.
    `Models.Fluid.Density`, `Models.LinearElastic.Density`) that varies by
    material category, so this doesn't assume which one. Returns the first
    `Density` found, or None.
    """
    if not isinstance(models, dict):
        return None
    if 'Density' in models:
        return models['Density']
    for value in models.values():
        found = find_density_in_models(value)
        if found is not None:
            return found
    return None
