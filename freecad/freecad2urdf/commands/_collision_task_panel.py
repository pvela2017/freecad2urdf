"""Shared FreeCADGui.Control Task Panel base for the point-anchored
collision primitive commands: a live-styled preview object plus a docked
panel whose OK/Cancel commit/abort the transaction opened by the invoking
command's Activated() (see _collision.py).
"""

from __future__ import annotations

from typing import Any

import FreeCAD as fc
import FreeCADGui as fcgui
from PySide import QtGui  # FreeCAD's shim re-exports QtWidgets under QtGui

DocumentObject = Any

PREVIEW_COLOR = (0xF7 / 255, 0x86 / 255, 0x16 / 255)
PREVIEW_TRANSPARENCY = 60


class CollisionTaskPanelBase:
    """Task Panel that creates one preview primitive at construction time and
    keeps it live-updated as the user edits dimension fields (and, if
    `has_axis_choice`, an axis combo box), until OK/Cancel is pressed.

    Subclasses set `primitive_type` (the FreeCAD type to `doc.addObject`,
    e.g. `'Part::Box'`), `object_name` (its default object name/window
    title), `field_specs` (an ordered list of `(dict key, form label,
    default value in mm)` tuples - one spin box each), and optionally
    `has_axis_choice = True` to add an X/Y/Z axis combo (default Z).
    Subclasses must implement `apply_dimensions(obj, anchor, values, axis)`
    to size and place `obj` from the current field values (`values` is a
    `{key: float}` dict keyed by `field_specs`' first element; `axis` is
    `None` unless `has_axis_choice` is set).

    The primitive object is created via `doc.addObject(...)` *after* the
    invoking command already called `doc.openTransaction(...)`, so
    `reject()`'s `doc.abortTransaction()` reverts that creation along with
    every other change made since - no separate `doc.removeObject(...)` is
    needed (or safe: it would double-delete an already-undone object).
    """

    primitive_type: str = ''       # e.g. 'Part::Box' - set by subclasses
    object_name: str = 'CollisionPrimitive'
    field_specs: list[tuple[str, str, float]] = []  # (dict key, form label, default mm)
    has_axis_choice: bool = False

    def apply_dimensions(
            self,
            obj: DocumentObject,
            anchor: fc.Vector,
            values: dict[str, float],
            axis: str | None,
    ) -> None:
        """Size and place `obj` from the current field values. Overridden by subclasses."""
        raise NotImplementedError

    def __init__(self, doc: DocumentObject, anchor: fc.Vector) -> None:
        self.doc = doc
        self.anchor = anchor
        self.obj = doc.addObject(self.primitive_type, self.object_name)
        self.obj.ViewObject.ShapeColor = PREVIEW_COLOR
        self.obj.ViewObject.Transparency = PREVIEW_TRANSPARENCY

        self.form = QtGui.QWidget()
        self.form.setWindowTitle(self.object_name)
        layout = QtGui.QFormLayout(self.form)
        self._spinboxes: dict[str, Any] = {}
        for key, label, default in self.field_specs:
            spin = QtGui.QDoubleSpinBox()
            spin.setDecimals(3)
            spin.setRange(0.001, 1_000_000.0)
            spin.setSuffix(' mm')
            spin.setValue(default)
            spin.valueChanged.connect(self._update_preview)
            layout.addRow(label, spin)
            self._spinboxes[key] = spin

        self._axis_combo = None
        if self.has_axis_choice:
            self._axis_combo = QtGui.QComboBox()
            self._axis_combo.addItems(['X', 'Y', 'Z'])
            self._axis_combo.setCurrentText('Z')
            self._axis_combo.currentTextChanged.connect(self._update_preview)
            layout.addRow('Axis', self._axis_combo)

        self._update_preview()

    def _values(self) -> dict[str, float]:
        return {key: spin.value() for key, spin in self._spinboxes.items()}

    def _axis(self) -> str | None:
        return self._axis_combo.currentText().lower() if self._axis_combo else None

    def _update_preview(self, *_args: Any) -> None:
        self.apply_dimensions(self.obj, self.anchor, self._values(), self._axis())
        # Scoped to just this preview primitive, not a full-document
        # recompute: this fires on every spin box keystroke, and a plain
        # `self.doc.recompute()` would re-recompute (and re-report the
        # errors of) every touched object in the document, including ones
        # unrelated to this preview - e.g. a broken Assembly DatumPoint
        # elsewhere in the same document.
        self.doc.recompute([self.obj])

    def getStandardButtons(self) -> Any:
        return QtGui.QDialogButtonBox.Ok | QtGui.QDialogButtonBox.Cancel

    def accept(self) -> bool:
        self._update_preview()
        self.doc.commitTransaction()
        self.doc.recompute([self.obj])
        fcgui.Control.closeDialog()
        return True

    def reject(self) -> bool:
        self.doc.abortTransaction()
        # abortTransaction() has already undone this panel's own object
        # creation/edits, restoring the document to its pre-panel state -
        # nothing of ours is left to recompute. Deliberately recompute
        # nothing rather than the whole document: `self.obj` no longer
        # exists to scope to, and a bare `self.doc.recompute()` here would
        # instead re-recompute (and re-report the errors of) every touched
        # object in the document, unrelated ones included.
        self.doc.recompute([])
        fcgui.Control.closeDialog()
        return True
