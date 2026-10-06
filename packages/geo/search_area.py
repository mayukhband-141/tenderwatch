import math
from typing import Dict, Any, List, Tuple
from shapely.geometry import Point, LineString, Polygon, mapping
from shapely.ops import transform

PROJECT_BUFFER_METERS = {
    "building": 800.0,
    "bridge": 2500.0,
    "highway": 1500.0,
    "dam": 4000.0,
    "solar_farm": 2000.0,
    "railway": 1500.0,
    "airport": 3500.0,
    "industrial": 1500.0,
    "water_infrastructure": 3000.0,
    "other": 1000.0,
}

def get_buffer_radius_meters(project_type: str) -> float:
    return PROJECT_BUFFER_METERS.get(project_type.lower(), 1000.0)

def meters_to_degree_deltas(lat: float, meters: float) -> Tuple[float, float]:
    """
    Approximate conversion from meters to latitude and longitude delta degrees.
    """
    lat_rad = math.radians(lat)
    delta_lat = meters / 111139.0
    delta_lon = meters / (111139.0 * math.cos(lat_rad)) if math.cos(lat_rad) > 1e-6 else delta_lat
    return delta_lat, delta_lon

def create_approximate_circle_polygon(lat: float, lon: float, radius_meters: float, num_points: int = 36) -> Polygon:
    """
    Creates an approximate geodesic circle polygon in (lon, lat) coordinates.
    """
    coords = []
    lat_rad = math.radians(lat)
    m_per_deg_lat = 111139.0
    m_per_deg_lon = 111139.0 * math.cos(lat_rad)
    
    for i in range(num_points):
        angle = 2.0 * math.pi * i / num_points
        dx = radius_meters * math.sin(angle)
        dy = radius_meters * math.cos(angle)
        
        p_lon = lon + (dx / m_per_deg_lon)
        p_lat = lat + (dy / m_per_deg_lat)
        coords.append((round(p_lon, 6), round(p_lat, 6)))
        
    coords.append(coords[0]) # close polygon
    return Polygon(coords)

def calculate_search_geometry(
    lat: float,
    lon: float,
    project_type: str,
    custom_buffer_meters: float = None,
    linestring_coords: List[Tuple[float, float]] = None
) -> Dict[str, Any]:
    """
    Calculates project-specific search geometry buffer, bounding box, and GeoJSON.
    """
    buffer_meters = custom_buffer_meters or get_buffer_radius_meters(project_type)
    
    if linestring_coords and len(linestring_coords) >= 2:
        # Buffer along corridor for highway/railway
        line = LineString([(pt[1], pt[0]) for pt in linestring_coords]) # (lon, lat)
        delta_lat, delta_lon = meters_to_degree_deltas(lat, buffer_meters)
        # Approximate degree buffer average
        deg_buffer = (delta_lat + delta_lon) / 2.0
        poly = line.buffer(deg_buffer)
    else:
        poly = create_approximate_circle_polygon(lat, lon, buffer_meters)
        
    bounds = poly.bounds # (min_lon, min_lat, max_lon, max_lat)
    bbox = [round(b, 6) for b in bounds]
    
    return {
        "project_type": project_type,
        "buffer_meters": buffer_meters,
        "center": {"lat": round(lat, 6), "lon": round(lon, 6)},
        "bounding_box": bbox, # [min_lon, min_lat, max_lon, max_lat]
        "geometry_geojson": mapping(poly)
    }
