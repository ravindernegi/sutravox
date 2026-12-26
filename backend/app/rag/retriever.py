import os
from typing import Any
from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.orm import Session
from langchain_google_genai import GoogleGenerativeAIEmbeddings

load_dotenv()

_embedder: GoogleGenerativeAIEmbeddings | None = None


def get_embedder() -> GoogleGenerativeAIEmbeddings:
    global _embedder
    if _embedder is None:
        _embedder = GoogleGenerativeAIEmbeddings(
            model=os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001"),
            output_dimensionality=768,
        )
    return _embedder


HYBRID_RRF_SQL = text("""
WITH vector_search AS (
    SELECT
        id,
        doc_id,
        title,
        content,
        allowed_roles,
        1 - (embedding <=> CAST(:query_embedding AS vector)) AS cosine_similarity,
        ROW_NUMBER() OVER (ORDER BY embedding <=> CAST(:query_embedding AS vector)) AS rank_ix
    FROM knowledge_chunks
    WHERE tenant_id = :tenant_id
      AND :user_role = ANY(allowed_roles)
    ORDER BY embedding <=> CAST(:query_embedding AS vector)
    LIMIT :candidate_k
),
keyword_search AS (
    SELECT
        id,
        doc_id,
        title,
        content,
        allowed_roles,
        ts_rank_cd(search_vector, plainto_tsquery('english', :query_text)) AS keyword_score,
        ROW_NUMBER() OVER (
            ORDER BY ts_rank_cd(search_vector, plainto_tsquery('english', :query_text)) DESC
        ) AS rank_ix
    FROM knowledge_chunks
    WHERE tenant_id = :tenant_id
      AND :user_role = ANY(allowed_roles)
      AND search_vector @@ plainto_tsquery('english', :query_text)
    ORDER BY keyword_score DESC
    LIMIT :candidate_k
)
SELECT
    COALESCE(v.id, k.id) AS id,
    COALESCE(v.doc_id, k.doc_id) AS doc_id,
    COALESCE(v.title, k.title) AS title,
    COALESCE(v.content, k.content) AS content,
    COALESCE(v.allowed_roles, k.allowed_roles) AS allowed_roles,
    v.rank_ix AS vector_rank,
    k.rank_ix AS keyword_rank,
    ROUND(COALESCE(v.cosine_similarity, 0)::numeric, 4) AS cosine_similarity,
    ROUND(
        (COALESCE(1.0 / (:rrf_k + v.rank_ix), 0.0) +
         COALESCE(1.0 / (:rrf_k + k.rank_ix), 0.0))::numeric,
        6
    ) AS rrf_score
FROM vector_search v
FULL OUTER JOIN keyword_search k ON v.id = k.id
ORDER BY rrf_score DESC
LIMIT :top_k;
""")


def hybrid_search(
    db: Session,
    tenant_id: str,
    user_role: str,
    query_text: str,
    top_k: int = 3,
    candidate_k: int = 20,
    rrf_k: int = 60,
) -> list[dict[str, Any]]:
    """Executes RBAC-filtered Hybrid Search (pgvector + tsvector RRF) in one SQL round-trip."""
    query_vec = get_embedder().embed_query(query_text)
    vec_literal = "[" + ",".join(f"{x:.8f}" for x in query_vec) + "]"

    rows = db.execute(
        HYBRID_RRF_SQL,
        {
            "tenant_id": tenant_id,
            "user_role": user_role,
            "query_text": query_text,
            "query_embedding": vec_literal,
            "candidate_k": candidate_k,
            "top_k": top_k,
            "rrf_k": rrf_k,
        },
    ).mappings().all()

    return [dict(r) for r in rows]
