"""Headless smoke test for the "Set Joint Origin" command.

Needs real `FreeCAD` (`App::FeaturePython`, `App::PropertyXLinkSub`,
`getGlobalPlacement`/`InListRecursive`) and, for the happy-path checks,
FreeCAD's own Assembly-workbench `UtilsAssembly` module — none of this is
reachable from plain `pytest`. Run this with FreeCAD's own interpreter (no
GUI needed):

    freecad.cmd test/manual/set_joint_origin_check.py     # FreeCAD via snap
    FreeCADCmd test/manual/set_joint_origin_check.py       # FreeCAD another way

Then read `test/manual/set_joint_origin_check_result.txt` (written next to
this script) for the outcome — see the README in this directory for why:
some FreeCAD launchers (notably the snap's `freecad.cmd` wrapper) don't
reliably forward this script's stdout/exit code to the calling shell, so
results are written to a file instead.

Note (snap installs only): FreeCAD's snap confinement can only see paths
under $HOME (plus a few standard system dirs) — running this script from a
path outside $HOME (e.g. under /tmp) fails silently. Run it from a checkout
under $HOME, or copy it there first.
"""
import os
import traceback

RESULT_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), 'set_joint_origin_check_result.txt',
)
results: list[str] = []
failed = False


def check(label: str, condition: bool) -> None:
    global failed
    results.append(f'{"OK  " if condition else "FAIL"} {label}')
    failed = failed or not condition


def placements_close(p1, p2, tol: float = 1e-9) -> bool:
    """Elementwise Base/Rotation-quaternion comparison (fc.Placement has no reliable `==`)."""
    if hasattr(p1, 'isSame'):
        return p1.isSame(p2, tol)
    base_close = all(abs(a - b) < tol for a, b in zip(tuple(p1.Base), tuple(p2.Base)))
    quat_close = all(abs(a - b) < tol for a, b in zip(p1.Rotation.Q, p2.Rotation.Q))
    return base_close and quat_close


try:
    import FreeCAD as fc
    import FreeCADGui as fcgui

    # cmd_set_joint_origin.py (like every commands/cmd_*.py in this workbench)
    # calls fcgui.addCommand(...) as a module-level side effect, which
    # requires a real GUI session (init_gui.py only ever imports commands/
    # modules once the GUI is up - see CLAUDE.md's "Two-file GUI bootstrap"
    # section). Headless `freecad.cmd`/`FreeCADCmd` sessions have a stub
    # FreeCADGui module with no `addCommand` at all (verified empirically:
    # `fc.GuiUp == 0` and `hasattr(FreeCADGui, 'addCommand') == False` here),
    # so importing this module in this headless script would otherwise raise
    # AttributeError before we ever reach `is_assembly_joint`/
    # `set_joint_origin` - stub it out for this test process only, purely so
    # the module-level `fcgui.addCommand(...)` call becomes a no-op; nothing
    # about the command's actual logic under test is touched.
    if not hasattr(fcgui, 'addCommand'):
        fcgui.addCommand = lambda *args, **kwargs: None

    from freecad.freecad2urdf.commands.cmd_set_joint_origin import (
        is_assembly_joint,
        set_joint_origin,
    )
    from freecad.freecad2urdf.objects.joint import make_joint
    from freecad.freecad2urdf.objects.robot import make_robot

    doc = fc.newDocument('SetJointOriginTest')

    # --- 1. Object model setup ------------------------------------------
    robot = make_robot(doc, 'MyRobot')
    base = robot.Proxy.get_root_link(robot)
    # Non-identity, so the "parent placement looks unset" warning does NOT
    # fire in the happy-path scenario below.
    base.Placement = fc.Placement(fc.Vector(5, 0, 0), fc.Rotation())

    joint1 = make_joint(doc, base, joint_type='revolute', name='shoulder')
    arm = joint1.Proxy.get_child(joint1)
    arm.Label = 'arm_link'

    box1 = doc.addObject('Part::Box', 'ArmBox')
    box1.Length = box1.Width = box1.Height = 10
    doc.recompute()
    arm.Visual = box1
    arm.Collision = box1

    check('robot/link/joint fixture built', robot is not None and joint1 is not None)
    check(
        'joint1.Proxy.get_parent_link(joint1) == base',
        joint1.Proxy.get_parent_link(joint1) == base,
    )
    check('joint1.Proxy.get_child(joint1) == arm', joint1.Proxy.get_child(joint1) == arm)

    # --- 1b. JointName property (default + fallback, wired into _build_joint()) -
    from freecad.freecad2urdf.export.urdf_exporter import _build_joint
    from freecad.freecad2urdf.utils.naming import urdf_safe_name

    check('freshly created joint1 has an empty JointName by default', joint1.JointName == '')

    urdf_joint_default = _build_joint(joint1)
    check(
        '_build_joint() falls back to Label when JointName is empty',
        urdf_joint_default.name == urdf_safe_name(joint1.Label),
    )

    joint1.JointName = 'custom_shoulder_joint'
    urdf_joint_named = _build_joint(joint1)
    check(
        '_build_joint() uses JointName over Label once JointName is set',
        urdf_joint_named.name == 'custom_shoulder_joint',
    )

    # Mimic joint reference: a second Joint (mimicking joint1) should report
    # joint1's JointName ("custom_shoulder_joint", set just above) as its
    # <mimic joint="...">, not joint1's Label.
    joint2 = make_joint(doc, arm, joint_type='continuous', name='elbow', child_name='forearm_link')
    joint2.MimicJoint = joint1
    doc.recompute()

    urdf_joint2 = _build_joint(joint2)
    check(
        "_build_joint() uses the mimicked joint's JointName for mimic_joint when it is set",
        urdf_joint2.mimic_joint == 'custom_shoulder_joint',
    )

    # ... and falls back to the mimicked joint's Label when its own JointName
    # is empty (joint2 itself never has JointName set).
    joint3 = make_joint(
        doc, joint2.Proxy.get_child(joint2), joint_type='continuous',
        name='wrist', child_name='hand_link',
    )
    joint3.MimicJoint = joint2
    doc.recompute()

    urdf_joint3 = _build_joint(joint3)
    check(
        "_build_joint() falls back to the mimicked joint's Label for mimic_joint when its "
        "JointName is empty",
        urdf_joint3.mimic_joint == urdf_safe_name(joint2.Label),
    )

    def make_fake_assembly_joint(name: str):
        """Build a plain App::FeaturePython with the property shape of a
        native Assembly-workbench joint (see JointObject.py createProperties/
        addReference1Property/addReference2Property), but no Proxy class -
        is_assembly_joint()/set_joint_origin() only read these properties.
        """
        obj = doc.addObject('App::FeaturePython', name)
        obj.addProperty('App::PropertyEnumeration', 'JointType', 'Joint', 'Joint type')
        obj.JointType = ['Fixed', 'Revolute']
        obj.JointType = 'Fixed'
        obj.addProperty('App::PropertyXLinkSub', 'Reference1', 'Joint Connector 1', 'Ref 1')
        obj.addProperty('App::PropertyPlacement', 'Placement1', 'Joint Connector 1', 'Placement 1')
        obj.addProperty('App::PropertyXLinkSub', 'Reference2', 'Joint Connector 2', 'Ref 2')
        obj.addProperty('App::PropertyPlacement', 'Placement2', 'Joint Connector 2', 'Placement 2')
        return obj

    # --- 2. is_assembly_joint() -----------------------------------------
    fake_asm_probe = make_fake_assembly_joint('FakeAsmProbe')
    doc.recompute()
    check(
        'is_assembly_joint() True for a well-formed fake Assembly joint',
        is_assembly_joint(fake_asm_probe),
    )
    check('is_assembly_joint() False for our own Joint object', not is_assembly_joint(joint1))
    check('is_assembly_joint() False for a plain Part::Box', not is_assembly_joint(box1))

    # --- 3. Guard-error path (must pass regardless of UtilsAssembly) ----
    fake_asm_incomplete = make_fake_assembly_joint('FakeAsmIncomplete')
    fake_asm_incomplete.Reference1 = (box1, [''])
    fake_asm_incomplete.Placement1 = fc.Placement(fc.Vector(1, 1, 1), fc.Rotation())
    # Reference2/Placement2 deliberately left unset (Reference2 defaults to
    # None, which is what set_joint_origin()'s precondition check keys off).
    doc.recompute()

    origin_before = fc.Placement(joint1.Origin)
    raised_value_error = False
    try:
        set_joint_origin(joint1, fake_asm_incomplete)
    except ValueError:
        raised_value_error = True
    check(
        'set_joint_origin() raises ValueError when assembly joint is missing Reference2/Placement2',
        raised_value_error,
    )
    check(
        'robot_joint.Origin unchanged after the guarded ValueError',
        placements_close(joint1.Origin, origin_before),
    )

    # --- 4./5. Happy path + warn-but-proceed paths (need UtilsAssembly) -
    try:
        import UtilsAssembly
        utils_assembly_available = True
    except ImportError:
        utils_assembly_available = False
        results.append(
            'INFO: UtilsAssembly not importable in this FreeCAD session - skipping '
            'happy-path/warn-but-proceed checks (guard-error-path and is_assembly_joint() '
            'checks above still ran and are authoritative).',
        )

    if utils_assembly_available:
        fake_asm_happy = make_fake_assembly_joint('FakeAsmHappy')
        fake_asm_happy.Reference1 = (box1, [''])
        fake_asm_happy.Placement1 = fc.Placement()
        fake_asm_happy.Reference2 = (box1, [''])
        placement2 = fc.Placement(fc.Vector(2, 3, 4), fc.Rotation(fc.Vector(0, 0, 1), 30))
        fake_asm_happy.Placement2 = placement2
        doc.recompute()

        raised = False
        try:
            set_joint_origin(joint1, fake_asm_happy)
        except Exception as exc:  # noqa: BLE001 - want to report any failure, not just ValueError
            raised = True
            results.append(f'INFO: happy-path set_joint_origin() raised {exc!r}')
        check('happy path: set_joint_origin() does not raise', not raised)

        if not raised:
            expected_global_jcs2 = UtilsAssembly.getJcsGlobalPlc(
                fake_asm_happy.Placement2, fake_asm_happy.Reference2,
            )
            expected_origin = base.Placement.inverse().multiply(expected_global_jcs2)
            check(
                'happy path: joint1.Origin matches parent_link.Placement^-1 * getJcsGlobalPlc(...)',
                placements_close(joint1.Origin, expected_origin),
            )
            check(
                "happy path: child link's Placement refreshed by resolve_link_placements()",
                placements_close(arm.Placement, base.Placement.multiply(joint1.Origin)),
            )
            check(
                'happy path: robot_joint Label2/JointName synced from assembly_joint.Label',
                joint1.Label2 == joint1.JointName == fake_asm_happy.Label,
            )
            # Label is synced best-effort only: FreeCAD enforces document-wide
            # Label uniqueness, and fake_asm_happy is itself still present in
            # this document under that exact Label at copy time, so FreeCAD
            # auto-suffixes joint1.Label (e.g. "FakeAsmHappy" -> "FakeAsmHappy001")
            # rather than raise. Exact equality is not guaranteed here.
            check(
                'happy path: robot_joint.Label best-effort synced from assembly_joint.Label '
                '(may be auto-suffixed by FreeCAD Label-uniqueness enforcement)',
                joint1.Label.startswith(fake_asm_happy.Label),
            )

        # --- 5a. warn-but-proceed: Reference2 doesn't match child link's
        # Visual/Collision/Origin (an unrelated box never assigned to `arm`).
        unrelated_box = doc.addObject('Part::Box', 'UnrelatedBox')
        unrelated_box.Length = unrelated_box.Width = unrelated_box.Height = 3
        doc.recompute()

        fake_asm_mismatch = make_fake_assembly_joint('FakeAsmMismatch')
        fake_asm_mismatch.Reference1 = (box1, [''])
        fake_asm_mismatch.Placement1 = fc.Placement()
        fake_asm_mismatch.Reference2 = (unrelated_box, [''])
        fake_asm_mismatch.Placement2 = fc.Placement(fc.Vector(9, 9, 9), fc.Rotation())
        doc.recompute()

        raised_mismatch = False
        try:
            set_joint_origin(joint1, fake_asm_mismatch)
        except Exception:  # noqa: BLE001
            raised_mismatch = True
        check(
            'warn-but-proceed: mismatched Reference2 does not raise (only warns)',
            not raised_mismatch,
        )

        # --- 5c. positive check: reverse-direction containment match. Here
        # `arm.Visual` is set to a *container* (a Part::Compound) and
        # `Reference2` points at a leaf feature nested inside that container
        # - the structure native Assembly-workbench joints commonly
        # reference (per JointObject.py's setJointConnectors()). This is the
        # opposite containment direction from 5a/the original heuristic (a
        # container Reference2 with a leaf Visual/Collision) and must NOT
        # spuriously warn "doesn't appear to match".
        leaf_box = doc.addObject('Part::Box', 'LeafBox')
        leaf_box.Length = leaf_box.Width = leaf_box.Height = 2
        visual_compound = doc.addObject('Part::Compound', 'VisualCompound')
        visual_compound.Links = [leaf_box]
        doc.recompute()

        saved_visual = arm.Visual
        arm.Visual = visual_compound
        doc.recompute()

        check(
            'reverse-direction fixture: leaf_box is nested inside visual_compound '
            '(InListRecursive)',
            visual_compound in leaf_box.InListRecursive,
        )

        fake_asm_reverse_match = make_fake_assembly_joint('FakeAsmReverseMatch')
        fake_asm_reverse_match.Reference1 = (box1, [''])
        fake_asm_reverse_match.Placement1 = fc.Placement()
        fake_asm_reverse_match.Reference2 = (leaf_box, [''])
        fake_asm_reverse_match.Placement2 = fc.Placement(fc.Vector(1, 2, 3), fc.Rotation())
        doc.recompute()

        captured_warnings: list[str] = []
        original_print_warning = fc.Console.PrintWarning
        fc.Console.PrintWarning = lambda msg: captured_warnings.append(msg)
        try:
            set_joint_origin(joint1, fake_asm_reverse_match)
        except Exception as exc:  # noqa: BLE001
            results.append(f'INFO: reverse-direction-match set_joint_origin() raised {exc!r}')
        finally:
            fc.Console.PrintWarning = original_print_warning

        check(
            'reverse-direction match: Visual container containing Reference2\'s leaf does '
            'NOT trigger the "doesn\'t appear to match" warning',
            not any('doesn\'t appear to match' in w for w in captured_warnings),
        )

        arm.Visual = saved_visual
        doc.recompute()

        # --- 5b. warn-but-proceed: parent link's Placement is still identity.
        saved_base_placement = fc.Placement(base.Placement)
        base.Placement = fc.Placement()
        doc.recompute()

        raised_identity = False
        try:
            set_joint_origin(joint1, fake_asm_happy)
        except Exception:  # noqa: BLE001
            raised_identity = True
        check(
            'warn-but-proceed: identity parent-link Placement does not raise (only warns)',
            not raised_identity,
        )
        base.Placement = saved_base_placement
    else:
        results.append(
            'INFO: warn-but-proceed checks (5a mismatched Reference2, 5b identity parent '
            'Placement) skipped - both require UtilsAssembly, see above.',
        )

    # --- 6. Cleanup -------------------------------------------------------
    fc.closeDocument(doc.Name)

except Exception:
    results.append('EXCEPTION:')
    results.append(traceback.format_exc())
    failed = True

results.append('\nRESULT: ' + ('FAILED' if failed else 'ALL PASSED'))
with open(RESULT_FILE, 'w') as f:
    f.write('\n'.join(results) + '\n')
