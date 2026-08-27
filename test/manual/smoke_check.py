"""Headless smoke test for the Robot/Link/Joint object model and forward kinematics.

These checks need real `FreeCAD`/`Part` modules, which plain `pytest` doesn't
have — run this with FreeCAD's own interpreter instead (no GUI needed):

    freecad.cmd test/manual/smoke_check.py       # FreeCAD installed via snap
    FreeCADCmd test/manual/smoke_check.py         # FreeCAD installed another way

Then read `test/manual/smoke_check_result.txt` (written next to this script)
for the outcome — see the README in this directory for why: some FreeCAD
launchers (notably the snap's `freecad.cmd` wrapper) don't reliably forward
this script's stdout/exit code to the calling shell, so results are written
to a file instead, which is unaffected by that.

Note (snap installs only): FreeCAD's snap confinement can only see paths
under $HOME (plus a few standard system dirs) — running this script from a
path outside $HOME (e.g. under /tmp) fails silently. Run it from a checkout
under $HOME, or copy it there first.
"""
import math
import os
import shutil
import traceback
import types
from xml.etree import ElementTree as ET

RESULT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'smoke_check_result.txt')
results: list[str] = []
failed = False


def check(label: str, condition: bool) -> None:
    global failed
    results.append(f'{"OK  " if condition else "FAIL"} {label}')
    failed = failed or not condition


try:
    import FreeCAD as fc

    from freecad.freecad2urdf.export.urdf_exporter import export_robot
    from freecad.freecad2urdf.objects.joint import make_joint
    from freecad.freecad2urdf.objects.robot import make_robot
    from freecad.freecad2urdf.utils.fc_utils import is_joint, is_link, is_robot
    from freecad.freecad2urdf.utils.placement_utils import resolve_link_placements

    doc = fc.newDocument('SmokeTest')

    robot = make_robot(doc, 'MyRobot')
    check('robot created', robot is not None)
    check('is_robot(robot)', is_robot(robot))
    check('robot has Group', hasattr(robot, 'Group'))
    check(
        'robot is a native group type (tree-view nesting works without a '
        'view-provider extension)',
        robot.TypeId == 'App::DocumentObjectGroupPython',
    )

    # make_robot() already creates the base_link and nests it in Group.
    base = robot.Proxy.get_root_link(robot)
    check('base.getParentGroup() == robot (nested in tree view)', base.getParentGroup() == robot)
    check('is_link(base)', is_link(base))
    check(
        'robot.get_links() == [base] (only the base_link so far)',
        robot.Proxy.get_links(robot) == [base],
    )
    check('base.Proxy.get_robot(base) == robot', base.Proxy.get_robot(base) == robot)

    base.Placement = fc.Placement(fc.Vector(0, 0, 0), fc.Rotation())

    # Joints/child links are created atomically together now - there's no
    # standalone make_link() + robot.addObject() flow for a non-root link.
    joint = make_joint(doc, base, joint_type='revolute', name='shoulder')
    arm = joint.Proxy.get_child(joint)
    arm.Label = 'arm_link'
    check('is_joint(joint)', is_joint(joint))
    check('joint.JointType == revolute', joint.JointType == 'revolute')
    check('joint.Proxy.get_parent_link(joint) == base', joint.Proxy.get_parent_link(joint) == base)
    check('joint.Proxy.get_child(joint) == arm', joint.Proxy.get_child(joint) == arm)
    check(
        'joint.getParentGroup() == base (nested under its parent link)',
        joint.getParentGroup() == base,
    )
    check('arm.getParentGroup() == joint (nested under its joint)', arm.getParentGroup() == joint)

    box = doc.addObject('Part::Box', 'Box')
    box.Length = box.Width = box.Height = 10
    arm.Visual = box
    arm.Collision = box
    doc.recompute()
    check('arm.Visual == box', arm.Visual == box)

    joint.Origin = fc.Placement(fc.Vector(1, 0, 0), fc.Rotation())

    root = robot.Proxy.get_root_link(robot)
    check('root link is base', root == base)

    tree = robot.Proxy.build_kinematic_tree(robot)
    check('tree[base] == [arm]', tree[base] == [arm])
    check('robot.get_links() == [base, arm]', robot.Proxy.get_links(robot) == [base, arm])

    resolve_link_placements(robot)
    check(
        'arm.Placement.Base == (1,0,0) after forward kinematics',
        tuple(arm.Placement.Base) == (1.0, 0.0, 0.0),
    )

    # There is no longer any way to point a freshly-made joint at an
    # *existing* Link via make_joint()/make_link() (every joint gets a
    # brand-new child atomically) - the old "make_joint(doc, arm, base, ...)"
    # misuse simply can't happen through the factory functions any more.
    #
    # A *real* reachable cycle can't be built through raw addObject()/Group
    # manipulation either, verified empirically: FreeCAD enforces exclusive
    # single-parent Group membership document-wide (an object is evicted
    # from its current Group the instant it's added to another one, and
    # direct `obj.Group = [...]` assignment raises outright rather than
    # allowing dual membership). So re-wiring some joint's child back to an
    # *already-reachable* ancestor (e.g. `base`, as an earlier version of
    # this check tried) always evicts that ancestor from its real parent
    # first - which breaks the very path that made it reachable, so the
    # walk from the root never encounters the "cycle" at all; it just hits
    # a childless joint (or, if the evicted ancestor is the root itself,
    # `robot.Group` goes empty and every later check in this script never
    # runs). What onChanged()'s reactive shape-rule validation in
    # robot.py/link.py/joint.py actually guards against is a corrupted
    # in-memory state (e.g. a future bug, or a hand-edited saved document)
    # where a Joint's `get_child()` no longer reflects sane containment -
    # simulate that directly by monkeypatching one joint's `get_child()` to
    # report an already-visited ancestor as its child, without touching any
    # real Group containment (so the rest of the tree is untouched and
    # cleanup is just deleting the joint again).
    cycle_joint = make_joint(doc, arm, joint_type='fixed', name='bad_cycle')

    def _fake_get_child(self, obj):
        return base

    cycle_joint.Proxy.get_child = types.MethodType(_fake_get_child, cycle_joint.Proxy)
    try:
        robot.Proxy.get_links(robot)
        check('cycle detection raises ValueError', False)
    except ValueError:
        check('cycle detection raises ValueError', True)
    finally:
        # Drop the instance override, restoring the real Group-based lookup.
        del cycle_joint.Proxy.get_child
        real_child = cycle_joint.Proxy.get_child(cycle_joint)
        doc.removeObject(cycle_joint.Name)
        doc.removeObject(real_child.Name)

    check(
        'robot.get_links() == [base, arm] after cycle-check cleanup',
        robot.Proxy.get_links(robot) == [base, arm],
    )

    # Origin -> Placement sync: assigning Link.Origin is documented as a
    # one-shot "picking aid" that copies the assigned object's global
    # placement into Link.Placement (not kept live in sync, and clearing
    # Origin must NOT reset Placement). Use `base` since its Placement is
    # authoritative (root link) rather than clobbered by
    # resolve_link_placements() later in this script.
    origin_marker_1 = doc.addObject('Part::Box', 'OriginMarker1')
    origin_marker_1.Placement = fc.Placement(
        fc.Vector(2, 3, 4), fc.Rotation(fc.Vector(0, 0, 1), 30),
    )
    doc.recompute()
    base.Origin = origin_marker_1
    doc.recompute()
    check(
        'assigning Origin copies its placement into Placement (position)',
        base.Placement.Base == origin_marker_1.Placement.Base,
    )
    check(
        'assigning Origin copies its placement into Placement (rotation)',
        base.Placement.Rotation.isSame(origin_marker_1.Placement.Rotation, 1e-9),
    )

    origin_marker_2 = doc.addObject('Part::Box', 'OriginMarker2')
    origin_marker_2.Placement = fc.Placement(
        fc.Vector(-5, 1, 7), fc.Rotation(fc.Vector(1, 0, 0), 60),
    )
    doc.recompute()
    base.Origin = origin_marker_2
    doc.recompute()
    check(
        'reassigning Origin to a different marker updates Placement again '
        '(position)',
        base.Placement.Base == origin_marker_2.Placement.Base,
    )
    check(
        'reassigning Origin to a different marker updates Placement again '
        '(rotation)',
        base.Placement.Rotation.isSame(origin_marker_2.Placement.Rotation, 1e-9),
    )

    placement_before_clear = base.Placement
    base.Origin = None
    doc.recompute()
    check(
        'clearing Origin does NOT reset Placement',
        base.Placement.Base == placement_before_clear.Base
        and base.Placement.Rotation.isSame(placement_before_clear.Rotation, 1e-9),
    )

    # base.Origin is already None at this point (cleared above), so there's
    # no dangling reference to clean up before removing the marker objects.
    doc.removeObject(origin_marker_1.Name)
    doc.removeObject(origin_marker_2.Name)
    base.Placement = fc.Placement(fc.Vector(0, 0, 0), fc.Rotation())

    # Mimic joint export: FreeCAD Joint.MimicJoint/Multiplier/Offset must
    # come through as UrdfJoint.mimic_joint/multiplier/offset, with Offset
    # converted from FreeCAD-native degrees (revolute) to URDF-native
    # radians. A third link/joint (arm -> wrist) keeps the kinematic tree a
    # single chain (base -> arm -> wrist) instead of giving arm two parents.
    mimic_joint = make_joint(doc, arm, joint_type='revolute', name='wrist_mimic')
    wrist = mimic_joint.Proxy.get_child(mimic_joint)
    wrist.Label = 'wrist_link'
    mimic_joint.MimicJoint = joint  # mimics the "shoulder" joint created above
    mimic_joint.Multiplier = 2.0
    mimic_joint.Offset = 15.0  # degrees (revolute) - converted to radians on export

    resolve_link_placements(robot)

    mimic_out = os.path.join(os.path.dirname(RESULT_FILE), '_smoke_check_mimic_out')
    try:
        mimic_urdf_path = export_robot(robot, mimic_out)
        urdf_root = ET.parse(mimic_urdf_path).getroot()

        mimic_joint_el = urdf_root.find(".//joint[@name='wrist_mimic']")
        check('exported wrist_mimic <joint> found', mimic_joint_el is not None)
        mimic_el = mimic_joint_el.find('mimic') if mimic_joint_el is not None else None
        check('wrist_mimic has a <mimic> child', mimic_el is not None)
        if mimic_el is not None:
            check(
                'mimic joint attribute references the sanitized "shoulder" name',
                mimic_el.get('joint') == 'shoulder',
            )
            check(
                f'mimic multiplier == 2.0 (got {mimic_el.get("multiplier")})',
                abs(float(mimic_el.get('multiplier')) - 2.0) < 1e-9,
            )
            check(
                f'mimic offset == radians(15) (got {mimic_el.get("offset")})',
                abs(float(mimic_el.get('offset')) - math.radians(15.0)) < 1e-9,
            )

        shoulder_joint_el = urdf_root.find(".//joint[@name='shoulder']")
        check('exported shoulder <joint> found', shoulder_joint_el is not None)
        check(
            'non-mimicking shoulder joint has NO <mimic> child (regression)',
            shoulder_joint_el is not None and shoulder_joint_el.find('mimic') is None,
        )
    finally:
        if os.path.isdir(mimic_out):
            shutil.rmtree(mimic_out)

    # Regression: Visual/Collision/Origin must accept geometry from a
    # DIFFERENT document (e.g. a part linked into an assembly) - plain
    # App::PropertyLink (and, it turns out, App::PropertyLinkGlobal too)
    # rejects such "external" objects; these are App::PropertyXLink
    # specifically to allow it (see joint.py's docstring/comment for why
    # Joint.MimicJoint is correctly still a plain PropertyLink instead - it
    # always points at another Joint in the same document).
    # PropertyXLink additionally requires both documents to have been saved
    # to disk at least once before a cross-document assignment.
    external_doc = fc.newDocument('ExternalGeomTest')
    external_path = os.path.join(os.path.dirname(RESULT_FILE), '_ExternalGeomTest.FCStd')
    owner_path = os.path.join(os.path.dirname(RESULT_FILE), '_OwnerDocTest.FCStd')
    try:
        external_box = external_doc.addObject('Part::Box', 'ExternalBox')
        external_box.Length = external_box.Width = external_box.Height = 5
        external_doc.recompute()
        external_doc.saveAs(external_path)
        doc.saveAs(owner_path)
        try:
            base.Visual = external_box
            base.Collision = external_box
            base.Origin = external_box
            check('Link accepts a cross-document object for Visual/Collision/Origin', True)
        except Exception as exc:
            check(f'Link accepts a cross-document object (raised {exc!r})', False)
    finally:
        fc.closeDocument(external_doc.Name)
        for path in (external_path, owner_path):
            if os.path.isfile(path):
                os.remove(path)

    fc.closeDocument(doc.Name)

except Exception:
    results.append('EXCEPTION:')
    results.append(traceback.format_exc())
    failed = True

results.append('\nRESULT: ' + ('FAILED' if failed else 'ALL PASSED'))
with open(RESULT_FILE, 'w') as f:
    f.write('\n'.join(results) + '\n')
