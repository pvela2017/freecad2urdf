"""GUI-only entry point: registers commands and defines the Workbench class.

FreeCAD only imports this module when the GUI is up (unlike `__init__.py`,
which must stay importable headless). Importing each `commands.cmd_*` module
below runs its `fcgui.addCommand(...)` call as a side effect — that's what
registers the command with FreeCAD, before `Initialize()` references it by
name in a toolbar/menu list.
"""

import FreeCADGui as fcgui

from .commands import (
    cmd_calculate_inertia,  # noqa: F401
    cmd_collision_box,  # noqa: F401
    cmd_collision_cylinder,  # noqa: F401
    cmd_collision_sphere,  # noqa: F401
    cmd_export_urdf,  # noqa: F401
    cmd_new_joint,  # noqa: F401
    cmd_new_robot,  # noqa: F401
    cmd_set_joint_origin,  # noqa: F401
    cmd_set_link,  # noqa: F401
    cmd_set_material,  # noqa: F401
)
from .resources import icon_path

_COMMANDS = [
    # Robot
    'Freecad2Urdf_NewRobot',
    'Separator',
    # Joint
    'Freecad2Urdf_NewJoint',
    'Freecad2Urdf_SetJointOrigin',
    'Freecad2Urdf_SetLink',
    'Separator',
    # Collisions
    'Freecad2Urdf_CollisionBox',
    'Freecad2Urdf_CollisionCylinder',
    'Freecad2Urdf_CollisionSphere',
    'Separator',
    # Material / Inertia
    'Freecad2Urdf_SetMaterial',
    'Freecad2Urdf_CalculateInertia',
    'Separator',
    # Export
    'Freecad2Urdf_ExportUrdf',
]


class Freecad2UrdfWorkbench(fcgui.Workbench):
    """Build a robot description (links, joints, collisions, materials,
    inertias) from a FreeCAD assembly and export it to URDF + Collada meshes.
    """

    MenuText = 'freecad2urdf'
    ToolTip = 'Export URDF + Collada meshes from a FreeCAD assembly'
    Icon = icon_path('workbench.svg')

    def Initialize(self) -> None:
        self.appendToolbar('freecad2urdf', _COMMANDS)
        self.appendMenu('freecad2urdf', _COMMANDS)

    def GetClassName(self) -> str:
        return 'Gui::PythonWorkbench'


fcgui.addWorkbench(Freecad2UrdfWorkbench)
