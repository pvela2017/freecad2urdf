"""Bridges FreeCAD `Robot`/`Link`/`Joint` objects into the pure `urdf.model`
and writes the result: `<output>/<robot_name>.urdf` plus
`<output>/meshes/*.dae` for any non-primitive visual/collision geometry.

v1 export scope is deliberately plain URDF + meshes, not a full ROS package
skeleton (launch files, CMakeLists.txt, etc.) - see docs/architecture.md
design decision #6.
"""

from __future__ import annotations

import math
import os
from typing import Any

import FreeCAD as fc

from ..urdf import xml_writer
from ..urdf.model import (
    Box,
    Cylinder,
    Geometry,
    Mesh,
    Pose,
    Sphere,
    UrdfCollision,
    UrdfInertial,
    UrdfJoint,
    UrdfLink,
    UrdfRobot,
    UrdfVisual,
)
from ..urdf.ros_package import mesh_uri
from ..urdf.validators import validate
from ..utils.fc_utils import global_placement, xlink_global_placement, xlink_object
from ..utils.naming import urdf_safe_name
from .dae_exporter import export_mesh

DocumentObject = Any

_MM_TO_M = 1e-3


class ExportError(Exception):
    """Raised when a Robot can't be exported (see `.errors` for the details)."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__('; '.join(errors))
        self.errors = errors


def _placement_to_pose(placement: fc.Placement) -> Pose:
    x, y, z = placement.Base
    yaw, pitch, roll = placement.Rotation.toEuler()  # degrees
    return Pose(
        xyz=(x * _MM_TO_M, y * _MM_TO_M, z * _MM_TO_M),
        rpy=(math.radians(roll), math.radians(pitch), math.radians(yaw)),
    )


def _relative_pose(reference: fc.Placement, target: fc.Placement) -> Pose:
    """Return `target` expressed relative to `reference` (i.e. `reference^-1 * target`), as a
    Pose.
    """
    return _placement_to_pose(reference.inverse().multiply(target))


def _primitive_geometry(value: Any) -> tuple[Geometry, fc.Placement] | None:
    """Return `(Geometry, local_offset)` for a `Part::Box/Cylinder/Sphere`, or None otherwise.

    `value` is a `Link.Visual`/`Link.Collision` XLink value: a plain object,
    or an `(object, subname)` path whose leaf is the primitive.

    URDF's box/cylinder/sphere primitives are centered on their `<origin>`;
    FreeCAD's `Part::Box`/`Part::Cylinder` are anchored at a corner/base
    instead, so `local_offset` (in the object's own local frame) is the
    extra translation needed to reconcile the two conventions.
    """
    obj = xlink_object(value)
    if obj is None:
        return None
    if obj.TypeId == 'Part::Box':
        length, width, height = obj.Length.Value, obj.Width.Value, obj.Height.Value
        offset = fc.Placement(fc.Vector(length, width, height) * 0.5, fc.Rotation())
        return Box(size=(length * _MM_TO_M, width * _MM_TO_M, height * _MM_TO_M)), offset
    if obj.TypeId == 'Part::Cylinder':
        radius, height = obj.Radius.Value, obj.Height.Value
        offset = fc.Placement(fc.Vector(0, 0, height / 2), fc.Rotation())
        return Cylinder(radius=radius * _MM_TO_M, length=height * _MM_TO_M), offset
    if obj.TypeId == 'Part::Sphere':
        return Sphere(radius=obj.Radius.Value * _MM_TO_M), fc.Placement()
    return None


def _export_geometry(
        obj: Any,
        link_placement: fc.Placement,
        meshes_dir: str,
        mesh_basename: str,
        mesh_reference_placement: fc.Placement | None = None,
        ros_package: str = '',
        mesh_uri_style: str = 'Relative path',
        mesh_path_prefix: str = 'meshes/',
) -> tuple[Geometry, Pose]:
    """Return `(Geometry, origin)` for `obj`, exporting a mesh file as a side effect if needed.

    `mesh_reference_placement`, when given, is the frame a `.dae` mesh's own
    local origin is baked to - the exporting Link's `Origin` (LCS), so the
    mesh file's `(0,0,0)` lands on the picked LCS point instead of the
    object's native modeling origin, and the `<origin>` written here is the
    LCS's placement relative to the link frame rather than the object's own.
    Ignored for inline primitives (Box/Cylinder/Sphere), which have no
    separate mesh file to re-origin.

    `mesh_path_prefix` is prepended to the mesh's basename in the `<mesh
    filename>` URI written to the URDF (defaulting to today's flat
    `<output_dir>/{meshes/, robot_name.urdf}` layout). A full ROS 2 package
    export instead puts the `.urdf` in a sibling `urdf/` directory one level
    below `meshes/`, so it needs `../meshes/` here instead.
    """
    primitive = _primitive_geometry(obj)
    if primitive is not None:
        geometry, local_offset = primitive
        world_placement = xlink_global_placement(obj).multiply(local_offset)
        return geometry, _relative_pose(link_placement, world_placement)

    os.makedirs(meshes_dir, exist_ok=True)
    mesh_path = os.path.join(meshes_dir, f'{mesh_basename}.dae')
    export_mesh(
        obj, mesh_path, mesh_name=mesh_basename, reference_placement=mesh_reference_placement,
    )
    mesh_uri_path = f'{mesh_path_prefix}{mesh_basename}.dae'
    geometry = Mesh(filename=mesh_uri(mesh_uri_style, ros_package, mesh_uri_path))
    mesh_origin_placement = (
        mesh_reference_placement if mesh_reference_placement is not None
        else xlink_global_placement(obj)
    )
    origin = _relative_pose(link_placement, mesh_origin_placement)
    return geometry, origin


def _build_link(
        link: DocumentObject,
        meshes_dir: str,
        ros_package: str = '',
        mesh_uri_style: str = 'Relative path',
        mesh_path_prefix: str = 'meshes/',
) -> UrdfLink:
    name = urdf_safe_name(link.Label)
    # The exported .dae's basename comes from LinkName (a free-form field,
    # unlike Label it doesn't have to be unique in the tree), falling back to
    # Label when LinkName hasn't been filled in for this link.
    mesh_basename = urdf_safe_name(link.LinkName) if link.LinkName else name
    link_placement = global_placement(link)
    # Every link's Visual/Collision mesh is re-origined to its Origin (LCS)
    # when one is set, so the exported .dae's own (0,0,0) is that picked
    # point rather than the geometry's native modeling origin. Links with no
    # Origin set fall back to the previous behavior (mesh in its own local
    # frame) - see _export_geometry()'s docstring.
    # `Origin` may be an `(Assembly, 'part_link.LCS.')` sub-object path (an
    # LCS defined inside a part, picked through the Assembly) - resolved
    # through that path so it lands in assembly coordinates.
    mesh_reference_placement = xlink_global_placement(link.Origin)

    visual = None
    if link.Visual is not None:
        geometry, origin = _export_geometry(
            link.Visual, link_placement, meshes_dir, mesh_basename, mesh_reference_placement,
            ros_package=ros_package, mesh_uri_style=mesh_uri_style,
            mesh_path_prefix=mesh_path_prefix,
        )
        visual = UrdfVisual(geometry=geometry, origin=origin)

    collision = None
    if link.Collision is not None:
        # A Collision that needs its own mesh file (i.e. isn't a Box/
        # Cylinder/Sphere primitive) reuses the file already exported for
        # Visual instead of tessellating and writing a second one - no
        # separate <collision> .dae is ever written. Falls back to
        # exporting Collision's own file only when there's no Visual mesh
        # to reuse (Visual unset, or itself a primitive).
        collision_is_mesh = _primitive_geometry(link.Collision) is None
        if collision_is_mesh and visual is not None and isinstance(visual.geometry, Mesh):
            collision = UrdfCollision(geometry=visual.geometry, origin=visual.origin)
        else:
            geometry, origin = _export_geometry(
                link.Collision, link_placement, meshes_dir, mesh_basename, mesh_reference_placement,
                ros_package=ros_package, mesh_uri_style=mesh_uri_style,
                mesh_path_prefix=mesh_path_prefix,
            )
            collision = UrdfCollision(geometry=geometry, origin=origin)

    inertial = None
    if float(fc.Units.Quantity(link.Mass).getValueAs('kg')) > 0:
        inertial = UrdfInertial(
            mass=float(fc.Units.Quantity(link.Mass).getValueAs('kg')),
            origin=_relative_pose(link_placement, link.CenterOfMass),
            ixx=link.Ixx, iyy=link.Iyy, izz=link.Izz,
            ixy=link.Ixy, ixz=link.Ixz, iyz=link.Iyz,
        )

    return UrdfLink(name=name, visual=visual, collision=collision, inertial=inertial)


def _build_joint(joint: DocumentObject) -> UrdfJoint:
    parent_link = joint.Proxy.get_parent_link(joint)
    child_link = joint.Proxy.get_child(joint)
    parent_placement = global_placement(parent_link)
    joint_placement = parent_placement.multiply(joint.Origin)
    is_mimic = joint.Proxy.has_mimic(joint) and joint.MimicJoint is not None
    return UrdfJoint(
        name=urdf_safe_name(joint.JointName or joint.Label),
        type=joint.JointType,
        parent=urdf_safe_name(parent_link.Label),
        child=urdf_safe_name(child_link.Label),
        origin=_relative_pose(parent_placement, joint_placement),
        axis=tuple(joint.Axis) if joint.Proxy.has_axis(joint) else None,
        # LowerLimit/UpperLimit are already stored in URDF-native units
        # (radians for revolute, meters for prismatic - see joint.py) - no
        # conversion needed here.
        lower=joint.LowerLimit if joint.Proxy.has_limits(joint) else None,
        upper=joint.UpperLimit if joint.Proxy.has_limits(joint) else None,
        effort=joint.Effort if joint.Proxy.has_limits(joint) else None,
        velocity=joint.Velocity if joint.Proxy.has_limits(joint) else None,
        mimic_joint=(
            urdf_safe_name(joint.MimicJoint.JointName or joint.MimicJoint.Label)
            if is_mimic else None
        ),
        multiplier=joint.Multiplier if is_mimic else 1.0,
        # Unlike LowerLimit/UpperLimit above, Joint.Offset is DELIBERATELY
        # stored in FreeCAD-native units (degrees for revolute/continuous,
        # millimeters for prismatic - see joint.py's init_properties()), not
        # URDF-native units (rad/m), so it needs converting here. Do not
        # "simplify" this into the no-conversion pattern used for
        # LowerLimit/UpperLimit above - that would silently break mimic
        # offsets.
        offset=(
            (math.radians(joint.Offset) if joint.JointType != 'prismatic'
             else joint.Offset * _MM_TO_M)
            if is_mimic else 0.0
        ),
    )


def build_urdf_robot(
        robot: DocumentObject, meshes_dir: str, mesh_path_prefix: str = 'meshes/',
) -> UrdfRobot:
    """Build the pure `UrdfRobot` model for `robot`, exporting mesh files into `meshes_dir`.

    Mesh files are exported into `meshes_dir` as a side effect. `mesh_path_prefix` is
    forwarded to `_build_link`/`_export_geometry` - see `_export_geometry`'s docstring
    for why it exists.
    """
    name = urdf_safe_name(robot.RobotName or robot.Label)
    ros_package = getattr(robot, 'ROSPackage', '') or ''
    mesh_uri_style = getattr(robot, 'MeshUriStyle', 'Relative path')
    links = [
        _build_link(link, meshes_dir, ros_package, mesh_uri_style, mesh_path_prefix)
        for link in robot.Proxy.get_links(robot)
    ]
    joints = [_build_joint(joint) for joint in robot.Proxy.get_joints(robot)]
    return UrdfRobot(name=name, links=links, joints=joints)


def export_robot(robot: DocumentObject, output_dir: str) -> str:
    """Export `robot` to `<output_dir>/<robot_name>.urdf` (+ `<output_dir>/meshes/*.dae`).

    Returns the path to the written `.urdf` file. Raises `ExportError`
    (carrying the list of problems in `.errors`) without writing anything if
    the robot's kinematic tree is malformed (cycles, multiple roots, ...) or
    the assembled model fails validation (e.g. two links whose Labels
    sanitize to the same URDF name).
    """
    try:
        robot.Proxy.build_kinematic_tree(robot)  # fail fast, before exporting any meshes
    except ValueError as exc:
        raise ExportError([str(exc)]) from exc

    meshes_dir = os.path.join(output_dir, 'meshes')
    urdf_robot = build_urdf_robot(robot, meshes_dir)

    errors = validate(urdf_robot)
    if errors:
        raise ExportError(errors)

    os.makedirs(output_dir, exist_ok=True)
    urdf_path = os.path.join(output_dir, f'{urdf_robot.name}.urdf')
    xml_writer.write(urdf_robot, urdf_path)
    return urdf_path
