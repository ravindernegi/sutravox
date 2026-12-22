from datetime import datetime
from sqlalchemy import (
    Column,
    String,
    Integer,
    Float,
    Text,
    DateTime,
    Computed,
    Index,
)
from sqlalchemy.dialects.postgresql import ARRAY, TSVECTOR
from pgvector.sqlalchemy import Vector
from app.db.session import Base


class KnowledgeChunk(Base):
    """Multi-tenant Hybrid RAG chunk store with deterministic RBAC pre-filtering."""
    __tablename__ = "knowledge_chunks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tenant_id = Column(String(64), nullable=False, index=True)
    doc_id = Column(String(128), nullable=False)
    title = Column(String(256), nullable=False)
    content = Column(Text, nullable=False)

    # Roles permitted to retrieve this chunk (e.g., ['customer', 'support_agent', 'billing_admin'])
    allowed_roles = Column(ARRAY(String(32)), nullable=False)

    # 768-dim Google Gemini embedding (gemini-embedding-001)
    embedding = Column(Vector(768), nullable=False)

    # Auto-generated PostgreSQL full-text search vector for exact keyword/ID matching
    search_vector = Column(
        TSVECTOR,
        Computed("to_tsvector('english', coalesce(title, '') || ' ' || coalesce(content, ''))", persisted=True),
    )

    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        Index("idx_kc_allowed_roles_gin", "allowed_roles", postgresql_using="gin"),
        Index("idx_kc_search_vector_gin", "search_vector", postgresql_using="gin"),
        Index(
            "idx_kc_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


class IdempotencyLedger(Base):
    """Guarantees exactly-once execution for AWS SQS -> Lambda post-call actions."""
    __tablename__ = "idempotency_ledger"

    idempotency_key = Column(String(256), primary_key=True)
    tenant_id = Column(String(64), nullable=False, index=True)
    action_type = Column(String(64), nullable=False)
    status = Column(String(32), default="COMPLETED")  # PROCESSING | COMPLETED | FAILED
    amount_usd = Column(Float, nullable=True)
    processed_at = Column(DateTime, default=datetime.utcnow)