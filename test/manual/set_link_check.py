"""Headless smoke test for the "Set Link" command.

Needs real `FreeCAD` (`App::DocumentObjectGroupPython`, `App::PropertyXLink`)
— not reachable from plain `pytest`. Run this with FreeCAD's own interpreter
(no GUI needed):

    freecad.cmd test/manual/set_link_check.py     # FreeCAD via snap
    FreeCADCmd test/manual/set_link_check.py       # FreeCAD another way

Then read `test/manual/set_link_check_result.txt` (written next to this
script) for the outcome — see the README in this directory for why: some
FreeCAD launchers (notably the snap's `freecad.cmd` wrapper) don't reliably
forward this script's stdout/exit code to the calling shell, so results are
written to a file instead.

Note (snap installs only): FreeCAD's snap confinement can only see paths
under $HOME (plus a few standard system dirs) — running this script from a
path outside $HOME (e.g. under /tmp) fails silently. Run it from a checkout
under $HOME, or copy it there first.
"""
import os
import traceback

RESULT_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), 'set_link_check_result.txt',
)
results: list[str] = []
failed = False


def check(label: str, condition: bool) -> None:
    global failed
    results.append(f'{"OK  " if condition else "FAIL"} {label}')
    failed = failed or not condition


try:
    import FreeCAD as fc
    import FreeCADGui as fcgui

    # cmd_set_link.py (like every commands/cmd_*.py in this workbench) calls
    # fcgui.addCommand(...) as a module-level side effect, which requires a
    # real GUI session (init_gui.py only ever imports commands/ modules once
    # the GUI is up - see CLAUDE.md's "Two-file GUI bootstrap" section).
    # Headless `freecad.cmd`/`FreeCADCmd` sessions have a stub FreeCADGui
    # module with no `addCommand` at all (verified empirically:
    # `fc.GuiUp == 0` and `hasattr(FreeCADGui, 'addCommand') == False` here),
    # so importing this module in this headless script would otherwise raise
    # AttributeError before we ever reach `set_link` - stub it out for this
    # test process only, purely so the module-level `fcgui.addCommand(...)`
    # call becomes a no-op; nothing about the command's actual logic under
    # test is touched.
    if not hasattr(fcgui, 'addCommand'):
        fcgui.addCommand = lambda *args, **kwargs: None

    from freecad.freecad2urdf.commands.cmd_set_link import set_link
    from freecad.freecad2urdf.objects.robot import make_robot

    doc = fc.newDocument('SetLinkTest')

    # --- 1. Object model setup ------------------------------------------
    robot = make_robot(doc, 'MyRobot')
    link = robot.Proxy.get_root_link(robot)

    # Stand-in "assembly part": any plain FreeCAD object with a Label works,
    # since set_link() only reads part.Label and assigns part itself as
    # Visual/Collision - it doesn't care what TypeId part is.
    part = doc.addObject('Part::Box', 'SomePart')
    part.Label = 'MyPart'
    doc.recompute()

    check('robot/link fixture built', robot is not None and link is not None)

    # --- 2. set_link() ----------------------------------------------------
    set_link(link, part)
    doc.recompute()

    check('link.Label == "MyPart"', link.Label == 'MyPart')
    check('link.Label2 == "MyPart"', link.Label2 == 'MyPart')
    check('link.LinkName == "MyPart"', link.LinkName == 'MyPart')
    check('link.Visual == part', link.Visual == part)
    check('link.Collision == part', link.Collision == part)

    # --- 3. Re-running with a differently-labeled part overwrites everything
    other_part = doc.addObject('Part::Box', 'OtherPart')
    other_part.Label = 'OtherLabel'
    doc.recompute()

    set_link(link, other_part)
    doc.recompute()

    check('re-run: link.Label == "OtherLabel"', link.Label == 'OtherLabel')
    check('re-run: link.Label2 == "OtherLabel"', link.Label2 == 'OtherLabel')
    check('re-run: link.LinkName == "OtherLabel"', link.LinkName == 'OtherLabel')
    check('re-run: link.Visual == other_part', link.Visual == other_part)
    check('re-run: link.Collision == other_part', link.Collision == other_part)

    # --- 4. Cleanup -------------------------------------------------------
    fc.closeDocument(doc.Name)

except Exception:
    results.append('EXCEPTION:')
    results.append(traceback.format_exc())
    failed = True

results.append('\nRESULT: ' + ('FAILED' if failed else 'ALL PASSED'))
with open(RESULT_FILE, 'w') as f:
    f.write('\n'.join(results) + '\n')
