"""Plain-Python tests for export/collada_writer.py — no FreeCAD installation required."""

from xml.etree import ElementTree as ET

from freecad.freecad2urdf.export.collada_writer import to_string

_NS = {'c': 'http://www.collada.org/2005/11/COLLADASchema'}


def _single_triangle():
    vertices = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)]
    triangles = [(0, 1, 2)]
    return vertices, triangles


def test_is_well_formed_xml():
    vertices, triangles = _single_triangle()
    root = ET.fromstring(to_string(vertices, triangles))
    assert root.tag.endswith('COLLADA')


def test_has_xml_declaration():
    text = to_string(*_single_triangle())
    assert text.startswith('<?xml version="1.0" encoding="UTF-8"?>')


def test_position_array_count_matches_vertex_count_times_three():
    vertices, triangles = _single_triangle()
    root = ET.fromstring(to_string(vertices, triangles))
    float_array = root.find('.//c:float_array', _NS)
    assert float_array.get('count') == str(len(vertices) * 3)
    assert len(float_array.text.split()) == len(vertices) * 3


def test_triangle_count_and_indices():
    vertices, triangles = _single_triangle()
    root = ET.fromstring(to_string(vertices, triangles))
    triangles_el = root.find('.//c:triangles', _NS)
    assert triangles_el.get('count') == '1'
    p = triangles_el.find('c:p', _NS)
    assert p.text.split() == ['0', '1', '2']


def test_geometry_and_mesh_name_used_consistently():
    vertices, triangles = _single_triangle()
    root = ET.fromstring(to_string(vertices, triangles, mesh_name='arm_link'))
    geometry = root.find('.//c:geometry', _NS)
    assert geometry.get('id') == 'arm_link-geometry'
    assert geometry.get('name') == 'arm_link'


def test_empty_mesh_produces_valid_xml_with_zero_counts():
    root = ET.fromstring(to_string([], []))
    float_array = root.find('.//c:float_array', _NS)
    triangles_el = root.find('.//c:triangles', _NS)
    assert float_array.get('count') == '0'
    assert triangles_el.get('count') == '0'


def test_multiple_triangles_share_vertex_pool():
    # A simple quad made of two triangles sharing two vertices.
    vertices = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0)]
    triangles = [(0, 1, 2), (0, 2, 3)]
    root = ET.fromstring(to_string(vertices, triangles))
    triangles_el = root.find('.//c:triangles', _NS)
    assert triangles_el.get('count') == '2'
    p_values = triangles_el.find('c:p', _NS).text.split()
    assert p_values == ['0', '1', '2', '0', '2', '3']
