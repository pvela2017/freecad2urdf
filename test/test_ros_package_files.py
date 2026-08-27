"""Plain-Python tests for urdf/ros_package_files.py — no FreeCAD installation required.

Run with: pytest
"""

from xml.etree import ElementTree as ET

from freecad.freecad2urdf.urdf.ros_package_files import (
    cmake_lists_txt,
    full_package_mesh_path_prefix,
    gazebo_launch_py,
    package_xml,
    rviz_launch_py,
)

# --- full_package_mesh_path_prefix ---


def test_mesh_path_prefix_relative_path_style_goes_up_a_level():
    assert full_package_mesh_path_prefix('Relative path') == '../meshes/'


def test_mesh_path_prefix_package_style_is_bare_meshes():
    assert full_package_mesh_path_prefix('package://') == 'meshes/'


def test_mesh_path_prefix_file_find_style_is_bare_meshes():
    assert full_package_mesh_path_prefix('file://$(find)') == 'meshes/'


# --- package_xml ---


def test_package_xml_substitutes_name():
    xml = package_xml('my_robot', include_rviz_launch=False, include_gazebo_launch=False)
    root = ET.fromstring(xml)
    assert root.findtext('name') == 'my_robot'


def test_package_xml_has_version_maintainer_license_placeholders():
    xml = package_xml('my_robot', include_rviz_launch=False, include_gazebo_launch=False)
    root = ET.fromstring(xml)
    assert root.findtext('version') == '0.0.1'
    maintainer = root.find('maintainer')
    assert maintainer is not None
    assert maintainer.text == 'TODO'
    assert maintainer.get('email') == 'TODO@example.com'
    assert root.findtext('license') == 'TODO'


def test_package_xml_no_flags_has_no_exec_depends():
    xml = package_xml('my_robot', include_rviz_launch=False, include_gazebo_launch=False)
    root = ET.fromstring(xml)
    assert root.findall('exec_depend') == []


def test_package_xml_rviz_only_has_expected_exec_depends():
    xml = package_xml('my_robot', include_rviz_launch=True, include_gazebo_launch=False)
    root = ET.fromstring(xml)
    deps = [el.text for el in root.findall('exec_depend')]
    assert deps == [
        'xacro',
        'ament_index_python',
        'launch',
        'launch_ros',
        'robot_state_publisher',
        'joint_state_publisher_gui',
    ]
    assert 'ros_gz_sim' not in deps
    assert 'ros_gz_bridge' not in deps


def test_package_xml_gazebo_only_has_expected_exec_depends():
    xml = package_xml('my_robot', include_rviz_launch=False, include_gazebo_launch=True)
    root = ET.fromstring(xml)
    deps = [el.text for el in root.findall('exec_depend')]
    # gazebo.launch.py's robot_state_publisher node builds `robot_description`
    # via `Command(['xacro ', urdf_path])`, so xacro must be depended on here
    # too, even though rviz's launch wasn't requested. Same reasoning applies
    # to ament_index_python/launch/launch_ros - gazebo_launch_py() imports
    # them directly regardless of rviz.
    assert deps == [
        'xacro',
        'ament_index_python',
        'launch',
        'launch_ros',
        'robot_state_publisher',
        'ros_gz_sim',
        'ros_gz_bridge',
    ]
    assert 'joint_state_publisher_gui' not in deps


def test_package_xml_both_flags_dedupes_robot_state_publisher():
    xml = package_xml('my_robot', include_rviz_launch=True, include_gazebo_launch=True)
    root = ET.fromstring(xml)
    deps = [el.text for el in root.findall('exec_depend')]
    assert deps.count('robot_state_publisher') == 1
    assert deps == [
        'xacro',
        'ament_index_python',
        'launch',
        'launch_ros',
        'robot_state_publisher',
        'joint_state_publisher_gui',
        'ros_gz_sim',
        'ros_gz_bridge',
    ]


def test_package_xml_has_urdf_depend_and_no_xacro_depend():
    xml = package_xml('my_robot', include_rviz_launch=True, include_gazebo_launch=True)
    root = ET.fromstring(xml)
    assert root.findtext('depend') == 'urdf'
    assert len(root.findall('depend')) == 1


def test_package_xml_is_well_formed():
    xml = package_xml('my_robot', include_rviz_launch=True, include_gazebo_launch=True)
    # Must not raise.
    ET.fromstring(xml)
    assert xml.startswith('<?xml version="1.0"?>')


# --- cmake_lists_txt ---


def test_cmake_lists_substitutes_package_name():
    text = cmake_lists_txt('my_robot', include_launch_dir=False)
    assert 'project(my_robot)' in text


def test_cmake_lists_includes_launch_dir_when_requested():
    text = cmake_lists_txt('my_robot', include_launch_dir=True)
    assert 'launch' in text.split('install(DIRECTORY', 1)[1].split(')', 1)[0]


def test_cmake_lists_excludes_launch_dir_by_default():
    text = cmake_lists_txt('my_robot', include_launch_dir=False)
    install_block = text.split('install(DIRECTORY', 1)[1].split(')', 1)[0]
    assert 'launch' not in install_block


def test_cmake_lists_always_includes_urdf_and_meshes():
    text = cmake_lists_txt('my_robot', include_launch_dir=False)
    install_block = text.split('install(DIRECTORY', 1)[1].split(')', 1)[0]
    assert 'urdf' in install_block
    assert 'meshes' in install_block


def test_cmake_lists_has_no_xacro_find_package():
    text = cmake_lists_txt('my_robot', include_launch_dir=True)
    assert 'xacro' not in text
    assert 'find_package(xacro' not in text


# --- rviz_launch_py ---


def test_rviz_launch_py_bakes_in_package_name_and_urdf_filename():
    text = rviz_launch_py('my_robot', 'my_robot.urdf')
    assert "get_package_share_directory('my_robot'), 'urdf', 'my_robot.urdf'" in text


def test_rviz_launch_py_has_robot_state_publisher_node():
    text = rviz_launch_py('my_robot', 'my_robot.urdf')
    assert "package='robot_state_publisher'" in text
    assert "executable='robot_state_publisher'" in text


def test_rviz_launch_py_has_joint_state_publisher_gui_node():
    text = rviz_launch_py('my_robot', 'my_robot.urdf')
    assert "package='joint_state_publisher_gui'" in text
    assert "executable='joint_state_publisher_gui'" in text


def test_rviz_launch_py_has_no_rviz2_node():
    text = rviz_launch_py('my_robot', 'my_robot.urdf')
    assert 'rviz2' not in text


def test_rviz_launch_py_has_generate_launch_description():
    text = rviz_launch_py('my_robot', 'my_robot.urdf')
    assert 'def generate_launch_description():' in text


def test_rviz_launch_py_is_valid_python():
    text = rviz_launch_py('my_robot', 'my_robot.urdf')
    compile(text, '<test>', 'exec')


# --- gazebo_launch_py ---


def test_gazebo_launch_py_bakes_in_package_name_and_urdf_filename():
    text = gazebo_launch_py('my_robot', 'my_robot.urdf')
    assert "get_package_share_directory('my_robot'), 'urdf', 'my_robot.urdf'" in text


def test_gazebo_launch_py_has_robot_state_publisher_node():
    text = gazebo_launch_py('my_robot', 'my_robot.urdf')
    assert "package='robot_state_publisher'" in text
    assert "executable='robot_state_publisher'" in text


def test_gazebo_launch_py_has_ros_gz_sim_create_node():
    text = gazebo_launch_py('my_robot', 'my_robot.urdf')
    assert "package='ros_gz_sim'" in text
    assert "executable='create'" in text
    assert "'-name', 'my_robot'" in text


def test_gazebo_launch_py_has_clock_bridge_node():
    text = gazebo_launch_py('my_robot', 'my_robot.urdf')
    assert "package='ros_gz_bridge'" in text
    assert "executable='parameter_bridge'" in text
    assert '/clock@rosgraph_msgs/msg/Clock[gz.msgs.Clock' in text


def test_gazebo_launch_py_includes_gz_sim_launch():
    text = gazebo_launch_py('my_robot', 'my_robot.urdf')
    assert "get_package_share_directory('ros_gz_sim')" in text
    assert 'gz_sim.launch.py' in text


def test_gazebo_launch_py_has_generate_launch_description():
    text = gazebo_launch_py('my_robot', 'my_robot.urdf')
    assert 'def generate_launch_description():' in text


def test_gazebo_launch_py_is_valid_python():
    text = gazebo_launch_py('my_robot', 'my_robot.urdf')
    compile(text, '<test>', 'exec')
