"""Plain-Python tests for urdf/xml_writer.py — no FreeCAD installation required."""

from xml.etree import ElementTree as ET

from freecad.freecad2urdf.urdf.model import (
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
from freecad.freecad2urdf.urdf.xml_writer import to_element, to_string


def _two_link_robot() -> UrdfRobot:
    base = UrdfLink(
        name='base_link',
        visual=UrdfVisual(geometry=Box(size=(0.2, 0.2, 0.1))),
        collision=UrdfCollision(geometry=Box(size=(0.2, 0.2, 0.1))),
        inertial=UrdfInertial(mass=1.5, origin=Pose(), ixx=0.01, iyy=0.01, izz=0.02),
    )
    arm = UrdfLink(
        name='arm_link',
        visual=UrdfVisual(geometry=Cylinder(radius=0.05, length=0.3)),
    )
    joint = UrdfJoint(
        name='shoulder',
        type='revolute',
        parent='base_link',
        child='arm_link',
        origin=Pose(xyz=(0.0, 0.0, 0.1)),
        axis=(0.0, 0.0, 1.0),
        lower=-1.57,
        upper=1.57,
        effort=10.0,
        velocity=1.0,
    )
    return UrdfRobot(name='test_robot', links=[base, arm], joints=[joint])


def test_root_element_has_robot_name():
    root = to_element(_two_link_robot())
    assert root.tag == 'robot'
    assert root.get('name') == 'test_robot'


def test_links_and_joints_present():
    root = to_element(_two_link_robot())
    link_names = {el.get('name') for el in root.findall('link')}
    joint_names = {el.get('name') for el in root.findall('joint')}
    assert link_names == {'base_link', 'arm_link'}
    assert joint_names == {'shoulder'}


def test_box_geometry_written_correctly():
    root = to_element(_two_link_robot())
    base = next(el for el in root.findall('link') if el.get('name') == 'base_link')
    box = base.find('visual/geometry/box')
    assert box is not None
    assert box.get('size') == '0.2 0.2 0.1'


def test_cylinder_geometry_written_correctly():
    root = to_element(_two_link_robot())
    arm = next(el for el in root.findall('link') if el.get('name') == 'arm_link')
    cylinder = arm.find('visual/geometry/cylinder')
    assert cylinder.get('radius') == '0.05'
    assert cylinder.get('length') == '0.3'


def test_link_with_no_collision_omits_collision_element():
    root = to_element(_two_link_robot())
    arm = next(el for el in root.findall('link') if el.get('name') == 'arm_link')
    assert arm.find('collision') is None


def test_inertial_written_correctly():
    root = to_element(_two_link_robot())
    base = next(el for el in root.findall('link') if el.get('name') == 'base_link')
    mass = base.find('inertial/mass')
    inertia = base.find('inertial/inertia')
    assert mass.get('value') == '1.5'
    assert inertia.get('ixx') == '0.01'
    assert inertia.get('izz') == '0.02'
    assert inertia.get('ixy') == '0'  # default off-diagonal terms are written as 0


def test_joint_type_and_parent_child():
    root = to_element(_two_link_robot())
    joint = root.find('joint')
    assert joint.get('type') == 'revolute'
    assert joint.find('parent').get('link') == 'base_link'
    assert joint.find('child').get('link') == 'arm_link'


def test_joint_origin_written_when_nonzero():
    root = to_element(_two_link_robot())
    joint = root.find('joint')
    assert joint.find('origin').get('xyz') == '0 0 0.1'


def test_identity_origin_is_omitted():
    # base_link's visual has the default (identity) Pose - no <origin> at all.
    root = to_element(_two_link_robot())
    base = next(el for el in root.findall('link') if el.get('name') == 'base_link')
    assert base.find('visual/origin') is None


def test_joint_limits_written_when_set():
    root = to_element(_two_link_robot())
    limit = root.find('joint/limit')
    assert limit.get('lower') == '-1.57'
    assert limit.get('upper') == '1.57'
    assert limit.get('effort') == '10'
    assert limit.get('velocity') == '1'


def test_joint_without_limits_omits_limit_element():
    joint = UrdfJoint(name='fixed_j', type='fixed', parent='a', child='b')
    robot = UrdfRobot(name='r', links=[UrdfLink('a'), UrdfLink('b')], joints=[joint])
    root = to_element(robot)
    assert root.find('joint/limit') is None


def test_joint_without_mimic_omits_mimic_element():
    root = to_element(_two_link_robot())
    joint = root.find('joint')
    assert joint.find('mimic') is None


def test_joint_without_limits_and_without_mimic_omits_mimic_element():
    joint = UrdfJoint(name='fixed_j', type='fixed', parent='a', child='b')
    robot = UrdfRobot(name='r', links=[UrdfLink('a'), UrdfLink('b')], joints=[joint])
    root = to_element(robot)
    assert root.find('joint/mimic') is None


def test_mimic_written_with_default_multiplier_and_offset():
    joint = UrdfJoint(
        name='mimic_j', type='revolute', parent='a', child='b', mimic_joint='shoulder',
    )
    robot = UrdfRobot(name='r', links=[UrdfLink('a'), UrdfLink('b')], joints=[joint])
    root = to_element(robot)
    mimic = root.find('joint/mimic')
    assert mimic is not None
    assert mimic.get('joint') == 'shoulder'
    assert mimic.get('multiplier') == '1'
    assert mimic.get('offset') == '0'


def test_mimic_written_with_nondefault_multiplier_and_offset():
    joint = UrdfJoint(
        name='mimic_j', type='revolute', parent='a', child='b',
        mimic_joint='shoulder', multiplier=-1.0, offset=0.5,
    )
    robot = UrdfRobot(name='r', links=[UrdfLink('a'), UrdfLink('b')], joints=[joint])
    root = to_element(robot)
    mimic = root.find('joint/mimic')
    assert mimic.get('joint') == 'shoulder'
    assert mimic.get('multiplier') == '-1'
    assert mimic.get('offset') == '0.5'


def test_sphere_and_mesh_geometry():
    robot = UrdfRobot(
        name='r',
        links=[
            UrdfLink('sphere_link', visual=UrdfVisual(geometry=Sphere(radius=0.1))),
            UrdfLink('mesh_link', visual=UrdfVisual(geometry=Mesh(filename='meshes/x.dae'))),
        ],
    )
    root = to_element(robot)
    sphere_link = root.find('.//link[@name="sphere_link"]')
    mesh_link = root.find('.//link[@name="mesh_link"]')
    assert sphere_link.find('visual/geometry/sphere').get('radius') == '0.1'
    assert mesh_link.find('visual/geometry/mesh').get('filename') == 'meshes/x.dae'


def test_to_string_is_valid_xml_with_declaration():
    text = to_string(_two_link_robot())
    assert text.startswith('<?xml version="1.0" encoding="UTF-8"?>')
    # Round-trip through a real XML parser to confirm well-formedness.
    root = ET.fromstring(text)
    assert root.tag == 'robot'
