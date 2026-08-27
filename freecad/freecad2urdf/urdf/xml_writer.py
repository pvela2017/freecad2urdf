"""`UrdfRobot` (see `model.py`) -> pretty-printed URDF XML text.

No `FreeCAD` import - unit-testable with plain `pytest`.
"""

from __future__ import annotations

from xml.etree import ElementTree as ET

from .model import (
    Box,
    Cylinder,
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


def _fmt(*values: float) -> str:
    """Format numbers for an XML attribute, e.g. `_fmt(1.0, 0, -2.5) == '1 0 -2.5'`."""
    formatted = []
    for v in values:
        text = f'{v:.10g}'
        formatted.append(text)
    return ' '.join(formatted)


def _set_origin(parent: ET.Element, origin: Pose) -> None:
    if origin.xyz == (0.0, 0.0, 0.0) and origin.rpy == (0.0, 0.0, 0.0):
        return  # URDF defaults an absent <origin> to identity; skip the noise
    ET.SubElement(parent, 'origin', xyz=_fmt(*origin.xyz), rpy=_fmt(*origin.rpy))


def _add_geometry(parent: ET.Element, geometry) -> None:
    geometry_el = ET.SubElement(parent, 'geometry')
    if isinstance(geometry, Box):
        ET.SubElement(geometry_el, 'box', size=_fmt(*geometry.size))
    elif isinstance(geometry, Cylinder):
        ET.SubElement(
            geometry_el, 'cylinder',
            radius=_fmt(geometry.radius), length=_fmt(geometry.length),
        )
    elif isinstance(geometry, Sphere):
        ET.SubElement(geometry_el, 'sphere', radius=_fmt(geometry.radius))
    elif isinstance(geometry, Mesh):
        attrs = {'filename': geometry.filename}
        if geometry.scale != (1.0, 1.0, 1.0):
            attrs['scale'] = _fmt(*geometry.scale)
        ET.SubElement(geometry_el, 'mesh', **attrs)
    else:
        raise TypeError(f'Unknown geometry type: {type(geometry).__name__}')


def _add_visual(link_el: ET.Element, visual: UrdfVisual) -> None:
    visual_el = ET.SubElement(link_el, 'visual')
    _set_origin(visual_el, visual.origin)
    _add_geometry(visual_el, visual.geometry)
    if visual.material_name:
        ET.SubElement(visual_el, 'material', name=visual.material_name)


def _add_collision(link_el: ET.Element, collision: UrdfCollision) -> None:
    collision_el = ET.SubElement(link_el, 'collision')
    _set_origin(collision_el, collision.origin)
    _add_geometry(collision_el, collision.geometry)


def _add_inertial(link_el: ET.Element, inertial: UrdfInertial) -> None:
    inertial_el = ET.SubElement(link_el, 'inertial')
    _set_origin(inertial_el, inertial.origin)
    ET.SubElement(inertial_el, 'mass', value=_fmt(inertial.mass))
    ET.SubElement(
        inertial_el, 'inertia',
        ixx=_fmt(inertial.ixx), iyy=_fmt(inertial.iyy), izz=_fmt(inertial.izz),
        ixy=_fmt(inertial.ixy), ixz=_fmt(inertial.ixz), iyz=_fmt(inertial.iyz),
    )


def _add_link(robot_el: ET.Element, link: UrdfLink) -> None:
    link_el = ET.SubElement(robot_el, 'link', name=link.name)
    if link.visual:
        _add_visual(link_el, link.visual)
    if link.collision:
        _add_collision(link_el, link.collision)
    if link.inertial:
        _add_inertial(link_el, link.inertial)


def _add_joint(robot_el: ET.Element, joint: UrdfJoint) -> None:
    joint_el = ET.SubElement(robot_el, 'joint', name=joint.name, type=joint.type)
    _set_origin(joint_el, joint.origin)
    ET.SubElement(joint_el, 'parent', link=joint.parent)
    ET.SubElement(joint_el, 'child', link=joint.child)
    if joint.axis is not None:
        ET.SubElement(joint_el, 'axis', xyz=_fmt(*joint.axis))
    if joint.lower is not None or joint.upper is not None:
        limit_attrs = {
            'lower': _fmt(joint.lower if joint.lower is not None else 0.0),
            'upper': _fmt(joint.upper if joint.upper is not None else 0.0),
            'effort': _fmt(joint.effort if joint.effort is not None else 0.0),
            'velocity': _fmt(joint.velocity if joint.velocity is not None else 0.0),
        }
        ET.SubElement(joint_el, 'limit', **limit_attrs)
    if joint.mimic_joint is not None:
        ET.SubElement(
            joint_el, 'mimic', joint=joint.mimic_joint,
            multiplier=_fmt(joint.multiplier), offset=_fmt(joint.offset),
        )


def to_element(robot: UrdfRobot) -> ET.Element:
    """Build the `<robot>` XML element tree for `robot` (no pretty-printing)."""
    robot_el = ET.Element('robot', name=robot.name)
    for link in robot.links:
        _add_link(robot_el, link)
    for joint in robot.joints:
        _add_joint(robot_el, joint)
    return robot_el


def to_string(robot: UrdfRobot) -> str:
    """Render `robot` as a pretty-printed, UTF-8 URDF XML document (with XML declaration)."""
    root = to_element(robot)
    ET.indent(root, space='  ')
    body = ET.tostring(root, encoding='unicode')
    return f'<?xml version="1.0" encoding="UTF-8"?>\n{body}\n'


def write(robot: UrdfRobot, path: str) -> None:
    """Write `robot` as URDF XML to `path`."""
    with open(path, 'w', encoding='utf-8') as f:
        f.write(to_string(robot))
