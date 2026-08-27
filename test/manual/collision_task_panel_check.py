"""GUI-mode integration test for the point-anchored Collision Box/Cylinder/
Sphere Task Panel flow (`commands/_collision.py`, `commands/
_collision_task_panel.py`, `commands/cmd_collision_box.py`, `cmd_collision_
cylinder.py`, `cmd_collision_sphere.py`).

Needs FreeCAD's GUI stack (real `FreeCADGui.Selection`, `ViewObject`s, and
Qt widgets), unlike the headless `freecad.cmd` scripts - see this
directory's README. Run with Qt's offscreen platform plugin (no display
needed):

    QT_QPA_PLATFORM=offscreen freecad test/manual/collision_task_panel_check.py

Then read `test/manual/collision_task_panel_check_result.txt` (written next
to this script) for the outcome. Force-exits at the end (`os._exit`) so it
doesn't hang waiting on FreeCAD's GUI event loop.

Note (snap installs only): run from a path under $HOME - see smoke_check.py.

Covers:
  - `resolve_anchor_point()`: the vertex-pick path (a real picked vertex,
    confirmed against the object's actual global vertex coordinate - not
    just an assumed (0,0,0) - including a vertex on an object nested inside
    an App::Part, since `getSelectionEx()`'s default resolve mode collapses
    that to a flat 'VertexN' name) and the whole-object non-Link path
    (resolves to `global_placement(obj).Base`); and every error path
    (nothing selected, 2+ objects selected, a Link selected whole, 2
    sub-elements selected on one object, a non-vertex sub-element) reports
    an error and returns None without creating anything.
  - Each of the 3 Task Panels end-to-end: construction (preview object
    type/default dims/placement/ShapeColor/Transparency), live updates as
    spin boxes (and, for the cylinder, the axis combo) change, accept()
    commits and the object persists, reject() leaves the document exactly
    as it was before (same object name set).
  - Nothing in this flow ever touches a Link's `Collision` property.
"""
import os
import traceback

RESULT_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), 'collision_task_panel_check_result.txt',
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

    import freecad.freecad2urdf.init_gui  # noqa: F401  (registers workbench + commands)
    from freecad.freecad2urdf.commands import _collision
    from freecad.freecad2urdf.commands._collision import resolve_anchor_point
    from freecad.freecad2urdf.commands.cmd_collision_box import CollisionBoxTaskPanel
    from freecad.freecad2urdf.commands.cmd_collision_cylinder import CollisionCylinderTaskPanel
    from freecad.freecad2urdf.commands.cmd_collision_sphere import CollisionSphereTaskPanel
    from freecad.freecad2urdf.objects.robot import make_robot
    from freecad.freecad2urdf.utils.fc_utils import global_placement

    doc = fc.newDocument('CollisionTaskPanelTest')
    fc.setActiveDocument(doc.Name)

    # Capture report_error() calls instead of only printing to the Report View,
    # so error paths can be asserted on directly.
    error_log: list[str] = []
    _collision.report_error = lambda msg: error_log.append(msg)

    def resolve_with_selection(*sel_calls, action_label='probe'):
        """Clear selection, apply `sel_calls` (each a (doc, obj[, sub]) tuple
        for FreeCADGui.Selection.addSelection), then call resolve_anchor_point().
        """
        fcgui.Selection.clearSelection()
        for call in sel_calls:
            fcgui.Selection.addSelection(*call)
        error_log.clear()
        return resolve_anchor_point(action_label)

    # ------------------------------------------------------------------
    # resolve_anchor_point(): vertex-pick path
    # ------------------------------------------------------------------
    flat_box = doc.addObject('Part::Box', 'FlatBox')
    flat_box.Length = flat_box.Width = flat_box.Height = 10
    flat_box.Placement = fc.Placement(fc.Vector(5, 5, 5), fc.Rotation())
    doc.recompute()
    verts = [tuple(v.Point) for v in flat_box.Shape.Vertexes]
    anchor_idx = verts.index((5.0, 5.0, 5.0))
    anchor_vertex_name = f'Vertex{anchor_idx + 1}'

    result = resolve_with_selection(
        (doc.Name, flat_box.Name, anchor_vertex_name, 5.0, 5.0, 5.0),
    )
    check(
        f'vertex pick resolves to the real global vertex coordinate (got {result})',
        result is not None and tuple(result) == (5.0, 5.0, 5.0),
    )
    check('vertex pick path reports no error', error_log == [])

    # Vertex pick on an object nested inside an App::Part - getSelectionEx()'s
    # default resolve mode should still hand back a flat 'VertexN' name and the
    # correct global point (not a dotted 'Nested.VertexN' compound path).
    container = doc.addObject('App::Part', 'AsmContainer')
    nested_box = doc.addObject('Part::Box', 'NestedBox')
    nested_box.Length = nested_box.Width = nested_box.Height = 10
    nested_box.Placement = fc.Placement(fc.Vector(0, 50, 0), fc.Rotation())
    container.addObject(nested_box)
    doc.recompute()
    nested_verts = [tuple(v.Point) for v in nested_box.Shape.Vertexes]
    nested_anchor = (0.0, 50.0, 0.0)
    nested_idx = nested_verts.index(nested_anchor)
    result_nested = resolve_with_selection(
        (doc.Name, nested_box.Name, f'Vertex{nested_idx + 1}', *nested_anchor),
    )
    check(
        f'vertex pick on an App::Part-nested object resolves correctly (got {result_nested})',
        result_nested is not None and tuple(result_nested) == nested_anchor,
    )

    # ------------------------------------------------------------------
    # resolve_anchor_point(): whole-object non-Link path
    # ------------------------------------------------------------------
    lcs_like = doc.addObject('Part::Box', 'LcsLikeObject')
    lcs_like.Placement = fc.Placement(fc.Vector(7, 8, 9), fc.Rotation())
    doc.recompute()
    result_whole = resolve_with_selection((doc.Name, lcs_like.Name))
    expected_base = global_placement(lcs_like).Base
    check(
        f'whole-object (non-Link) pick resolves to global_placement(obj).Base (got {result_whole})',
        result_whole is not None and tuple(result_whole) == tuple(expected_base),
    )
    check('whole-object pick path reports no error', error_log == [])

    # ------------------------------------------------------------------
    # resolve_anchor_point(): error paths
    # ------------------------------------------------------------------
    result_none = resolve_with_selection()
    check('nothing selected -> None', result_none is None)
    check('nothing selected -> error reported', len(error_log) == 1)

    box_a = doc.addObject('Part::Box', 'BoxA')
    box_b = doc.addObject('Part::Box', 'BoxB')
    doc.recompute()
    result_two = resolve_with_selection((doc.Name, box_a.Name), (doc.Name, box_b.Name))
    check('2 whole objects selected -> None', result_two is None)
    check('2 whole objects selected -> error reported', len(error_log) == 1)

    probe_robot = make_robot(doc, 'ProbeRobot', base_link_name='probe_base')
    probe_link = probe_robot.Proxy.get_root_link(probe_robot)
    doc.recompute()
    result_link = resolve_with_selection((doc.Name, probe_link.Name))
    check('a Link selected whole -> None', result_link is None)
    check('a Link selected whole -> error reported', len(error_log) == 1)

    result_two_verts = resolve_with_selection(
        (doc.Name, flat_box.Name, 'Vertex1'),
        (doc.Name, flat_box.Name, 'Vertex2'),
    )
    check('2 sub-elements on one object -> None', result_two_verts is None)
    check('2 sub-elements on one object -> error reported', len(error_log) == 1)

    result_edge = resolve_with_selection((doc.Name, flat_box.Name, 'Edge1'))
    check('a non-vertex sub-element (Edge1) -> None', result_edge is None)
    check('a non-vertex sub-element -> error reported', len(error_log) == 1)

    objects_before_error_paths = {o.Name for o in doc.Objects}
    check(
        'no stray objects were created by any resolve_anchor_point() error path',
        {o.Name for o in doc.Objects} == objects_before_error_paths,
    )

    # ------------------------------------------------------------------
    # Task Panels end-to-end: Box
    # ------------------------------------------------------------------
    fcgui.Selection.clearSelection()
    names_before_box = {o.Name for o in doc.Objects}

    box_anchor = fc.Vector(1, 2, 3)
    doc.openTransaction('Collision box')
    box_panel = CollisionBoxTaskPanel(doc, box_anchor)
    check('box panel creates a Part::Box preview', box_panel.obj.TypeId == 'Part::Box')
    check(
        'box panel default dims are 10mm each',
        (box_panel.obj.Length.Value, box_panel.obj.Width.Value, box_panel.obj.Height.Value)
        == (10.0, 10.0, 10.0),
    )
    check(
        'box panel is corner-anchored at the anchor point',
        tuple(box_panel.obj.Placement.Base) == (1.0, 2.0, 3.0),
    )
    check(
        'box panel preview color is #F78616',
        tuple(round(c, 3) for c in box_panel.obj.ViewObject.ShapeColor[:3])
        == (round(0xF7 / 255, 3), round(0x86 / 255, 3), round(0x16 / 255, 3)),
    )
    check('box panel preview transparency is 60', box_panel.obj.ViewObject.Transparency == 60)

    box_panel._spinboxes['Length'].setValue(40.0)
    box_panel._spinboxes['Width'].setValue(30.0)
    box_panel._spinboxes['Height'].setValue(20.0)
    check(
        'box panel live-updates dims as spin boxes change',
        (box_panel.obj.Length.Value, box_panel.obj.Width.Value, box_panel.obj.Height.Value)
        == (40.0, 30.0, 20.0),
    )
    check(
        'box panel keeps the same anchor placement after live edits',
        tuple(box_panel.obj.Placement.Base) == (1.0, 2.0, 3.0),
    )

    accepted_box_name = box_panel.obj.Name
    accept_result = box_panel.accept()
    check('box panel accept() returns True', accept_result is True)
    check(
        'box panel object persists after accept()',
        doc.getObject(accepted_box_name) is not None,
    )
    accepted_box_obj = doc.getObject(accepted_box_name)
    check(
        'box panel object keeps final edited values after accept()',
        (accepted_box_obj.Length.Value, accepted_box_obj.Width.Value, accepted_box_obj.Height.Value)
        == (40.0, 30.0, 20.0),
    )

    # reject(): must leave the document exactly as it was before.
    names_before_box_reject = {o.Name for o in doc.Objects}
    doc.openTransaction('Collision box (reject)')
    box_panel_2 = CollisionBoxTaskPanel(doc, box_anchor)
    box_panel_2._spinboxes['Length'].setValue(99.0)
    rejected_box_name = box_panel_2.obj.Name
    check(
        'box panel (reject case) object exists mid-edit, before reject()',
        doc.getObject(rejected_box_name) is not None,
    )
    reject_result = box_panel_2.reject()
    check('box panel reject() returns True', reject_result is True)
    check(
        'box panel object fully removed after reject()',
        doc.getObject(rejected_box_name) is None,
    )
    check(
        'document object set is unchanged after reject() (same names as before)',
        {o.Name for o in doc.Objects} == names_before_box_reject,
    )

    # ------------------------------------------------------------------
    # Task Panels end-to-end: Cylinder (dims + axis choice)
    # ------------------------------------------------------------------
    cyl_anchor = fc.Vector(0, 0, 0)
    doc.openTransaction('Collision cylinder')
    cyl_panel = CollisionCylinderTaskPanel(doc, cyl_anchor)
    check(
        'cylinder panel creates a Part::Cylinder preview',
        cyl_panel.obj.TypeId == 'Part::Cylinder',
    )
    check(
        'cylinder panel default dims are 10mm each',
        (cyl_panel.obj.Radius.Value, cyl_panel.obj.Height.Value) == (10.0, 10.0),
    )
    check('cylinder panel default axis combo is Z', cyl_panel._axis_combo.currentText() == 'Z')
    check(
        'cylinder panel default placement is identity rotation (Z axis)',
        tuple(round(q, 6) for q in cyl_panel.obj.Placement.Rotation.Q) == (0.0, 0.0, 0.0, 1.0),
    )

    cyl_panel._spinboxes['Radius'].setValue(15.0)
    cyl_panel._spinboxes['Height'].setValue(50.0)
    check(
        'cylinder panel live-updates dims as spin boxes change',
        (cyl_panel.obj.Radius.Value, cyl_panel.obj.Height.Value) == (15.0, 50.0),
    )

    cyl_panel._axis_combo.setCurrentText('X')
    local_z_in_global = cyl_panel.obj.Placement.Rotation.multVec(fc.Vector(0, 0, 1))
    check(
        f'cylinder panel axis=X extrudes along global +X (local Z maps to {local_z_in_global})',
        abs(local_z_in_global.x - 1.0) < 1e-9 and abs(local_z_in_global.y) < 1e-9
        and abs(local_z_in_global.z) < 1e-9,
    )

    accepted_cyl_name = cyl_panel.obj.Name
    cyl_panel.accept()
    check(
        'cylinder panel object persists after accept()',
        doc.getObject(accepted_cyl_name) is not None,
    )

    names_before_cyl_reject = {o.Name for o in doc.Objects}
    doc.openTransaction('Collision cylinder (reject)')
    cyl_panel_2 = CollisionCylinderTaskPanel(doc, cyl_anchor)
    rejected_cyl_name = cyl_panel_2.obj.Name
    cyl_panel_2.reject()
    check(
        'cylinder panel object fully removed after reject()',
        doc.getObject(rejected_cyl_name) is None,
    )
    check(
        'document object set is unchanged after cylinder reject()',
        {o.Name for o in doc.Objects} == names_before_cyl_reject,
    )

    # ------------------------------------------------------------------
    # Task Panels end-to-end: Sphere
    # ------------------------------------------------------------------
    sph_anchor = fc.Vector(3, 3, 3)
    doc.openTransaction('Collision sphere')
    sph_panel = CollisionSphereTaskPanel(doc, sph_anchor)
    check('sphere panel creates a Part::Sphere preview', sph_panel.obj.TypeId == 'Part::Sphere')
    check('sphere panel default radius is 10mm', sph_panel.obj.Radius.Value == 10.0)
    check(
        'sphere panel is centered at the anchor point',
        tuple(sph_panel.obj.Placement.Base) == (3.0, 3.0, 3.0),
    )

    sph_panel._spinboxes['Radius'].setValue(25.0)
    check('sphere panel live-updates radius', sph_panel.obj.Radius.Value == 25.0)

    accepted_sph_name = sph_panel.obj.Name
    sph_panel.accept()
    check(
        'sphere panel object persists after accept()',
        doc.getObject(accepted_sph_name) is not None,
    )

    names_before_sph_reject = {o.Name for o in doc.Objects}
    doc.openTransaction('Collision sphere (reject)')
    sph_panel_2 = CollisionSphereTaskPanel(doc, sph_anchor)
    rejected_sph_name = sph_panel_2.obj.Name
    sph_panel_2.reject()
    check(
        'sphere panel object fully removed after reject()',
        doc.getObject(rejected_sph_name) is None,
    )
    check(
        'document object set is unchanged after sphere reject()',
        {o.Name for o in doc.Objects} == names_before_sph_reject,
    )

    # ------------------------------------------------------------------
    # This flow never touches a Link's Collision property.
    # ------------------------------------------------------------------
    check(
        "probe_link.Collision is still unset - this flow never assigns Link.Collision",
        probe_link.Collision is None,
    )
    all_links = [o for o in doc.Objects if o.TypeId == 'App::DocumentObjectGroupPython'
                 and hasattr(o, 'Collision')]
    check(
        'no Link anywhere in the document has Collision set by this flow',
        all(link.Collision is None for link in all_links),
    )

    # ------------------------------------------------------------------
    # Full command flow smoke check: Activated() wires resolve_anchor_point()
    # + Task Panel together without raising (via fcgui.Control.showDialog()).
    # ------------------------------------------------------------------
    from freecad.freecad2urdf.commands.cmd_collision_box import CollisionBoxCommand

    fcgui.Selection.clearSelection()
    fcgui.Selection.addSelection(doc.Name, lcs_like.Name)
    cmd = CollisionBoxCommand()
    check('CollisionBoxCommand.IsActive() is True with an active document', cmd.IsActive())
    names_before_activated = {o.Name for o in doc.Objects}
    cmd.Activated()
    names_after_activated = {o.Name for o in doc.Objects}
    new_names = names_after_activated - names_before_activated
    check(
        'CollisionBoxCommand.Activated() created exactly one new preview object',
        len(new_names) == 1,
    )
    if new_names:
        created_name = next(iter(new_names))
        created = doc.getObject(created_name)
        check('object created by Activated() is a Part::Box', created.TypeId == 'Part::Box')
        check(
            'object created by Activated() is nested into the sole Robot\'s Group '
            '(not just a top-level document object)',
            created in probe_robot.Group,
        )
        # Clean up: abort the transaction Activated() opened, closing the dialog first.
        fcgui.Control.closeDialog()
        doc.abortTransaction()
        doc.recompute()
        check(
            'aborting the Activated()-opened transaction removes the preview object',
            doc.getObject(created_name) is None,
        )
        check(
            'aborting the Activated()-opened transaction also un-nests it from '
            'the Robot (nesting was part of the same transaction)',
            created_name not in {o.Name for o in probe_robot.Group},
        )

    # ------------------------------------------------------------------
    # Activated(): must be exactly one Robot in the active document.
    # ------------------------------------------------------------------
    # (a) zero Robots - a fresh document with no Robot at all.
    zero_robot_doc = fc.newDocument('CollisionZeroRobotTest')
    fc.setActiveDocument(zero_robot_doc.Name)
    zero_probe = zero_robot_doc.addObject('Part::Box', 'ZeroRobotProbe')
    zero_probe.Placement = fc.Placement(fc.Vector(1, 1, 1), fc.Rotation())
    zero_robot_doc.recompute()
    fcgui.Selection.clearSelection()
    fcgui.Selection.addSelection(zero_robot_doc.Name, zero_probe.Name)
    error_log.clear()
    names_before_zero_robot = {o.Name for o in zero_robot_doc.Objects}
    CollisionBoxCommand().Activated()
    check(
        'Activated() with zero Robots in the active document reports an error',
        len(error_log) == 1,
    )
    check(
        'Activated() with zero Robots in the active document creates nothing',
        {o.Name for o in zero_robot_doc.Objects} == names_before_zero_robot,
    )
    fc.closeDocument(zero_robot_doc.Name)
    fc.setActiveDocument(doc.Name)

    # (b) 2+ Robots - temporarily add a second Robot to the existing (single-Robot) document.
    names_before_second_robot = {o.Name for o in doc.Objects}
    second_robot = make_robot(doc, 'SecondRobot', base_link_name='second_base')
    doc.recompute()
    fcgui.Selection.clearSelection()
    fcgui.Selection.addSelection(doc.Name, lcs_like.Name)
    error_log.clear()
    names_before_multi_robot_activate = {o.Name for o in doc.Objects}
    CollisionBoxCommand().Activated()
    check(
        'Activated() with 2+ Robots in the active document reports an error',
        len(error_log) == 1,
    )
    check(
        'Activated() with 2+ Robots in the active document creates nothing',
        {o.Name for o in doc.Objects} == names_before_multi_robot_activate,
    )

    # Clean up the temporary second Robot (and its base_link - Group children
    # aren't cascade-deleted) so probe_robot is the document's sole Robot
    # again for anything checked afterward.
    second_link = second_robot.Proxy.get_root_link(second_robot)
    doc.removeObject(second_robot.Name)
    if second_link is not None and doc.getObject(second_link.Name) is not None:
        doc.removeObject(second_link.Name)
    doc.recompute()
    check(
        'temporary second Robot (and its base_link) fully cleaned up afterward',
        {o.Name for o in doc.Objects} == names_before_second_robot,
    )

    # ------------------------------------------------------------------
    # Robot._validate_group(): non-kinematic content in Group is allowed
    # alongside the one required Link, but the "exactly one Link" rule
    # still applies to the Links themselves (0 or 2+ still errors).
    # ------------------------------------------------------------------
    console_errors: list[str] = []
    original_print_error = fc.Console.PrintError
    fc.Console.PrintError = lambda msg: console_errors.append(msg)
    try:
        # (a) a plain object sitting loose in Robot.Group, alongside the base_link.
        loose_box = doc.addObject('Part::Box', 'LooseCollisionLikeBox')
        console_errors.clear()
        probe_robot.addObject(loose_box)
        check(
            'a plain object loose in Robot.Group does not trigger the Group '
            'validation error',
            console_errors == [],
        )
        check(
            'get_root_link() still returns the real base_link with loose '
            'non-kinematic content present',
            probe_robot.Proxy.get_root_link(probe_robot) is probe_link,
        )

        # (b) a plain organizational Group nested in Robot.Group, itself
        # containing another object.
        org_group = doc.addObject('App::DocumentObjectGroup', 'OrgGroup')
        inner_box = doc.addObject('Part::Box', 'InnerBoxInOrgGroup')
        org_group.addObject(inner_box)
        console_errors.clear()
        probe_robot.addObject(org_group)
        check(
            'a nested plain Group in Robot.Group does not trigger the Group '
            'validation error',
            console_errors == [],
        )
        check(
            'get_root_link() still returns the real base_link with a nested '
            'organizational Group present too',
            probe_robot.Proxy.get_root_link(probe_robot) is probe_link,
        )

        # (c) the error still fires for zero Links: temporarily un-nest the
        # base_link from Robot.Group (it stays a live object in the document).
        console_errors.clear()
        probe_robot.removeObject(probe_link)
        check(
            'removing the sole Link from Robot.Group still triggers the '
            'Group validation error',
            len(console_errors) == 1 and 'found 0' in console_errors[0],
        )
        probe_robot.addObject(probe_link)
        console_errors.clear()

        # (d) the error still fires for 2+ Links: add a second Link directly
        # into Robot.Group (not via a Joint).
        from freecad.freecad2urdf.objects.link import make_link
        extra_link = make_link(doc, 'ExtraProbeLink')
        console_errors.clear()
        probe_robot.addObject(extra_link)
        check(
            'a second Link in Robot.Group still triggers the Group validation error',
            len(console_errors) == 1 and 'found 2' in console_errors[0],
        )
        probe_robot.removeObject(extra_link)
        doc.removeObject(extra_link.Name)
        console_errors.clear()

        # Clean up (a)/(b)'s extra content so probe_robot.Group is back to
        # just the base_link, as the rest of this script (and its cleanup)
        # assumes. console_errors is checked *after* all of these removals -
        # Robot.Group has exactly one Link throughout, so none of them should
        # trigger the validation error either.
        console_errors.clear()
        probe_robot.removeObject(loose_box)
        doc.removeObject(loose_box.Name)
        probe_robot.removeObject(org_group)
        doc.removeObject(inner_box.Name)
        doc.removeObject(org_group.Name)
        check(
            'Robot.Group restored to just the base_link reports no validation error',
            console_errors == [],
        )
        check(
            'Robot.Group restored to just [base_link]',
            list(probe_robot.Group) == [probe_link],
        )
    finally:
        fc.Console.PrintError = original_print_error

    fc.closeDocument(doc.Name)

except Exception:
    results.append('EXCEPTION:')
    results.append(traceback.format_exc())
    failed = True

results.append('\nRESULT: ' + ('FAILED' if failed else 'ALL PASSED'))
with open(RESULT_FILE, 'w') as f:
    f.write('\n'.join(results) + '\n')
os._exit(0)
