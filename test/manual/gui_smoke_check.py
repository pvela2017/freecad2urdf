"""GUI-mode smoke test: workbench/command registration, ViewProviders, and a
save/reload round-trip (checks that the nested Robot/Link/Joint Group
containment - the kinematic tree itself, e.g. which Link a Joint's child is
nested under - survives serialization).

Run with FreeCAD's GUI (a real display, or headless via Qt's offscreen
platform plugin — no X server needed):

    QT_QPA_PLATFORM=offscreen freecad test/manual/gui_smoke_check.py

Then read `test/manual/gui_smoke_check_result.txt` (written next to this
script) for the outcome — see this directory's README for why results are
written to a file instead of printed. This script force-exits at the end
(`os._exit`) so it doesn't hang waiting on FreeCAD's GUI event loop.

Note (snap installs only): run from a path under $HOME — see smoke_check.py.
"""
import os
import traceback

RESULT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'gui_smoke_check_result.txt')
results: list[str] = []
failed = False


def check(label: str, condition: bool) -> None:
    global failed
    results.append(f'{"OK  " if condition else "FAIL"} {label}')
    failed = failed or not condition


try:
    import FreeCAD as fc
    import FreeCADGui as fcgui

    import freecad.freecad2urdf.init_gui  # noqa: F401  (side effect: registers workbench + commands)

    workbenches = fcgui.listWorkbenches()
    check('workbench registered', 'Freecad2UrdfWorkbench' in workbenches)

    commands = fcgui.listCommands()
    for cmd in (
        'Freecad2Urdf_NewRobot', 'Freecad2Urdf_NewJoint',
        'Freecad2Urdf_SetJointOrigin',
        'Freecad2Urdf_CollisionBox', 'Freecad2Urdf_CollisionCylinder',
        'Freecad2Urdf_CollisionSphere',
        'Freecad2Urdf_SetMaterial', 'Freecad2Urdf_CalculateInertia', 'Freecad2Urdf_ExportUrdf',
    ):
        check(f'command {cmd} registered', cmd in commands)

    fcgui.activateWorkbench('Freecad2UrdfWorkbench')
    check('workbench activates', fcgui.activeWorkbench().name() == 'Freecad2UrdfWorkbench')

    from freecad.freecad2urdf.objects.joint import make_joint
    from freecad.freecad2urdf.objects.robot import make_robot

    doc = fc.newDocument('GuiSmokeTest')
    robot = make_robot(doc, 'R', base_link_name='L')
    link = robot.Proxy.get_root_link(robot)
    joint = make_joint(doc, link, joint_type='revolute', name='J', child_name='L2')
    other = joint.Proxy.get_child(joint)
    doc.recompute()

    check('robot/link/joint have ViewObjects', all(
        obj.ViewObject is not None for obj in (robot, link, joint)
    ))
    check('view provider icons resolve to real files', all(
        os.path.isfile(obj.ViewObject.Proxy.getIcon()) for obj in (robot, link, joint)
    ))

    save_path = os.path.join(os.path.dirname(RESULT_FILE), 'GuiSmokeTest.FCStd')
    doc.saveAs(save_path)
    fc.closeDocument(doc.Name)
    reloaded = fc.openDocument(save_path)
    r2, l2, j2 = reloaded.getObject('R'), reloaded.getObject('L'), reloaded.getObject('J')
    check('objects reload with a Proxy', all(o.Proxy is not None for o in (r2, l2, j2)))
    check(
        'Joint parent/child survive save+reload',
        j2.Proxy.get_parent_link(j2).Name == 'L' and j2.Proxy.get_child(j2).Name == 'L2',
    )
    fc.closeDocument(reloaded.Name)
    os.remove(save_path)

except Exception:
    results.append('EXCEPTION:')
    results.append(traceback.format_exc())
    failed = True

results.append('\nRESULT: ' + ('FAILED' if failed else 'ALL PASSED'))
with open(RESULT_FILE, 'w') as f:
    f.write('\n'.join(results) + '\n')
os._exit(0)
