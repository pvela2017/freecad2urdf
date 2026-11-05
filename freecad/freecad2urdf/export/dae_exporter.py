"""Export a FreeCAD object's geometry to a COLLADA (.dae) mesh file.

Tessellates `Part`-based shapes (`Shape.tessellate()`) or reads points
straight off `Mesh::Feature` objects, converts FreeCAD's internal
millimeters to meters (URDF/COLLADA convention), and writes the result with
`collada_writer.write()`.

By default the object's own `Placement` is stripped before tessellating, so
the mesh file is self-contained in the object's local frame - not wherever
it happens to sit in the current document. Callers that want the mesh's
local origin to land somewhere specific instead (e.g. a Link's `Origin`
LCS, so the `.dae` file's own `(0,0,0)` is that picked point rather than
the object's native modeling origin) pass `reference_placement`, and the
mesh is expressed relative to that frame instead of stripped to identity.
`export/urdf_exporter.py` accounts for whichever frame was used, via the
`<origin>` it writes on the URDF `<visual>`/`<collision>` element that
references this mesh (the same "placement expressed relative to the link
frame" computation used for inline box/cylinder/sphere geometry).
"""

from __future__ import annotations

from typing import Any

import FreeCAD as fc

from ..utils.fc_utils import xlink_global_placement, xlink_global_shape, xlink_object

DocumentObject = Any

_MM_TO_M = 1e-3
_DEFAULT_DEFLECTION_MM = 0.5  # max chord deviation when tessellating curved surfaces


def tessellate(
        obj: Any,
        deflection: float = _DEFAULT_DEFLECTION_MM,
        reference_placement: fc.Placement | None = None,
):
    """Return `(vertices_mm, triangles)` for `obj`: a `Part`-based shape or a `Mesh::Feature`.

    `obj` may be a plain document object or an `App::PropertyXLink` value
    with a sub-object path (`(Assembly, 'part_link.Body.')`) - see
    `utils.fc_utils.split_xlink()`. The geometry is first placed in global
    (document) coordinates, following every container/`App::Link` on the
    way, then expressed relative to `reference_placement` if given,
    otherwise relative to `obj`'s own global placement (i.e. in its local
    frame - see module docstring). Vertices are `FreeCAD.Vector`s in
    millimeters; triangles are `(i, j, k)` index tuples into `vertices_mm`.
    Raises `ValueError` if `obj` has neither a Shape nor a Mesh to export.
    """
    if reference_placement is None:
        reference_placement = xlink_global_placement(obj)
    to_reference = reference_placement.inverse()

    shape = xlink_global_shape(obj)
    if shape is not None:
        shape.Placement = to_reference.multiply(shape.Placement)
        points, facets = shape.tessellate(deflection)
        return points, facets

    leaf = xlink_object(obj)
    if leaf is not None and hasattr(leaf, 'Mesh'):
        mesh = leaf.Mesh.copy()
        # `Mesh.Placement` is the feature's own (local) placement; swap it
        # for the global one resolved through the XLink path.
        own = getattr(leaf, 'Placement', None) or fc.Placement()
        global_mesh = xlink_global_placement(obj).multiply(own.inverse()).multiply(mesh.Placement)
        mesh.Placement = to_reference.multiply(global_mesh)
        points = list(mesh.Points)
        triangles = [tuple(facet.PointIndices) for facet in mesh.Facets]
        return points, triangles
    label = getattr(leaf, 'Label', leaf)
    raise ValueError(f'"{label}" has neither a Shape nor a Mesh to export.')


def export_mesh(
        obj: Any,
        path: str,
        mesh_name: str | None = None,
        reference_placement: fc.Placement | None = None,
) -> None:
    """Tessellate `obj` and write it as a COLLADA mesh (in meters) to `path`.

    See `tessellate()` for what `reference_placement` does.
    """
    from .collada_writer import write as write_collada

    vertices_mm, triangles = tessellate(obj, reference_placement=reference_placement)
    vertices_m = [(v.x * _MM_TO_M, v.y * _MM_TO_M, v.z * _MM_TO_M) for v in vertices_mm]
    write_collada(
        vertices_m, triangles, path,
        mesh_name=mesh_name or getattr(xlink_object(obj), 'Label', 'mesh0'),
    )
