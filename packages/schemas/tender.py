from datetime import datetime, date
from enum import Enum
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, ConfigDict

class ProjectType(str, Enum):
    BRIDGE = "bridge"
    HIGHWAY = "highway"
    BUILDING = "building"
    DAM = "dam"
    SOLAR_FARM = "solar_farm"
    RAILWAY = "railway"
    AIRPORT = "airport"
    INDUSTRIAL = "industrial"
    WATER_INFRASTRUCTURE = "water_infrastructure"
    OTHER = "other"

class Verdict(str, Enum):
    CONSISTENT = "CONSISTENT"
    LIKELY_CONSISTENT = "LIKELY CONSISTENT"
    INCONCLUSIVE = "INCONCLUSIVE"
    INSUFFICIENT_IMAGERY = "INSUFFICIENT IMAGERY"
    POTENTIAL_MISMATCH = "POTENTIAL MISMATCH"

class VerificationStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"

# --- Locations ---
class LocationCandidate(BaseModel):
    lat: float
    lon: float
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    source: str = "geocoder" # gps, text_ner, gazetteer, geocoder
    resolution_method: Optional[str] = None
    location_text: Optional[str] = None
    geometry_type: str = "POINT" # POINT, LINESTRING, POLYGON
    coordinates_geojson: Optional[Dict[str, Any]] = None

class LocationResponse(LocationCandidate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    tender_id: int
    created_at: datetime

# --- Projects ---
class ProjectBase(BaseModel):
    project_type: ProjectType = ProjectType.BRIDGE
    expected_length_meters: Optional[float] = None
    expected_area_sqm: Optional[float] = None
    expected_height_meters: Optional[float] = None
    attributes_json: Dict[str, Any] = Field(default_factory=dict)
    confidence: float = 0.85

class ProjectResponse(ProjectBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    tender_id: int

# --- Tenders ---
class TenderBase(BaseModel):
    tender_number: str
    title: str
    description: Optional[str] = None
    department: Optional[str] = None
    organization: Optional[str] = None
    estimated_value: Optional[float] = None
    currency: str = "INR"
    published_at: Optional[date] = None
    closing_at: Optional[date] = None
    work_start: Optional[date] = None
    work_end: Optional[date] = None
    source_url: Optional[str] = None
    raw_document_uri: Optional[str] = None

class TenderCreate(TenderBase):
    project_type: ProjectType = ProjectType.BRIDGE
    candidate_locations: List[LocationCandidate] = Field(default_factory=list)
    project_attributes: Optional[Dict[str, Any]] = None

class TenderResponse(TenderBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime
    updated_at: datetime
    locations: List[LocationResponse] = Field(default_factory=list)
    projects: List[ProjectResponse] = Field(default_factory=list)
    
    @property
    def primary_project_type(self) -> Optional[str]:
        if self.projects:
            return self.projects[0].project_type.value
        return None

# --- Search Area ---
class SearchAreaResponse(BaseModel):
    tender_id: int
    project_type: ProjectType
    buffer_meters: float
    geometry_geojson: Dict[str, Any]
    bounding_box: List[float] # [min_lon, min_lat, max_lon, max_lat]
    center: Dict[str, float] # {"lat": ..., "lon": ...}

# --- Imagery ---
class ImageryScene(BaseModel):
    scene_id: str
    provider: str = "Sentinel-2"
    acquired_at: datetime
    cloud_cover: float
    thumbnail_url: Optional[str] = None
    visual_url: Optional[str] = None
    bbox: List[float]
    phase: Optional[str] = None # before, during, after

class ImagerySearchRequest(BaseModel):
    tender_id: int
    max_cloud_cover: float = 20.0
    before_buffer_days: int = 120
    after_buffer_days: int = 120

class ImagerySearchResponse(BaseModel):
    tender_id: int
    total_scenes_found: int
    phases: Dict[str, List[ImageryScene]] = Field(default_factory=dict)

# --- Verification & Scores ---
class VerificationScores(BaseModel):
    spatial_score: float = Field(ge=0.0, le=1.0)
    temporal_score: float = Field(ge=0.0, le=1.0)
    object_score: float = Field(ge=0.0, le=1.0)
    size_score: float = Field(ge=0.0, le=1.0)
    persistence_score: float = Field(ge=0.0, le=1.0)
    overall_score: float = Field(ge=0.0, le=1.0)
    verdict: Verdict

class EvidenceItem(BaseModel):
    type: str # claim, observation, inference
    title: str
    description: str
    imagery_id: Optional[str] = None
    timestamp: Optional[datetime] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)

class VerificationRunResponse(BaseModel):
    id: int
    tender_id: int
    status: VerificationStatus
    scores: Optional[VerificationScores] = None
    evidence: List[EvidenceItem] = Field(default_factory=list)
    created_at: datetime
    completed_at: Optional[datetime] = None
    pipeline_version: str = "0.1.0"
