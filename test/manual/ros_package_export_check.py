"""Headless integration test for the "Full ROS 2 package" export target:
`export/ros_package_exporter.py:export_ros_package()`.

Run with FreeCAD's own interpreter (no GUI needed) - see smoke_check.py and
this directory's README for how/why (in particular: results are written to
a result file next to this script, and snap installs must run it from a
path under $HOME):

    freecad.cmd test/manual/ros_package_export_check.py

This is a sibling to phase3_6_check.py (which already covers the plain
"Just URDF + meshes" export path in depth) rather than an extension of it -
kept separate so that already-large file doesn't keep growing, per this
repo's stated aversion to oversized modules (see CLAUDE.md's "Package
layout" section).
"""

import glob
import os
import shutil
import traceback
from xml.etree import ElementTree as ET

import FreeCAD as fc

from freecad.freecad2urdf.export.ros_package_exporter import export_ros_package
from freecad.freecad2urdf.export.urdf_exporter import ExportError, export_robot
from freecad.freecad2urdf.objects.robot import make_robot

RESULT_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), 'ros_package_export_check_result.txt',
)
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '_ros_package_export_check_out')
# Unlike phase3_6_check.py's OUT_DIR, this script relies on write-if-absent
# semantics for launch/*.launch.py files (Check 3 exercises that directly by
# hand-editing one) - leftover files from a *previous* run of this script
# would make those checks (and the "sentinel substitution actually changed"
# precondition) spuriously pass or fail depending on stale state. Start every
# run from a clean directory so it's self-contained.
shutil.rmtree(OUT_DIR, ignore_errors=True)
results: list[str] = []
failed = False


def check(label: str, condition: bool) -> None:
    global failed
    results.append(f'{"OK  " if condition else "FAIL"} {label}')
    failed = failed or not condition


def _make_single_link_robot(doc, name: str, box, base_link_name: str = 'base_link'):
    """Create a minimal one-link Robot in `doc` with `box` as its Visual."""
    robot = make_robot(doc, name, base_link_name=base_link_name)
    link = robot.Proxy.get_root_link(robot)
    link.Visual = box
    doc.recompute()
    robot.ExportTarget = 'Full ROS 2 package'
    return robot


try:
    doc = fc.newDocument('ROSPkgExportTest')

    box = doc.addObject('Part::Box', 'SharedBox')
    box.Length = box.Width = box.Height = 100  # mm
    doc.recompute()

    # --- Check 1: basic full-package layout, no launch files -----------
    robot1 = _make_single_link_robot(doc, 'BasicRobot', box)
    robot1.ROSPackage = 'my_pkg'
    ws1 = os.path.join(OUT_DIR, 'basic')
    pkg_dir1 = export_ros_package(robot1, ws1)
    check(
        'export_ros_package returns <workspace>/<package>',
        pkg_dir1 == os.path.join(ws1, 'my_pkg'),
    )

    urdf_path1 = os.path.join(pkg_dir1, 'urdf', 'BasicRobot.urdf')
    check('urdf/<robot_name>.urdf exists', os.path.isfile(urdf_path1))
    parsed1 = ET.parse(urdf_path1)
    check('urdf/<robot_name>.urdf is well-formed xml', parsed1.getroot().tag == 'robot')

    package_xml_path1 = os.path.join(pkg_dir1, 'package.xml')
    check('package.xml exists', os.path.isfile(package_xml_path1))
    package_xml_root1 = ET.parse(package_xml_path1).getroot()
    check('package.xml is well-formed xml', package_xml_root1.tag == 'package')
    name_el1 = package_xml_root1.find('name')
    check(
        f'package.xml <name> is "my_pkg" (got {name_el1.text if name_el1 is not None else None!r})',
        name_el1 is not None and name_el1.text == 'my_pkg',
    )

    cmake_path1 = os.path.join(pkg_dir1, 'CMakeLists.txt')
    check('CMakeLists.txt exists', os.path.isfile(cmake_path1))
    with open(cmake_path1) as f:
        cmake_text1 = f.read()
    check('CMakeLists.txt declares project(my_pkg)', 'project(my_pkg)' in cmake_text1)

    check(
        'no launch/ dir when neither launch option was selected',
        not os.path.isdir(os.path.join(pkg_dir1, 'launch')),
    )

    # --- Check 2: the 4 IncludeRvizLaunch/IncludeGazeboLaunch combos -----
    launch_combo_cases = (
        ('LaunchFF', False, False),
        ('LaunchFT', False, True),
        ('LaunchTF', True, False),
        ('LaunchTT', True, True),
    )
    pkg_dir_tt = None
    urdf_filename_tt = None
    robot_tt = None
    ws_tt = None
    for robot_name, include_rviz, include_gazebo in launch_combo_cases:
        robot = _make_single_link_robot(doc, robot_name, box)
        robot.ROSPackage = 'combo_pkg'
        robot.IncludeRvizLaunch = include_rviz
        robot.IncludeGazeboLaunch = include_gazebo
        ws = os.path.join(OUT_DIR, robot_name.lower())
        pkg_dir = export_ros_package(robot, ws)

        rviz_path = os.path.join(pkg_dir, 'launch', 'rviz.launch.py')
        gazebo_path = os.path.join(pkg_dir, 'launch', 'gazebo.launch.py')
        check(
            f'{robot_name}: launch/rviz.launch.py exists iff IncludeRvizLaunch={include_rviz}',
            os.path.isfile(rviz_path) == include_rviz,
        )
        check(
            f'{robot_name}: launch/gazebo.launch.py exists iff '
            f'IncludeGazeboLaunch={include_gazebo}',
            os.path.isfile(gazebo_path) == include_gazebo,
        )

        if include_rviz:
            with open(rviz_path) as f:
                rviz_text = f.read()
            compile(rviz_text, rviz_path, 'exec')
            check(f'{robot_name}: rviz.launch.py is syntactically valid Python', True)
            check(
                f'{robot_name}: rviz.launch.py references robot_state_publisher',
                'robot_state_publisher' in rviz_text,
            )
            check(
                f'{robot_name}: rviz.launch.py references joint_state_publisher_gui',
                'joint_state_publisher_gui' in rviz_text,
            )

        if include_gazebo:
            with open(gazebo_path) as f:
                gazebo_text = f.read()
            compile(gazebo_text, gazebo_path, 'exec')
            check(f'{robot_name}: gazebo.launch.py is syntactically valid Python', True)
            check(
                f'{robot_name}: gazebo.launch.py references robot_state_publisher',
                'robot_state_publisher' in gazebo_text,
            )
            check(
                f'{robot_name}: gazebo.launch.py references ros_gz_sim',
                'ros_gz_sim' in gazebo_text,
            )

        if robot_name == 'LaunchFT':
            # Gazebo-only: gazebo.launch.py's robot_state_publisher node still
            # builds robot_description via `Command(['xacro ', urdf_path])`,
            # so xacro must be an exec_depend even without rviz selected.
            package_xml_ft_root = ET.parse(os.path.join(pkg_dir, 'package.xml')).getroot()
            exec_depends_ft = [el.text for el in package_xml_ft_root.findall('exec_depend')]
            check(
                f'LaunchFT package.xml exec_depend set matches expectations '
                f'(got {exec_depends_ft})',
                set(exec_depends_ft) == {
                    'xacro', 'robot_state_publisher', 'ros_gz_sim', 'ros_gz_bridge',
                },
            )
            check(
                'LaunchFT package.xml has no joint_state_publisher_gui exec_depend',
                'joint_state_publisher_gui' not in exec_depends_ft,
            )

        if robot_name == 'LaunchTT':
            pkg_dir_tt = pkg_dir
            urdf_filename_tt = f'{robot_name}.urdf'
            robot_tt = robot
            ws_tt = ws
            package_xml_tt_root = ET.parse(os.path.join(pkg_dir, 'package.xml')).getroot()
            exec_depends_tt = [el.text for el in package_xml_tt_root.findall('exec_depend')]
            check(
                f'LaunchTT package.xml exec_depend set matches expectations '
                f'(got {exec_depends_tt})',
                set(exec_depends_tt) == {
                    'xacro', 'robot_state_publisher', 'joint_state_publisher_gui',
                    'ros_gz_sim', 'ros_gz_bridge',
                },
            )
            check(
                'LaunchTT package.xml has exactly one robot_state_publisher exec_depend '
                f'(got {exec_depends_tt.count("robot_state_publisher")})',
                exec_depends_tt.count('robot_state_publisher') == 1,
            )

    # --- Check 3: re-export always regenerates package.xml/CMakeLists.txt/.urdf
    # (fully derived from Robot properties), but leaves hand-edited launch
    # files alone (write-if-absent) -----------------------------------------
    package_xml_tt_path = os.path.join(pkg_dir_tt, 'package.xml')
    with open(package_xml_tt_path) as f:
        original_package_xml = f.read()
    sentinel_package_xml = original_package_xml.replace(
        '<version>0.0.1</version>', '<version>9.9.9-SENTINEL</version>',
    )
    check(
        'sentinel substitution actually changed package.xml (pre-condition)',
        sentinel_package_xml != original_package_xml,
    )
    with open(package_xml_tt_path, 'w') as f:
        f.write(sentinel_package_xml)

    cmake_tt_path = os.path.join(pkg_dir_tt, 'CMakeLists.txt')
    with open(cmake_tt_path) as f:
        original_cmake_tt = f.read()
    sentinel_cmake_tt = original_cmake_tt.replace(
        'cmake_minimum_required(VERSION 3.5)',
        '# SENTINEL_EDIT\ncmake_minimum_required(VERSION 3.5)',
    )
    check(
        'sentinel substitution actually changed CMakeLists.txt (pre-condition)',
        sentinel_cmake_tt != original_cmake_tt,
    )
    with open(cmake_tt_path, 'w') as f:
        f.write(sentinel_cmake_tt)

    rviz_tt_path = os.path.join(pkg_dir_tt, 'launch', 'rviz.launch.py')
    with open(rviz_tt_path) as f:
        original_rviz = f.read()
    sentinel_rviz = original_rviz + '\n# SENTINEL_EDIT\n'
    with open(rviz_tt_path, 'w') as f:
        f.write(sentinel_rviz)

    urdf_tt_path = os.path.join(pkg_dir_tt, 'urdf', urdf_filename_tt)
    with open(urdf_tt_path, 'w') as f:
        f.write('NOT VALID XML AT ALL <<<')

    export_ros_package(robot_tt, ws_tt)

    with open(package_xml_tt_path) as f:
        reexported_package_xml = f.read()
    check(
        'package.xml IS regenerated by re-export (sentinel version gone)',
        '<version>9.9.9-SENTINEL</version>' not in reexported_package_xml
        and '<version>0.0.1</version>' in reexported_package_xml,
    )

    with open(cmake_tt_path) as f:
        reexported_cmake_tt = f.read()
    check(
        'CMakeLists.txt IS regenerated by re-export (sentinel comment gone)',
        '# SENTINEL_EDIT' not in reexported_cmake_tt,
    )

    with open(rviz_tt_path) as f:
        reexported_rviz = f.read()
    check(
        'rviz.launch.py is left untouched by re-export (sentinel comment still present)',
        '# SENTINEL_EDIT' in reexported_rviz,
    )

    reexported_urdf_root = ET.parse(urdf_tt_path).getroot()
    check(
        'urdf file WAS regenerated by re-export (parses as valid xml again)',
        reexported_urdf_root.tag == 'robot',
    )

    # --- Check 4: relative-path mesh style round-trips inside a full package ---
    cyl_mesh = doc.addObject('Part::Cylinder', 'MeshCyl')
    cyl_mesh.Radius, cyl_mesh.Height = 30, 80
    box_mesh = doc.addObject('Part::Box', 'MeshBox')
    box_mesh.Length = box_mesh.Width = box_mesh.Height = 20
    doc.recompute()
    fusion = doc.addObject('Part::MultiFuse', 'MeshFusion')
    fusion.Shapes = [cyl_mesh, box_mesh]
    doc.recompute()

    mesh_robot = make_robot(doc, 'MeshRobot', base_link_name='blob_link')
    mesh_link = mesh_robot.Proxy.get_root_link(mesh_robot)
    mesh_link.Visual = fusion
    doc.recompute()
    mesh_robot.ExportTarget = 'Full ROS 2 package'
    mesh_robot.ROSPackage = 'mesh_pkg'
    mesh_robot.MeshUriStyle = 'Relative path'

    ws_mesh = os.path.join(OUT_DIR, 'mesh_relative')
    pkg_dir_mesh = export_ros_package(mesh_robot, ws_mesh)
    urdf_mesh_path = os.path.join(pkg_dir_mesh, 'urdf', 'MeshRobot.urdf')
    urdf_mesh_root = ET.parse(urdf_mesh_path).getroot()
    mesh_el = urdf_mesh_root.find('.//mesh')
    mesh_filename = mesh_el.get('filename') if mesh_el is not None else None
    check(
        f'full-package relative mesh filename starts with "../meshes/" (got {mesh_filename!r})',
        bool(mesh_filename) and mesh_filename.startswith('../meshes/'),
    )
    if mesh_filename:
        resolved_mesh_path = os.path.normpath(
            os.path.join(os.path.dirname(urdf_mesh_path), mesh_filename),
        )
        check(
            f'"../meshes/" mesh filename resolves to a real file on disk (resolved to '
            f'{resolved_mesh_path})',
            os.path.isfile(resolved_mesh_path),
        )
        check(
            'resolved mesh file actually lives under <pkg>/meshes/',
            os.path.dirname(resolved_mesh_path) == os.path.join(pkg_dir_mesh, 'meshes'),
        )

    # --- Check 5: defensive validation - empty/whitespace ROSPackage raises ---
    invalid_robot = _make_single_link_robot(doc, 'InvalidRobot', box)
    invalid_robot.ROSPackage = '   '
    ws_invalid = os.path.join(OUT_DIR, 'invalid')
    raised = False
    try:
        export_ros_package(invalid_robot, ws_invalid)
    except ExportError:
        raised = True
    check('export_ros_package raises ExportError when ROSPackage is blank', raised)
    check(
        'nothing was written when ROSPackage was blank',
        not os.path.exists(ws_invalid),
    )

    # --- Check 6: defaults + plain export_robot() regression guard ---------
    default_robot = make_robot(doc, 'DefaultRobot', base_link_name='default_link')
    check(
        f"a freshly created Robot's ExportTarget defaults to 'Just URDF + meshes' "
        f'(got {default_robot.ExportTarget!r})',
        default_robot.ExportTarget == 'Just URDF + meshes',
    )

    # Uses the mesh (non-primitive) fusion shape rather than the plain box,
    # so this also re-verifies bare "meshes/x.dae" filenames (unaffected by
    # the "../meshes/" correction that only applies inside a full package).
    # A distinct base_link_name from mesh_robot's ('blob_link') above -
    # otherwise FreeCAD auto-uniquifies the Label on collision (e.g. to
    # "blob_link001"), which would then leak into the exported mesh filename
    # this check is asserting on, for a reason unrelated to what's tested.
    plain_mesh_robot = make_robot(doc, 'PlainMeshRobot', base_link_name='plain_blob_link')
    plain_mesh_link = plain_mesh_robot.Proxy.get_root_link(plain_mesh_robot)
    plain_mesh_link.Visual = fusion
    doc.recompute()
    plain_mesh_robot.ExportTarget = 'Just URDF + meshes'  # irrelevant to export_robot() itself
    plain_out = os.path.join(OUT_DIR, 'plain')
    plain_urdf_path = export_robot(plain_mesh_robot, plain_out)
    check(
        'plain export_robot() still writes a flat <output>/<name>.urdf (no urdf/ subfolder)',
        plain_urdf_path == os.path.join(plain_out, 'PlainMeshRobot.urdf'),
    )
    check(
        'plain export_robot() output has no package.xml',
        not os.path.isfile(os.path.join(plain_out, 'package.xml')),
    )
    check(
        'plain export_robot() has no urdf/ subfolder (the .urdf sits directly in output_dir)',
        not os.path.isdir(os.path.join(plain_out, 'urdf')),
    )
    plain_dae_files = glob.glob(os.path.join(plain_out, 'meshes', '*.dae'))
    check(
        f'plain export_robot() writes <output>/meshes/*.dae (found {plain_dae_files})',
        len(plain_dae_files) == 1,
    )
    with open(plain_urdf_path) as f:
        plain_urdf_text = f.read()
    check(
        'plain export_robot() mesh filename is bare "meshes/x.dae" (no "../" prefix)',
        '<mesh filename="meshes/plain_blob_link.dae"' in plain_urdf_text,
    )

    # --- Check 7: re-exporting the SAME output dir after flipping a launch
    # option on keeps package.xml/CMakeLists.txt in sync (regression guard for
    # the staleness bug where _write_if_absent() left them describing the
    # first export's flags forever) -----------------------------------------
    staleness_robot = _make_single_link_robot(doc, 'StalenessRobot', box)
    staleness_robot.ROSPackage = 'staleness_pkg'
    ws_staleness = os.path.join(OUT_DIR, 'staleness')

    pkg_dir_stale_before = export_ros_package(staleness_robot, ws_staleness)
    cmake_stale_before_path = os.path.join(pkg_dir_stale_before, 'CMakeLists.txt')
    with open(cmake_stale_before_path) as f:
        cmake_stale_before = f.read()
    install_block_before = cmake_stale_before.split('install(DIRECTORY', 1)[1].split(')', 1)[0]
    check(
        'staleness check precondition: first export (no launch options) does not '
        f'install launch/ (install block: {install_block_before!r})',
        'launch' not in install_block_before,
    )
    package_xml_stale_before_root = ET.parse(
        os.path.join(pkg_dir_stale_before, 'package.xml'),
    ).getroot()
    exec_depends_stale_before = [
        el.text for el in package_xml_stale_before_root.findall('exec_depend')
    ]
    check(
        'staleness check precondition: first export (no launch options) has no '
        f'exec_depends (got {exec_depends_stale_before})',
        exec_depends_stale_before == [],
    )

    staleness_robot.IncludeRvizLaunch = True
    pkg_dir_stale_after = export_ros_package(staleness_robot, ws_staleness)

    with open(os.path.join(pkg_dir_stale_after, 'CMakeLists.txt')) as f:
        cmake_stale_after = f.read()
    install_block_after = cmake_stale_after.split('install(DIRECTORY', 1)[1].split(')', 1)[0]
    check(
        'CMakeLists.txt is regenerated to install launch/ after re-export with '
        f'IncludeRvizLaunch=True (install block: {install_block_after!r})',
        'launch' in install_block_after,
    )

    package_xml_stale_after_root = ET.parse(
        os.path.join(pkg_dir_stale_after, 'package.xml'),
    ).getroot()
    exec_depends_stale_after = [
        el.text for el in package_xml_stale_after_root.findall('exec_depend')
    ]
    check(
        'package.xml picks up rviz-related exec_depends after re-export with '
        f'IncludeRvizLaunch=True (got {exec_depends_stale_after})',
        {'xacro', 'robot_state_publisher', 'joint_state_publisher_gui'}.issubset(
            set(exec_depends_stale_after),
        ),
    )

    fc.closeDocument(doc.Name)

except Exception:
    results.append('EXCEPTION:')
    results.append(traceback.format_exc())
    failed = True

results.append('\nRESULT: ' + ('FAILED' if failed else 'ALL PASSED'))
with open(RESULT_FILE, 'w') as f:
    f.write('\n'.join(results) + '\n')
