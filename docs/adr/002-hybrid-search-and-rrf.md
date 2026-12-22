# ADR-002: Hybrid Search (`pgvector` + `tsvector`) with Reciprocal Rank Fusion & Deterministic RBAC Pre-Filtering

- **Status:** Accepted (2026-12-22)
- **Deciders:** Ravinder Singh (Lead AI Solutions Architect)
- **Context:**
  In enterprise B2B SaaS and Cloud Observability support workflows, pure semantic (vector-only) search frequently fails when users reference exact identifiers—such as order IDs (`ORD-8821`), policy override codes (`ACME-OVR-99`), SKU numbers, or error codes (`ERR-904B`). Dense floating-point embeddings compress semantic meaning and often blur exact alphanumeric tokens, returning topically similar but factually incorrect chunks.

  Additionally, introducing a dedicated external vector database (e.g., Pinecone or Weaviate) creates a dual-write synchronization problem: when a tenant's RBAC permissions change or a document is revoked, stale chunks can remain searchable in the vector store.

- **Decision:**
  1. **Unified ACID Store (`PostgreSQL 16` + `pgvector`):** Store relational metadata (`tenant_id`, `allowed_roles`), `768`-dim Google Gemini embeddings (`gemini-embedding-001`), and a persisted generated `tsvector` column (`search_vector`) in the same `knowledge_chunks` table.
  2. **Hybrid Retrieval via Reciprocal Rank Fusion (RRF):** Execute two parallel CTE scans inside a single SQL round-trip:
     - **Semantic Scan:** `pgvector` HNSW index (`vector_cosine_ops`, `m=16`, `ef_construction=64`) to capture intent and paraphrased questions.
     - **Keyword Scan:** PostgreSQL GIN index on `search_vector` (`plainto_tsquery` + `ts_rank_cd`) to capture exact IDs, codes, and rare domain terms.
     - **Rank Merging:** Combine top-20 candidates from each scan using RRF ($k = 60$):
       $$\text{RRF Score}(d) = \frac{1}{60 + \text{rank}_{\text{vector}}(d)} + \frac{1}{60 + \text{rank}_{\text{keyword}}(d)}$$
  3. **Deterministic RBAC Pre-Filtering:** Apply `WHERE tenant_id = :tenant_id AND :user_role = ANY(allowed_roles)` (accelerated by B-Tree + GIN indexes) inside both CTEs _before_ chunks are ranked or passed to the LLM context window.

- **Alternatives Considered:**
  - **Vector-Only Search (`pgvector` without `tsvector`):** Rejected because exact-match failures on order numbers, error codes, and SLA clause IDs degrade retrieval accuracy in enterprise support.
  - **Dedicated Vector Database (Pinecone / Qdrant):** Rejected for the core deployment to avoid dual-write sync bugs, extra network hops, and additional SaaS billing when PostgreSQL handles both relational RBAC and hybrid search in one transaction.

- **Consequences & Trade-offs:**
  - **Positive:** High recall on both natural-language questions and exact identifiers; atomic RBAC enforcement with zero cross-tenant drift; single database to back up and deploy (Docker locally, Neon/RDS in production).
  - **Negative / Mitigation:** At very large scale (tens of millions of chunks across thousands of tenants), HNSW filtered scans can suffer from post-filtering overhead and higher memory usage.
    - _Scale Path:_ Partition `knowledge_chunks` by `tenant_id` (or enable iterative index scans in newer `pgvector` releases) and pair with Redis semantic caching to absorb ~70%+ of repeated FAQ queries before they hit PostgreSQL.

- **Verification:**
  - Confirm index usage with `EXPLAIN ANALYZE` in PostgreSQL across `idx_kc_allowed_roles_gin`, `idx_kc_search_vector_gin`, and `idx_kc_embedding_hnsw`.
  - Validate tenant and role isolation by querying `acme-internal-999` with a `customer` JWT and verifying zero restricted rows are returned.
