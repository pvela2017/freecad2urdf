"""freecad2urdf: build a robot description (links, joints, collisions,
materials, inertias) from a FreeCAD assembly and export it to URDF with
Collada meshes.

This module is safe to import without the FreeCAD GUI (e.g. from a headless
FreeCAD console or a build script). GUI-only code — the Workbench class and
toolbar/menu commands — lives in `init_gui.py`, which FreeCAD only imports
when the GUI is available.
"""

from .version import __version__

__all__ = ['__version__']
