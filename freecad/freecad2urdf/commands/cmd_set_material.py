"""Command: assign a material to a Link (or the Robot's default).

Opens FreeCAD's own stock `MaterialEditor` dialog (`Mod/Material/MaterialEditor.py`,
importable as the top-level `MaterialEditor` module) — the same dialog
RobotCAD's `command_set_material.py` uses — instead of driving a plain
`QInputDialog` off our own `list_material_cards()` scan.

That stock dialog populates its combo box via
`materialtools.cardutils.import_materials()`, which has two confirmed bugs
(both reproduced by direct testing, not assumed):

- It keys its result dict by the synthetic `f'{mat.LibraryRoot}/{mat.Directory}'`
  (no filename, no `.FCMat` extension) rather than each card's actual file
  path. Cards that share a `Directory` grouping collapse onto the same key —
  out of 200 real cards in one system's library, only 17 distinct entries
  made it into the dialog's combo box.
- Because that key is never a real file (confirmed: e.g.
  `.../Standard/Thermoplast` for the "PET-Generic" card), selecting *any*
  stock/library entry sets `editor.card_path` to a path `os.path.isfile()`
  always rejects — so the editor's own live property preview silently keeps
  showing stale data, and code that reads `card_path` as a file (this
  command included) always fails with "Material card not found", even
  though the dialog looks like it worked.

RobotCAD works around this the same way we do here: on FreeCAD >= 1.1 it
switches to a vendored, patched copy of this same dialog
(`vendor/fc_material_editor/MaterialEditor.py`) whose `updateCardsInCombo()`
throws away `import_materials()`'s result and rebuilds the combo by walking
the materials directory for real `.FCMat` files instead. Vendoring a whole
forked copy of a stock FreeCAD module wasn't judged worth it here just to
patch one method, so `_rebuild_material_combo()` below does the equivalent
in-place: after constructing the stock editor, it overrides its
`updateCardsInCombo` (both the one call already made by `__init__`, and any
later one, e.g. from the dialog's own "Save" button) to repopulate the combo
from our own already-tested `list_material_cards()` scan — which finds all
200 real cards, each keyed by its actual file path. Every path the dialog
can subsequently produce is then a genuine file, so `read_density_string()`
works exactly as it does for any file picked via "Import Material".
"""

from __future__ import annotations

import FreeCAD as fc
import FreeCADGui as fcgui

from ..resources import icon_path
from ..utils.fc_utils import is_link, is_robot, recompute_robot_objects
from ..utils.material_utils import list_material_cards, read_density_string
from ._selection import report_error, selected_objects


def _card_path_property(obj) -> str:
    """Return the property name that stores obj's material card path."""
    return 'MaterialCardPath' if is_link(obj) else 'DefaultMaterialCardPath'


def _rebuild_material_combo(editor) -> None:
    """Repopulate `editor`'s material combo box from every real `.FCMat` file on disk.

    Replaces `editor.cards`/`editor.materials`/`editor.icons` and the combo
    box contents built by the buggy `materialtools.cardutils.import_materials()`
    (see module docstring) with `list_material_cards()`'s filesystem scan, so
    every combo entry's `itemData` — and therefore `editor.card_path` once
    selected — is a real, existing file path.
    """
    combo = editor.widget.ComboMaterial
    combo.blockSignals(True)
    try:
        combo.clear()
        editor.cards = {}
        editor.materials = {}
        editor.icons = {}
        combo.addItem('', '')
        for name, card_path in list_material_cards():
            editor.cards[card_path] = name
            editor.icons[card_path] = ''
            combo.addItem(name, card_path)
    finally:
        combo.blockSignals(False)


class SetMaterialCommand:
    """Assign a material (via FreeCAD's stock MaterialEditor) to the selected Link or Robot."""

    def GetResources(self) -> dict:
        return {
            'Pixmap': icon_path('material.svg'),
            'MenuText': 'Set Material',
            'ToolTip': 'Assign a material to the selected Link (or the Robot\'s default material).',
        }

    def IsActive(self) -> bool:
        selection = selected_objects()
        return fc.ActiveDocument is not None and len(selection) == 1 and (
            is_link(selection[0]) or is_robot(selection[0])
        )

    def Activated(self) -> None:
        selection = selected_objects()
        if len(selection) != 1 or not (is_link(selection[0]) or is_robot(selection[0])):
            report_error('Set Material: select exactly one Link or Robot.')
            return
        obj = selection[0]
        prop = _card_path_property(obj)
        previous_card_path = getattr(obj, prop, '')

        import MaterialEditor
        editor = MaterialEditor.MaterialEditor(card_path=previous_card_path)
        editor.updateCardsInCombo = lambda: _rebuild_material_combo(editor)
        editor.updateCardsInCombo()
        # Re-select the previously assigned card now that the combo has been
        # rebuilt (the construction-time selection above ran against the
        # original, since-replaced combo contents). Guard on a non-empty
        # previous_card_path: `_rebuild_material_combo()` adds a blank
        # placeholder item whose data is also '', so when nothing was
        # assigned yet `findData('')` matches *that* placeholder (index 0)
        # rather than "not found" - calling `chooseMaterial(0)` on it makes
        # the stock editor treat '' as a card path and print a spurious
        # "Material card not found" to the Report View before the user has
        # done anything.
        if previous_card_path:
            index = editor.widget.ComboMaterial.findData(previous_card_path)
            if index >= 0:
                editor.chooseMaterial(index)

        if not editor.exec_():
            return  # user cancelled

        card_path = editor.card_path
        try:
            density = read_density_string(card_path)
        except ValueError as exc:
            report_error(f'Set Material: {exc}')
            return

        doc = fc.ActiveDocument
        doc.openTransaction('Set Material')
        setattr(obj, prop, card_path)
        if is_link(obj):
            obj.MaterialDensity = density
        doc.commitTransaction()
        recompute_robot_objects(doc, obj)


fcgui.addCommand('Freecad2Urdf_SetMaterial', SetMaterialCommand())
