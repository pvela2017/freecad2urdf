"""Headless integration test for Phases 3-6: collision generation, material
reading, inertia calculation, and URDF + Collada export.

Run with FreeCAD's own interpreter (no GUI needed) - see smoke_check.py and
this directory's README for how/why (in particular: results are written to
a result file next to this script, and snap installs must run it from a
path under $HOME):

    freecad.cmd test/manual/phase3_6_check.py

Inertia results are checked against the closed-form inertia of a solid cube
(Ixx = Iyy = Izz = (1/6) m a**2 about its center) and, for a multi-solid
compound shape, of a solid box made of two such cubes (see
test/test_inertia_pure_compound.py for the same check in pure Python).
Material density is read from a real material card bundled with FreeCAD, so
this also exercises utils/material_utils.py against actual `.FCMat` files,
not just the pure YAML-parsing logic test_material_parsing.py covers.
"""

import glob
import math
import os
import traceback
from xml.etree import ElementTree as ET

RESULT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'phase3_6_check_result.txt')
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '_phase3_6_check_out')
results: list[str] = []
failed = False


def check(label: str, condition: bool) -> None:
    global failed
    results.append(f'{"OK  " if condition else "FAIL"} {label}')
    failed = failed or not condition


try:
    import FreeCAD as fc

    from freecad.freecad2urdf.export.collada_writer import to_string as collada_to_string
    from freecad.freecad2urdf.export.urdf_exporter import export_robot
    from freecad.freecad2urdf.inertia.calculator import (
        compute_link_inertia,
        compute_link_inertia_and_sync_robot,
        compute_robot_inertia,
    )
    from freecad.freecad2urdf.objects.joint import make_joint
    from freecad.freecad2urdf.objects.link import make_link
    from freecad.freecad2urdf.objects.robot import make_robot
    from freecad.freecad2urdf.utils.geometry_utils import place_box, place_cylinder, place_sphere
    from freecad.freecad2urdf.utils.material_utils import (
        density_kg_per_m3,
        list_material_cards,
        read_density_string,
    )
    from freecad.freecad2urdf.utils.placement_utils import resolve_link_placements

    doc = fc.newDocument('P3456')

    # --- Phase 3: collision generation ---------------------------------
    # `src`'s corner (the anchor the old bbox helpers derived automatically)
    # is now passed in explicitly, along with explicit dimensions - the
    # point-anchored helpers no longer read a source shape at all.
    src = doc.addObject('Part::Box', 'Src')
    src.Length, src.Width, src.Height = 100, 50, 20  # mm
    src.Placement = fc.Placement(fc.Vector(10, 0, 0), fc.Rotation())
    doc.recompute()
    anchor = fc.Vector(10, 0, 0)

    box = doc.addObject('Part::Box', 'CollisionBox')
    place_box(box, anchor, 100, 50, 20)
    doc.recompute()
    check(
        'anchored box has correct dims',
        (box.Length.Value, box.Width.Value, box.Height.Value) == (100, 50, 20),
    )
    check('anchored box placed at anchor', tuple(box.Placement.Base) == (10.0, 0.0, 0.0))

    cyl = doc.addObject('Part::Cylinder', 'CollisionCylinder')
    place_cylinder(cyl, anchor, radius=50.0, height=20, axis='z')
    doc.recompute()
    check('anchored cylinder height == Z extent', cyl.Height.Value == 20)
    check('anchored cylinder radius == max(half X, half Y)', cyl.Radius.Value == 50.0)

    sph = doc.addObject('Part::Sphere', 'CollisionSphere')
    expected_r = math.sqrt(100 ** 2 + 50 ** 2 + 20 ** 2) / 2
    place_sphere(sph, anchor, expected_r)
    doc.recompute()
    check('anchored sphere radius == half diagonal', abs(sph.Radius.Value - expected_r) < 1e-9)

    # --- Phase 4: material reading, against a real bundled .FCMat card ---
    air_cards = glob.glob(
        '/snap/freecad/*/usr/share/Mod/Material/Resources/Materials/Fluid/Air.FCMat',
    )
    if not air_cards:
        # Non-snap installs: search common system Mod locations instead.
        air_cards = glob.glob(
            '/usr/**/Mod/Material/Resources/Materials/Fluid/Air.FCMat', recursive=True,
        )
    check('found a bundled Air.FCMat card', bool(air_cards))
    if air_cards:
        density_str = read_density_string(air_cards[0])
        check('Air density string parses', bool(density_str))
        density_value = density_kg_per_m3(density_str)
        check(
            f'Air density ~1.2 kg/m^3 (got {density_value:.4f})', abs(density_value - 1.204) < 0.01,
        )

    # Regression: list_material_cards() must find (close to) the whole
    # library, not the ~17 the stock MaterialEditor dialog's helper
    # collapses 200 real cards down to via a directory-keyed dict - see
    # utils/material_utils.py's module docstring.
    all_cards = list_material_cards()
    check(
        f'list_material_cards finds most of the library (got {len(all_cards)})',
        len(all_cards) >= 100,
    )
    card_names = [name for name, _path in all_cards]
    check(
        'material list is sorted case-insensitively',
        card_names == sorted(card_names, key=str.lower),
    )

    # --- Phase 5: inertia calculation, checked against a closed-form cube ---
    robot = make_robot(doc, 'InertiaRobot', base_link_name='cube_link')
    link = robot.Proxy.get_root_link(robot)

    a_mm = 100.0  # 100mm cube -> 0.1m
    cube = doc.addObject('Part::Box', 'Cube')
    cube.Length = cube.Width = cube.Height = a_mm
    doc.recompute()
    link.Visual = cube
    density_kgm3 = 1000.0
    link.MaterialDensity = f'{density_kgm3} kg/m^3'
    doc.recompute()

    compute_link_inertia(link)
    a_m = a_mm / 1000.0
    expected_mass = density_kgm3 * a_m ** 3
    expected_ixx = (1 / 6) * expected_mass * a_m ** 2
    mass_kg = float(fc.Units.Quantity(link.Mass).getValueAs('kg'))
    check(
        f'cube mass matches closed form (got {mass_kg:.6f}, expected {expected_mass:.6f})',
        abs(mass_kg - expected_mass) < 1e-9,
    )
    check(
        f'cube Ixx matches closed form (got {link.Ixx:.8f}, expected {expected_ixx:.8f})',
        abs(link.Ixx - expected_ixx) < 1e-9,
    )
    check('cube Ixy ~ 0 (symmetric)', abs(link.Ixy) < 1e-12)

    errors = compute_robot_inertia(robot)
    check('compute_robot_inertia reports no errors', errors == [])
    robot_mass_kg = float(fc.Units.Quantity(robot.Mass).getValueAs('kg'))
    check('robot.Mass aggregated correctly', abs(robot_mass_kg - expected_mass) < 1e-9)

    # skip_link and override_link are deliberately independent test
    # scenarios (SkipInertiaCalc/MassOverride are properties tested in
    # isolation, not meant to interact kinematically with cube_link), and
    # Robot.Group can only hold a single top-level Link now - so each gets
    # its own small Robot rather than being a sibling of `link` under `robot`.
    robot2 = make_robot(doc, 'InertiaRobot2', base_link_name='skip_link')
    link2 = robot2.Proxy.get_root_link(robot2)
    link2.Visual = cube
    link2.SkipInertiaCalc = True
    compute_link_inertia(link2)
    check(
        'SkipInertiaCalc leaves mass at 0',
        float(fc.Units.Quantity(link2.Mass).getValueAs('kg')) == 0.0,
    )

    robot3 = make_robot(doc, 'InertiaRobot3', base_link_name='override_link')
    link3 = robot3.Proxy.get_root_link(robot3)
    link3.Visual = cube
    link3.MassOverride = True
    link3.Mass = fc.Units.Quantity('5 kg')
    compute_link_inertia(link3)
    check(
        'MassOverride keeps the user-entered mass',
        abs(float(fc.Units.Quantity(link3.Mass).getValueAs('kg')) - 5.0) < 1e-9,
    )
    expected_ixx_override = (1 / 6) * 5.0 * a_m ** 2
    check(
        'MassOverride rescales inertia to that mass', abs(link3.Ixx - expected_ixx_override) < 1e-9,
    )

    # --- Phase 5b: compute_link_inertia_and_sync_robot (dual-mode Calculate Inertia) ---
    # A 2-link chain (base4 -> joint4 -> child4), each with its own known
    # mass, so the resync-on-single-link-calc path can be verified as an
    # actual sum over ALL the robot's links, not just a copy of the one
    # link just (re)computed.
    robot4 = make_robot(doc, 'SyncRobot', base_link_name='base4')
    base4 = robot4.Proxy.get_root_link(robot4)
    base4.Visual = cube  # the 100mm/1000kg-m^3 cube from Phase 5 above -> 1.0 kg
    base4.MaterialDensity = f'{density_kgm3} kg/m^3'
    compute_link_inertia(base4)  # sets base4.Mass directly, WITHOUT going through the sync path
    base4_mass_kg = float(fc.Units.Quantity(base4.Mass).getValueAs('kg'))
    check(
        f'base4 mass computed independently (got {base4_mass_kg:.6f})',
        abs(base4_mass_kg - expected_mass) < 1e-9,
    )

    joint4 = make_joint(doc, base4, joint_type='fixed', name='j4')
    child4 = joint4.Proxy.get_child(joint4)
    child4.Label = 'child4'
    b_mm = 50.0  # a different, smaller cube -> a different, distinguishable mass
    child_cube = doc.addObject('Part::Box', 'ChildCube')
    child_cube.Length = child_cube.Width = child_cube.Height = b_mm
    doc.recompute()
    child4.Visual = child_cube
    child4.MaterialDensity = f'{density_kgm3} kg/m^3'
    doc.recompute()
    b_m = b_mm / 1000.0
    expected_child_mass = density_kgm3 * b_m ** 3

    sync_errors = compute_link_inertia_and_sync_robot(child4)
    check('compute_link_inertia_and_sync_robot(child4) reports no errors', sync_errors == [])
    child4_mass_kg = float(fc.Units.Quantity(child4.Mass).getValueAs('kg'))
    check(
        f'child4 mass computed correctly (got {child4_mass_kg:.6f}, expected '
        f'{expected_child_mass:.6f})',
        abs(child4_mass_kg - expected_child_mass) < 1e-9,
    )
    robot4_mass_kg = float(fc.Units.Quantity(robot4.Mass).getValueAs('kg'))
    expected_robot4_mass = base4_mass_kg + expected_child_mass
    check(
        'robot4.Mass resynced as the SUM of both links (not just the just-computed child) '
        f'(got {robot4_mass_kg:.6f}, expected {expected_robot4_mass:.6f})',
        abs(robot4_mass_kg - expected_robot4_mass) < 1e-9,
    )

    # A link whose compute_link_inertia() raises ValueError (no Visual set,
    # and no material anywhere) - errors must come back as exactly one
    # string, and Robot.Mass must be left untouched (not resynced). A
    # sentinel Robot.Mass value (deliberately wrong) proves "untouched"
    # rather than merely "coincidentally still correct".
    joint5 = make_joint(doc, child4, joint_type='fixed', name='j5')
    child5 = joint5.Proxy.get_child(joint5)
    child5.Label = 'child5'  # no Visual assigned -> compute_link_inertia raises ValueError
    robot4.Mass = fc.Units.Quantity('99 kg')  # sentinel
    error_errors = compute_link_inertia_and_sync_robot(child5)
    check(
        f'link with no Visual returns exactly one error string (got {error_errors})',
        len(error_errors) == 1 and isinstance(error_errors[0], str),
    )
    check(
        'Robot.Mass is left at its sentinel value (NOT resynced) after a link ValueError '
        f'(got {robot4.Mass})',
        abs(float(fc.Units.Quantity(robot4.Mass).getValueAs('kg')) - 99.0) < 1e-9,
    )
    check(
        'errored child5.Mass stays at 0 (untouched)',
        float(fc.Units.Quantity(child5.Mass).getValueAs('kg')) == 0.0,
    )

    # A standalone link, never added to any Robot's Group at all - resync
    # must be silently skipped (no error, no exception), since there is no
    # Robot to resync.
    standalone = make_link(doc, 'StandaloneLink')
    standalone.Visual = cube
    standalone.MaterialDensity = f'{density_kgm3} kg/m^3'
    doc.recompute()
    check('standalone link has no owning Robot', standalone.Proxy.get_robot(standalone) is None)
    standalone_errors = compute_link_inertia_and_sync_robot(standalone)
    check(f'standalone link returns no errors (got {standalone_errors})', standalone_errors == [])
    standalone_mass_kg = float(fc.Units.Quantity(standalone.Mass).getValueAs('kg'))
    check(
        f'standalone link mass is still computed (got {standalone_mass_kg:.6f})',
        abs(standalone_mass_kg - expected_mass) < 1e-9,
    )

    # --- Collada writer smoke check (pure-python cases already covered by pytest) ---
    text = collada_to_string([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 1, 2)])
    check('collada writer produces xml-looking output', text.startswith('<?xml'))

    # --- Phase 6: full export, primitive-only robot (no mesh files expected) ---
    export_doc = fc.newDocument('ExportTest')
    erobot = make_robot(export_doc, 'ExpRobot', base_link_name='base_link')
    base = erobot.Proxy.get_root_link(erobot)
    check(
        f"a freshly created Robot's MeshUriStyle defaults to 'Relative path' "
        f'(got {erobot.MeshUriStyle!r})',
        erobot.MeshUriStyle == 'Relative path',
    )

    base_box = export_doc.addObject('Part::Box', 'BaseBox')
    base_box.Length = base_box.Width = base_box.Height = 100
    export_doc.recompute()
    base.Visual = base_box
    base.Collision = base_box
    base.MaterialDensity = '1000 kg/m^3'

    arm_box = export_doc.addObject('Part::Box', 'ArmBox')
    arm_box.Length, arm_box.Width, arm_box.Height = 200, 20, 20
    arm_box.Placement = fc.Placement(fc.Vector(0, 0, 100), fc.Rotation())
    export_doc.recompute()

    joint = make_joint(export_doc, base, joint_type='revolute', name='shoulder')
    arm = joint.Proxy.get_child(joint)
    arm.Label = 'arm_link'
    arm.Visual = arm_box
    arm.MaterialDensity = '1000 kg/m^3'
    export_doc.recompute()

    joint.Origin = fc.Placement(fc.Vector(0, 0, 100), fc.Rotation())
    joint.LowerLimit, joint.UpperLimit, joint.Effort, joint.Velocity = -1.5, 1.5, 10, 1
    export_doc.recompute()

    resolve_link_placements(erobot)
    export_doc.recompute()
    compute_robot_inertia(erobot)

    primitives_out = os.path.join(OUT_DIR, 'primitives')
    urdf_path = export_robot(erobot, primitives_out)
    check('export_robot wrote a urdf file', os.path.isfile(urdf_path))
    with open(urdf_path) as f:
        urdf_text = f.read()
    check('urdf has the robot name', 'name="ExpRobot"' in urdf_text)
    check('urdf has both links', 'name="base_link"' in urdf_text and 'name="arm_link"' in urdf_text)
    check('urdf has the revolute joint', 'type="revolute"' in urdf_text)
    check('box geometry is inlined (no mesh for a primitive)', '<box size=' in urdf_text)
    check(
        'no meshes/ dir for an all-primitive robot',
        not os.path.isdir(os.path.join(primitives_out, 'meshes')),
    )
    check(
        'joint limits pass through unconverted (already radians)',
        'lower="-1.5"' in urdf_text and 'upper="1.5"' in urdf_text,
    )

    parsed = ET.fromstring(urdf_text)
    check('exported urdf is well-formed xml', parsed.tag == 'robot')
    joint_origin = parsed.find('joint/origin')
    xyz = tuple(float(v) for v in joint_origin.get('xyz').split())
    check(
        f'joint origin xyz ~ (0,0,0.1) (got {xyz})',
        all(abs(a - b) < 1e-9 for a, b in zip(xyz, (0.0, 0.0, 0.1))),
    )

    # --- Export with a non-primitive (mesh) visual shape, and a multi-solid compound ---
    mesh_doc = fc.newDocument('MeshExportTest')
    mrobot = make_robot(mesh_doc, 'MeshRobot', base_link_name='blob_link')
    mlink = mrobot.Proxy.get_root_link(mrobot)
    cyl2 = mesh_doc.addObject('Part::Cylinder', 'C')
    cyl2.Radius, cyl2.Height = 30, 80
    box2 = mesh_doc.addObject('Part::Box', 'B2')
    box2.Length = box2.Width = box2.Height = 20
    mesh_doc.recompute()
    fusion = mesh_doc.addObject('Part::MultiFuse', 'Fusion')
    fusion.Shapes = [cyl2, box2]
    mesh_doc.recompute()
    mlink.Visual = fusion
    mlink.MaterialDensity = '1000 kg/m^3'
    mesh_doc.recompute()

    errors = compute_robot_inertia(mrobot)
    check('compound-shape inertia calc reports no errors', errors == [])

    mesh_out = os.path.join(OUT_DIR, 'mesh')
    murdf_path = export_robot(mrobot, mesh_out)
    check('mesh-robot export wrote a urdf file', os.path.isfile(murdf_path))
    dae_files = glob.glob(os.path.join(mesh_out, 'meshes', '*.dae'))
    check(f'mesh export wrote exactly one .dae file (found {dae_files})', len(dae_files) == 1)
    with open(murdf_path) as f:
        mtext = f.read()
    check(
        'urdf references the exported mesh file', '<mesh filename="meshes/blob_link.dae"' in mtext,
    )
    if dae_files:
        dae_root = ET.parse(dae_files[0]).getroot()
        check('exported .dae is well-formed xml', dae_root.tag.endswith('COLLADA'))

    # --- Mesh URI style: MeshUriStyle/ROSPackage set directly on the robot
    # object (bypassing the export dialog entirely - the dialog itself is
    # GUI-only and needs its own gui_smoke_check.py-style coverage), for
    # each of the 3 supported styles. ---
    mrobot.ROSPackage = 'my_robot'
    mesh_uri_style_cases = (
        ('Relative path', 'relative', 'meshes/blob_link.dae'),
        ('package://', 'package', 'package://my_robot/meshes/blob_link.dae'),
        ('file://$(find)', 'file_find', 'file://$(find my_robot)/meshes/blob_link.dae'),
    )
    for style, dirname, expected_filename in mesh_uri_style_cases:
        mrobot.MeshUriStyle = style
        check(f'MeshUriStyle set to {style!r}', mrobot.MeshUriStyle == style)
        style_out = os.path.join(OUT_DIR, f'mesh_uri_{dirname}')
        style_urdf_path = export_robot(mrobot, style_out)
        with open(style_urdf_path) as f:
            style_text = f.read()
        check(
            f'MeshUriStyle {style!r} produces filename="{expected_filename}" '
            f'(urdf: {style_text[style_text.find("<mesh"):style_text.find("<mesh") + 120]!r})',
            f'<mesh filename="{expected_filename}"' in style_text,
        )
    # Reset to defaults so the checks below (which assert bare
    # "meshes/blob_link.dae" filenames) aren't affected by this section.
    mrobot.ROSPackage = ''
    mrobot.MeshUriStyle = 'Relative path'

    # --- LinkName (not Label) names the exported mesh, when set ---
    mlink.LinkName = 'CustomMeshName'
    mesh_doc.recompute()
    mesh_out_label2 = os.path.join(OUT_DIR, 'mesh_label2')
    export_robot(mrobot, mesh_out_label2)
    label2_dae_names = sorted(
        os.path.basename(p) for p in glob.glob(os.path.join(mesh_out_label2, 'meshes', '*.dae'))
    )
    check(
        f'.dae is named after LinkName when set (found {label2_dae_names})',
        label2_dae_names == ['CustomMeshName.dae'],
    )
    mlink.LinkName = ''
    mesh_doc.recompute()

    # --- Visual and Collision as two DIFFERENT non-primitive meshes: no
    # separate Collision .dae is written - Collision reuses Visual's file ---
    collision_blob = mesh_doc.addObject('Part::Feature', 'CollisionBlob')
    collision_blob.Shape = cyl2.Shape.copy()
    mesh_doc.recompute()
    mlink.Collision = collision_blob
    mesh_doc.recompute()

    mesh_out_both = os.path.join(OUT_DIR, 'mesh_both')
    both_urdf_path = export_robot(mrobot, mesh_out_both)
    both_dae_names = sorted(
        os.path.basename(p) for p in glob.glob(os.path.join(mesh_out_both, 'meshes', '*.dae'))
    )
    check(
        f"Collision reuses Visual's .dae instead of writing a second file (found {both_dae_names})",
        both_dae_names == ['blob_link.dae'],
    )
    with open(both_urdf_path) as f:
        both_text = f.read()
    both_parsed = ET.fromstring(both_text)
    collision_mesh = both_parsed.find(".//link[@name='blob_link']/collision/geometry/mesh")
    check(
        'Collision <mesh> references the same file as Visual',
        collision_mesh is not None and collision_mesh.get('filename') == 'meshes/blob_link.dae',
    )
    mlink.Collision = None
    mesh_doc.recompute()

    # --- Mesh re-origin: with a Link.Origin (LCS) set, the exported .dae's
    # own (0,0,0) should be that LCS's point, not the shape's native local
    # frame - and the <visual origin> should reflect the LCS relative to the
    # link frame instead of the shape's own placement. ---
    lcs_marker = mesh_doc.addObject('Part::Box', 'BlobOrigin')
    lcs_marker.Length = lcs_marker.Width = lcs_marker.Height = 1
    lcs_offset_mm = fc.Vector(10, 20, 30)
    lcs_marker.Placement = fc.Placement(lcs_offset_mm, fc.Rotation())
    mesh_doc.recompute()
    mlink.Origin = lcs_marker
    mesh_doc.recompute()

    mesh_out_origin = os.path.join(OUT_DIR, 'mesh_with_origin')
    origin_urdf_path = export_robot(mrobot, mesh_out_origin)
    origin_dae_files = glob.glob(os.path.join(mesh_out_origin, 'meshes', '*.dae'))
    check(
        f'mesh-with-Origin export wrote exactly one .dae file (found {origin_dae_files})',
        len(origin_dae_files) == 1,
    )

    def _dae_vertices_m(path):
        root = ET.parse(path).getroot()
        floats = [float(v) for v in root.find('.//{*}float_array').text.split()]
        return [tuple(floats[i:i + 3]) for i in range(0, len(floats), 3)]

    if dae_files and origin_dae_files:
        no_origin_vertices = _dae_vertices_m(dae_files[0])
        with_origin_vertices = _dae_vertices_m(origin_dae_files[0])
        check(
            'Origin-relative .dae has the same vertex count as the no-Origin export',
            len(no_origin_vertices) == len(with_origin_vertices),
        )
        expected_shift_m = (-0.010, -0.020, -0.030)  # -lcs_offset_mm, mm -> m
        deltas_match = all(
            all(abs((a - b) - shift) < 1e-9 for a, b, shift in zip(v_with, v_no, expected_shift_m))
            for v_with, v_no in zip(with_origin_vertices, no_origin_vertices)
        )
        check(
            f'.dae vertices are shifted by -Origin ({expected_shift_m} m) vs. the no-Origin export',
            deltas_match,
        )

    with open(origin_urdf_path) as f:
        origin_text = f.read()
    origin_parsed = ET.fromstring(origin_text)
    visual_origin = origin_parsed.find(".//link[@name='blob_link']/visual/origin")
    vxyz = tuple(float(v) for v in visual_origin.get('xyz').split())
    check(
        f'<visual origin> reflects the LCS placement relative to the link frame (got {vxyz})',
        all(abs(a - b) < 1e-9 for a, b in zip(vxyz, (0.010, 0.020, 0.030))),
    )

    fc.closeDocument(doc.Name)
    fc.closeDocument(export_doc.Name)
    fc.closeDocument(mesh_doc.Name)

except Exception:
    results.append('EXCEPTION:')
    results.append(traceback.format_exc())
    failed = True

results.append('\nRESULT: ' + ('FAILED' if failed else 'ALL PASSED'))
with open(RESULT_FILE, 'w') as f:
    f.write('\n'.join(results) + '\n')
