"""A minimal COLLADA (.dae) triangle-mesh writer.

No `FreeCAD` import - unit-testable with plain `pytest`. Writes a single
untextured, unlit triangle mesh: an `<asset>`, one `<geometry>` with a
position source and a `<triangles>` element, and the `<visual_scene>`/
`<scene>` boilerplate a COLLADA file needs to be valid and importable.
Deliberately doesn't write normals or materials - URDF visual/collision
mesh consumers (RViz, Gazebo, MoveIt, ...) compute normals themselves and
take material/color from the `<visual><material>` in the URDF, not from the
mesh file, so this covers everything an exported URDF mesh reference needs.

See docs/architecture.md design decision #7: this replaces the originally
planned `pycollada` dependency. Depending on `pycollada` would require
pip-installing it into FreeCAD's own bundled Python interpreter at runtime
(as RobotCAD does for its own PyPI dependencies) - a real dependency to
verify works across FreeCAD installs. A minimal writer for the flat
subset of COLLADA URDF tooling actually needs avoids that runtime
dependency entirely and is fully unit-testable on its own.
"""

from __future__ import annotations

Vec3 = tuple[float, float, float]
Triangle = tuple[int, int, int]

_HEADER = '<?xml version="1.0" encoding="UTF-8"?>'


def to_string(vertices: list[Vec3], triangles: list[Triangle], mesh_name: str = 'mesh0') -> str:
    """Render `vertices`/`triangles` (a single triangle mesh, in meters) as a COLLADA XML
    document.
    """
    positions = ' '.join(f'{c:.10g}' for vertex in vertices for c in vertex)
    indices = ' '.join(f'{i}' for triangle in triangles for i in triangle)
    geometry_id = f'{mesh_name}-geometry'
    positions_id = f'{mesh_name}-positions'
    vertices_id = f'{mesh_name}-vertices'

    return f'''{_HEADER}
<COLLADA xmlns="http://www.collada.org/2005/11/COLLADASchema" version="1.4.1">
  <asset>
    <up_axis>Z_UP</up_axis>
  </asset>
  <library_geometries>
    <geometry id="{geometry_id}" name="{mesh_name}">
      <mesh>
        <source id="{positions_id}">
          <float_array id="{positions_id}-array" count="{len(vertices) * 3}"
            >{positions}</float_array>
          <technique_common>
            <accessor source="#{positions_id}-array" count="{len(vertices)}" stride="3">
              <param name="X" type="float"/>
              <param name="Y" type="float"/>
              <param name="Z" type="float"/>
            </accessor>
          </technique_common>
        </source>
        <vertices id="{vertices_id}">
          <input semantic="POSITION" source="#{positions_id}"/>
        </vertices>
        <triangles count="{len(triangles)}">
          <input semantic="VERTEX" source="#{vertices_id}" offset="0"/>
          <p>{indices}</p>
        </triangles>
      </mesh>
    </geometry>
  </library_geometries>
  <library_visual_scenes>
    <visual_scene id="Scene" name="Scene">
      <node id="{mesh_name}" name="{mesh_name}">
        <instance_geometry url="#{geometry_id}"/>
      </node>
    </visual_scene>
  </library_visual_scenes>
  <scene>
    <instance_visual_scene url="#Scene"/>
  </scene>
</COLLADA>
'''


def write(
        vertices: list[Vec3], triangles: list[Triangle], path: str, mesh_name: str = 'mesh0',
) -> None:
    """Write `vertices`/`triangles` (in meters) as a COLLADA file to `path`."""
    with open(path, 'w', encoding='utf-8') as f:
        f.write(to_string(vertices, triangles, mesh_name))
