import pytest
from packages.geo.search_area import (
    calculate_search_geometry,
    get_buffer_radius_meters,
    meters_to_degree_deltas,
    create_approximate_circle_polygon
)

def test_bridge_buffer_is_2500m():
    assert get_buffer_radius_meters("bridge") == 2500.0

def test_search_geometry_returns_valid_bbox():
    result = calculate_search_geometry(lat=25.59, lon=85.28, project_type="bridge")
    bbox = result["bounding_box"]
    assert len(bbox) == 4
    assert bbox[0] < bbox[2]  # min_lon < max_lon
    assert bbox[1] < bbox[3]  # min_lat < max_lat

def test_highway_corridor_is_wider_than_building():
    h = calculate_search_geometry(lat=20.0, lon=73.0, project_type="highway")
    b = calculate_search_geometry(lat=20.0, lon=73.0, project_type="building")
    # Highway buffer (1500m) > building buffer (800m)
    h_width = h["bounding_box"][2] - h["bounding_box"][0]
    b_width = b["bounding_box"][2] - b["bounding_box"][0]
    assert h_width > b_width

def test_no_universal_radius_applied():
    types = ["bridge", "highway", "building", "dam", "solar_farm", "railway", "airport"]
    radii = [get_buffer_radius_meters(t) for t in types]
    assert len(set(radii)) > 1, "All project types must NOT share the same buffer radius"

def test_meters_to_degree_deltas():
    dlat, dlon = meters_to_degree_deltas(0.0, 111139.0)
    assert abs(dlat - 1.0) < 0.01
    assert abs(dlon - 1.0) < 0.01

def test_polygon_geometry_mapping():
    geom = calculate_search_geometry(lat=12.97, lon=77.59, project_type="solar_farm")
    assert geom["geometry_geojson"]["type"] == "Polygon"
    assert len(geom["geometry_geojson"]["coordinates"][0]) > 10

def test_spatial_geometry_column():
    from apps.api.models import SpatialGeometry
    from sqlalchemy.dialects import postgresql, sqlite
    col = SpatialGeometry()
    pg_impl = col.load_dialect_impl(postgresql.dialect())
    sq_impl = col.load_dialect_impl(sqlite.dialect())
    assert "GEOMETRY" in str(type(pg_impl)).upper() or "GEOMETRY" in str(pg_impl).upper()
    assert "JSON" in str(type(sq_impl)).upper() or "JSON" in str(sq_impl).upper()

