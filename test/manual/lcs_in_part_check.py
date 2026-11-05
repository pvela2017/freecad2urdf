"""Headless regression check: an LCS defined *inside a part document*, reached
through that part's `App::Link` instance in an assembly document.

Covers two bugs:

1. A `Link.Origin` assigned through a sub-object path reads back as an
   `(Assembly, 'part_link.LCS.')` tuple, which used to crash
   `global_placement()` (in `Link.onChanged` and in `export_robot()`).
2. The LCS's placement was taken from its own part document, ignoring the
   `App::Link` that places the part in the assembly - so Link origins and
   collision primitives anchored on it landed in the wrong place.

Run with FreeCAD's own interpreter, from a checkout under $HOME (snap):

    freecad.cmd test/manual/lcs_in_part_check.py

Results go to `test/manual/lcs_in_part_check_result.txt`. This forces the
workbench to be imported from *this* checkout, even if another copy is
installed in FreeCAD's Mod directory.
"""
import os
import shutil
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
RESULT_FILE = os.path.join(HERE, 'lcs_in_part_check_result.txt')
results: list[str] = []
failed = False


def check(name: str, condition: bool, detail: str = '') -> None:
    global failed
    results.append(f'{"OK  " if condition else "FAIL"} {name}{" - " + detail if detail else ""}')
    if not condition:
        failed = True


def close(a, b, tol=1e-6) -> bool:
    return (a - b).Length < tol


try:
    import freecad
    for mod in [m for m in sys.modules if m.startswith('freecad.freecad2urdf')]:
        del sys.modules[mod]
    freecad.__path__.insert(0, os.path.join(REPO, 'freecad'))

    import FreeCAD as fc
    import Part  # noqa: F401  (registers Part types)

    from freecad.freecad2urdf.export import dae_exporter, urdf_exporter
    from freecad.freecad2urdf.objects.joint import make_joint
    from freecad.freecad2urdf.objects.robot import make_robot
    from freecad.freecad2urdf.utils.fc_utils import (
        xlink_global_placement,
        xlink_global_shape,
        xlink_object,
    )

    workdir = tempfile.mkdtemp(dir=HERE, prefix='_lcs_check_')
    try:
        # Part document: a 100x50x20 box plus an LCS at (10, 20, 30) rotated 90deg about Z.
        part_doc = fc.newDocument('lcs_part')
        part = part_doc.addObject('App::Part', 'Part')
        box = part_doc.addObject('Part::Box', 'Box')
        box.Length, box.Width, box.Height = 100, 50, 20
        part.addObject(box)
        lcs = part_doc.addObject('Part::LocalCoordinateSystem', 'LCS')
        lcs.Placement = fc.Placement(fc.Vector(10, 20, 30), fc.Rotation(fc.Vector(0, 0, 1), 90))
        part.addObject(lcs)
        part_doc.recompute()
        part_doc.saveAs(os.path.join(workdir, 'lcs_part.FCStd'))

        # Assembly document: the part instanced via an App::Link inside a placed container.
        asm_doc = fc.newDocument('lcs_asm')
        asm_doc.saveAs(os.path.join(workdir, 'lcs_asm.FCStd'))  # cross-doc links need a saved owner
        container = asm_doc.addObject('App::Part', 'Assembly')
        container.Placement = fc.Placement(fc.Vector(0, 0, 5), fc.Rotation())
        inst = asm_doc.addObject('App::Link', 'PartInstance')
        inst.LinkedObject = part
        inst.Placement = fc.Placement(fc.Vector(1000, 0, 0), fc.Rotation(fc.Vector(1, 0, 0), 90))
        container.addObject(inst)
        asm_doc.recompute()

        asm_to_part = container.Placement.multiply(inst.Placement)
        expected_lcs = asm_to_part.multiply(lcs.Placement)
        value = (container, 'PartInstance.LCS.')

        check('xlink_object resolves leaf LCS', xlink_object(value) == lcs)
        got = xlink_global_placement(value)
        check('LCS global placement goes through App::Link + container',
              close(got.Base, expected_lcs.Base)
              and got.Rotation.isSame(expected_lcs.Rotation, 1e-9),
              f'got {got}, expected {expected_lcs}')
        check('plain App::Link global placement includes its container',
              close(xlink_global_placement(inst).Base, asm_to_part.Base))

        shape = xlink_global_shape(inst)
        expected_bb = box.Shape.copy()
        expected_bb.Placement = asm_to_part.multiply(box.Placement)
        check('global shape bbox matches', shape is not None
              and shape.BoundBox.isInside(expected_bb.BoundBox.Center)
              and abs(shape.BoundBox.DiagonalLength - expected_bb.BoundBox.DiagonalLength) < 1e-6)

        # Robot: root link whose Origin is the LCS picked through the assembly path.
        robot = make_robot(asm_doc)
        root = robot.Proxy.get_root_link(robot)
        root.Visual = inst
        root.Origin = value
        check('Link.Origin sub-path syncs Placement (no crash)',
              close(root.Placement.Base, expected_lcs.Base), f'got {root.Placement}')
        joint = make_joint(asm_doc, root)
        joint.Proxy.get_child(joint).Visual = inst
        asm_doc.recompute()

        # Mesh re-origined on the LCS maps back onto the global geometry.
        ref = xlink_global_placement(root.Origin)
        pts, _ = dae_exporter.tessellate(inst, reference_placement=ref)
        bb = fc.BoundBox()
        for v in pts:
            bb.add(ref.multVec(v))
        check('LCS-relative mesh maps back to global bbox',
              abs(bb.XMin - shape.BoundBox.XMin) < 1e-6
              and abs(bb.ZMax - shape.BoundBox.ZMax) < 1e-6, f'{bb} vs {shape.BoundBox}')

        out_dir = os.path.join(workdir, 'urdf')
        path = urdf_exporter.export_robot(robot, out_dir)
        check('export_robot succeeds with sub-path Origin', os.path.isfile(path))
    finally:
        for name in list(fc.listDocuments()):
            if name in ('lcs_part', 'lcs_asm'):
                fc.closeDocument(name)
        shutil.rmtree(workdir, ignore_errors=True)

except Exception:
    results.append('EXCEPTION:')
    results.append(traceback.format_exc())
    failed = True

results.append('\nRESULT: ' + ('FAILED' if failed else 'ALL PASSED'))
with open(RESULT_FILE, 'w') as f:
    f.write('\n'.join(results) + '\n')
