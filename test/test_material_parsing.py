"""Plain-Python tests for utils/material_parsing.py — no FreeCAD installation required."""

from freecad.freecad2urdf.utils.material_parsing import find_density_in_models


def test_finds_density_directly_under_a_model():
    models = {'Fluid': {'Density': '1.204 kg/m^3', 'DynamicViscosity': '1.8e-5 kg/m/s'}}
    assert find_density_in_models(models) == '1.204 kg/m^3'


def test_finds_density_under_a_different_model_name():
    # Structural materials nest it under a different model than fluids do.
    models = {'LinearElastic': {'Density': '7900 kg/m^3', 'YoungsModulus': '200 GPa'}}
    assert find_density_in_models(models) == '7900 kg/m^3'


def test_model_without_density_returns_none():
    models = {'Father': {'UUID': 'abc-123'}}
    assert find_density_in_models(models) is None


def test_empty_models_returns_none():
    assert find_density_in_models({}) is None


def test_non_dict_input_returns_none():
    assert find_density_in_models(None) is None
    assert find_density_in_models('not a dict') is None


def test_searches_multiple_sibling_models_for_the_first_density():
    models = {
        'Father': {'UUID': 'abc-123'},
        'Fluid': {'Density': '1.204 kg/m^3'},
        'Thermal': {'SpecificHeat': '1.01 kJ/kg/K'},
    }
    assert find_density_in_models(models) == '1.204 kg/m^3'
