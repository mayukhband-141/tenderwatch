from datetime import datetime
from sqlalchemy import (
    Column, Integer, String, Float, Text, Date, DateTime, ForeignKey, JSON
)
from sqlalchemy.types import TypeDecorator
from sqlalchemy.orm import relationship
from geoalchemy2 import Geometry
from apps.api.database import Base

class SpatialGeometry(TypeDecorator):
    """
    Polymorphic spatial geometry column:
    Maps to PostGIS Geometry('GEOMETRY', srid=4326) on PostgreSQL/PostGIS,
    and falls back to JSON on SQLite for fast offline/unit testing.
    """
    impl = JSON
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(Geometry("GEOMETRY", srid=4326))
        return dialect.type_descriptor(JSON)

class Tender(Base):
    __tablename__ = "tenders"

    id = Column(Integer, primary_key=True, index=True)
    tender_number = Column(String(100), unique=True, index=True, nullable=False)
    title = Column(String(500), nullable=False)
    description = Column(Text, nullable=True)
    department = Column(String(255), nullable=True)
    organization = Column(String(255), nullable=True)
    estimated_value = Column(Float, nullable=True)
    currency = Column(String(10), default="INR")
    region = Column(String(50), default="IN") # IN, US, RU, GLOBAL
    published_at = Column(Date, nullable=True)
    closing_at = Column(Date, nullable=True)
    work_start = Column(Date, nullable=True)
    work_end = Column(Date, nullable=True)
    original_completion_date = Column(Date, nullable=True)
    revised_completion_date = Column(Date, nullable=True)
    eot_count = Column(Integer, default=0)
    corrigendum_history = Column(JSON, default=list)
    cancellation_status = Column(String(50), default="active") # active, cancelled, retendered
    source_url = Column(String(1000), nullable=True)
    raw_document_uri = Column(String(1000), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    documents = relationship("TenderDocument", back_populates="tender", cascade="all, delete-orphan")
    locations = relationship("Location", back_populates="tender", cascade="all, delete-orphan")
    projects = relationship("Project", back_populates="tender", cascade="all, delete-orphan")
    verification_runs = relationship("VerificationRun", back_populates="tender", cascade="all, delete-orphan")

class TenderDocument(Base):
    __tablename__ = "tender_documents"

    id = Column(Integer, primary_key=True, index=True)
    tender_id = Column(Integer, ForeignKey("tenders.id"), nullable=False)
    document_type = Column(String(50), default="NIT") # NIT, BOQ, DRAWING, ANNEXURE
    uri = Column(String(1000), nullable=False)
    checksum = Column(String(64), nullable=True)
    extracted_text = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    tender = relationship("Tender", back_populates="documents")

class Location(Base):
    __tablename__ = "locations"

    id = Column(Integer, primary_key=True, index=True)
    tender_id = Column(Integer, ForeignKey("tenders.id"), nullable=False)
    lat = Column(Float, nullable=False)
    lon = Column(Float, nullable=False)
    geometry_type = Column(String(50), default="POINT") # POINT, LINESTRING, POLYGON
    coordinates_geojson = Column(JSON, nullable=True)
    geom = Column(SpatialGeometry, nullable=True)
    location_text = Column(String(500), nullable=True)
    source = Column(String(100), default="geocoder") # gps, text_ner, gazetteer
    confidence = Column(Float, default=0.8)
    resolution_method = Column(String(100), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    tender = relationship("Tender", back_populates="locations")

class Project(Base):
    __tablename__ = "projects"

    id = Column(Integer, primary_key=True, index=True)
    tender_id = Column(Integer, ForeignKey("tenders.id"), nullable=False)
    project_type = Column(String(100), default="bridge") # bridge, highway, building, dam, solar_farm
    expected_length_meters = Column(Float, nullable=True)
    expected_area_sqm = Column(Float, nullable=True)
    expected_height_meters = Column(Float, nullable=True)
    expected_geometry = Column(JSON, nullable=True)
    attributes_json = Column(JSON, default=dict)
    confidence = Column(Float, default=0.85)

    tender = relationship("Tender", back_populates="projects")

class Imagery(Base):
    __tablename__ = "imagery"

    id = Column(Integer, primary_key=True, index=True)
    provider = Column(String(100), default="Sentinel-2")
    scene_id = Column(String(200), unique=True, index=True, nullable=False)
    acquired_at = Column(DateTime, nullable=False)
    cloud_cover = Column(Float, default=0.0)
    asset_uri = Column(String(1000), nullable=True)
    thumbnail_uri = Column(String(1000), nullable=True)
    bbox_json = Column(JSON, nullable=True)
    metadata_json = Column(JSON, default=dict)

    observations = relationship("Observation", back_populates="imagery")

class Observation(Base):
    __tablename__ = "observations"

    id = Column(Integer, primary_key=True, index=True)
    verification_id = Column(Integer, ForeignKey("verification_runs.id"), nullable=False)
    imagery_id = Column(Integer, ForeignKey("imagery.id"), nullable=True)
    object_type = Column(String(100), nullable=False)
    geom_geojson = Column(JSON, nullable=True)
    geom = Column(SpatialGeometry, nullable=True)
    area = Column(Float, nullable=True)
    length = Column(Float, nullable=True)
    confidence = Column(Float, default=0.0)
    model_version = Column(String(50), default="cv-diff-v1")

    verification_run = relationship("VerificationRun", back_populates="observations")
    imagery = relationship("Imagery", back_populates="observations")

class VerificationRun(Base):
    __tablename__ = "verification_runs"

    id = Column(Integer, primary_key=True, index=True)
    tender_id = Column(Integer, ForeignKey("tenders.id"), nullable=False)
    status = Column(String(50), default="completed") # pending, processing, completed, failed
    spatial_score = Column(Float, default=0.0)
    temporal_score = Column(Float, default=0.0)
    object_score = Column(Float, default=0.0)
    size_score = Column(Float, default=0.0)
    persistence_score = Column(Float, default=0.0)
    overall_score = Column(Float, default=0.0)
    verdict = Column(String(50), default="INCONCLUSIVE")
    pipeline_version = Column(String(50), default="0.1.0")
    created_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)

    tender = relationship("Tender", back_populates="verification_runs")
    observations = relationship("Observation", back_populates="verification_run", cascade="all, delete-orphan")
    evidence = relationship("Evidence", back_populates="verification_run", cascade="all, delete-orphan")

class Evidence(Base):
    __tablename__ = "evidence"

    id = Column(Integer, primary_key=True, index=True)
    verification_id = Column(Integer, ForeignKey("verification_runs.id"), nullable=False)
    type = Column(String(50), nullable=False) # CLAIM, OBSERVATION, INFERENCE
    title = Column(String(255), default="Evidence Item")
    description = Column(Text, nullable=False)
    source_uri = Column(String(1000), nullable=True)
    imagery_id = Column(String(200), nullable=True)
    geom_geojson = Column(JSON, nullable=True)
    metadata_json = Column(JSON, default=dict)

    verification_run = relationship("VerificationRun", back_populates="evidence")

class PinCorrectionReview(Base):
    """
    Review table for user-corrected and snapped pins.
    Anti-poisoning guard: Corrections are stored with status='pending_review'
    and are NOT admitted to training until manually reviewed.
    """
    __tablename__ = "pin_correction_reviews"

    id = Column(Integer, primary_key=True, index=True)
    tender_id = Column(Integer, ForeignKey("tenders.id"), nullable=False)
    original_lat = Column(Float, nullable=False)
    original_lon = Column(Float, nullable=False)
    corrected_lat = Column(Float, nullable=False)
    corrected_lon = Column(Float, nullable=False)
    user = Column(String(100), default="anonymous_user")
    method = Column(String(100), default="manual_drag") # manual_drag, overpass_candidate, local_patch_classifier
    timestamp = Column(DateTime, default=datetime.utcnow)
    status = Column(String(50), default="pending_review") # pending_review, approved, rejected
    reviewed_at = Column(DateTime, nullable=True)
    metadata_json = Column(JSON, default=dict)

class AuditShadowLog(Base):
    """
    Divergence Logging & Audit Store for the parallel Shadow ML pipeline.
    Stores physical feature vectors, rule scores, LightGBM probability,
    and divergence delta to flag anomalous or high-divergence records for L3/L4 review.
    """
    __tablename__ = "audit_shadow_logs"

    id = Column(Integer, primary_key=True, index=True)
    tender_id = Column(Integer, ForeignKey("tenders.id"), nullable=False, index=True)
    feature_vector = Column(JSON, nullable=False)
    rule_score = Column(Float, nullable=False)
    rule_verdict = Column(String(50), nullable=False)
    gemini_called = Column(Integer, default=0)
    ml_probability = Column(Float, nullable=True)
    divergence_delta = Column(Float, nullable=True, index=True)
    requires_auditor_review = Column(Integer, default=0, index=True)
    model_version = Column(String(100), default="lightgbm-shadow-v0.1.0-cold")
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)

