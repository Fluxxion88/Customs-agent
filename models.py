from sqlalchemy import (
    Boolean, Column, Float, ForeignKey, Integer, LargeBinary, String, Text, TIMESTAMP,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSON
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from pgvector.sqlalchemy import Vector

from database import Base


class Run(Base):
    __tablename__ = "runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    created_at = Column(TIMESTAMP, server_default=func.now())
    source_filename = Column(String(500))
    items_count = Column(Integer)
    prompt_version = Column(String(20))
    code_base = Column(String(10))  # 'ru' or 'eu'
    status = Column(String(20))     # 'in_progress' / 'completed' / 'failed'
    headers = Column(JSON, nullable=True)
    original_output_path = Column(String(1000), nullable=True)
    original_xlsx_data = Column(LargeBinary, nullable=True)   # BLOB of source xlsx
    original_xlsx_size = Column(Integer, nullable=True)        # bytes

    items = relationship("Item", backref="run")


class Item(Base):
    __tablename__ = "items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(Integer, ForeignKey("runs.id"), index=True)
    item_idx = Column(Integer)
    shipment_id = Column(String(100), index=True, nullable=True)
    product_name = Column(String(1000), nullable=True)
    product_brand = Column(String(255), nullable=True)
    product_attrs = Column(JSON, nullable=True)
    site_url = Column(String(2000), nullable=True)
    site_summary = Column(Text, nullable=True)
    agent_code = Column(String(20))
    agent_confidence = Column(String(20))
    agent_color = Column(String(20), nullable=True)
    phase3_data = Column(JSON, nullable=True)
    phase4_data = Column(JSON, nullable=True)
    phase45_used = Column(Boolean, default=False)
    phase45_data = Column(JSON, nullable=True)
    raw_data = Column(JSON, nullable=True)
    last_edited_at = Column(TIMESTAMP, nullable=True)
    is_reviewed = Column(Boolean, default=False, nullable=False)

    corrections = relationship("Correction", backref="item")


class CorrectionUpload(Base):
    __tablename__ = "correction_uploads"

    id = Column(Integer, primary_key=True)
    filename = Column(String(500), nullable=False)
    saved_path = Column(String(1000))
    uploaded_at = Column(TIMESTAMP, server_default=func.now())
    rows_total = Column(Integer, default=0)
    rows_matched = Column(Integer, default=0)
    rows_changed = Column(Integer, default=0)
    rows_unmatched = Column(Integer, default=0)
    notes = Column(Text)
    xlsx_data = Column(LargeBinary, nullable=True)  # BLOB of corrections xlsx
    xlsx_size = Column(Integer, nullable=True)       # bytes


class Correction(Base):
    __tablename__ = "corrections"

    id = Column(Integer, primary_key=True, autoincrement=True)
    item_id = Column(Integer, ForeignKey("items.id"), index=True)
    run_id = Column(Integer, ForeignKey("runs.id"), index=True)
    upload_id = Column(Integer, ForeignKey("correction_uploads.id"), nullable=True, index=True)
    igor_code = Column(String(20))
    was_changed = Column(Boolean)
    corrected_at = Column(TIMESTAMP, server_default=func.now())
    corrected_filename = Column(String(500))
    notes = Column(Text, nullable=True)

    # --- Denormalized fields for RAG/analysis (B.1) ---
    code_agent = Column(String(20), nullable=True)           # finalize agent_code at the moment of correction
    item_name = Column(String(1000), nullable=True)           # denorm item.product_name
    item_url = Column(String(2000), nullable=True)            # denorm item.site_url
    cls_code = Column(String(20), nullable=True)              # phase3_data.code
    ver_code = Column(String(20), nullable=True)              # phase4_data.verify_code
    dec_code = Column(String(20), nullable=True)              # phase45_data.code (if phase45_used)
    agent_color = Column(String(20), nullable=True)           # denorm item.agent_color
    embedding_status = Column(String(20), nullable=False, default="pending", server_default="pending")
    embedding = Column(Vector(1536), nullable=True)


class AnalysisReport(Base):
    __tablename__ = "analysis_reports"

    id = Column(Integer, primary_key=True, autoincrement=True)
    created_at = Column(TIMESTAMP, server_default=func.now())
    corrections_analyzed = Column(Integer)
    report_md = Column(Text)
    llm_model = Column(String(100))
    prompt_versions_covered = Column(JSON)


class ExpertFeedback(Base):
    __tablename__ = "expert_feedback"

    id = Column(Integer, primary_key=True, autoincrement=True)
    created_at = Column(TIMESTAMP, server_default=func.now())
    note = Column(Text, nullable=False)

    files = relationship("ExpertFeedbackFile", backref="feedback", cascade="all, delete-orphan")


class ExpertFeedbackFile(Base):
    __tablename__ = "expert_feedback_files"

    id = Column(Integer, primary_key=True, autoincrement=True)
    feedback_id = Column(Integer, ForeignKey("expert_feedback.id"), index=True)
    filename = Column(String(500), nullable=False)
    file_data = Column(LargeBinary, nullable=False)
    file_size = Column(Integer, nullable=True)
    uploaded_at = Column(TIMESTAMP, server_default=func.now())


class ExaCache(Base):
    __tablename__ = "exa_cache"

    id = Column(Integer, primary_key=True, autoincrement=True)
    cache_key = Column(String(64), nullable=False, unique=True)
    query_text = Column(Text, nullable=True)
    response_data = Column(JSON, nullable=False)
    fields_extracted = Column(JSON, nullable=True)
    created_at = Column(TIMESTAMP, server_default=func.now(), nullable=False)
    expires_at = Column(TIMESTAMP, nullable=False)
    hit_count = Column(Integer, nullable=False, default=1, server_default="1")


class AccuracySnapshot(Base):
    __tablename__ = "accuracy_snapshots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(Integer, ForeignKey("runs.id"), nullable=True, unique=True, index=True)
    snapshot_date = Column(TIMESTAMP, nullable=True)
    filename = Column(String(500), nullable=True)
    total_items = Column(Integer, default=0)
    green_count = Column(Integer, default=0)
    green_changed = Column(Integer, default=0)
    yellow_count = Column(Integer, default=0)
    yellow_changed = Column(Integer, default=0)
    accuracy_pct = Column(Float, nullable=True)
    is_manual = Column(Boolean, default=False, server_default="false")
    created_at = Column(TIMESTAMP, server_default=func.now())


class GroupReliability(Base):
    __tablename__ = "group_reliability"

    id = Column(Integer, primary_key=True, autoincrement=True)
    position = Column(String(4), nullable=False)       # first 4 digits of the TN VED code
    code_base = Column(String(10), nullable=False)     # 'ru' / 'eu'
    green_total = Column(Integer, nullable=False, default=0, server_default="0")
    green_changed = Column(Integer, nullable=False, default=0, server_default="0")
    survival_rate = Column(Float, nullable=True)
    verdict = Column(String(10), nullable=True)        # 'trust' / 'hold'
    sample_size = Column(Integer, nullable=False, default=0, server_default="0")
    updated_at = Column(TIMESTAMP, server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("position", "code_base", name="uq_group_reliability_pos_cb"),
    )
