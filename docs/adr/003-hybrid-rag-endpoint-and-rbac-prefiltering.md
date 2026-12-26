# ADR-003: Single Round-Trip Hybrid RAG API & JWT-Scoped RBAC Pre-Filtering

* **Status:** Accepted (2026-12-26)
* **Deciders:** Ravinder Singh (Lead AI Solutions Architect)
* **Context:**
  When exposing a RAG retrieval endpoint (`POST /rag/search`) to multi-tenant B2B SaaS clients, accepting `tenant_id` or `role` inside the HTTP JSON request body allows trivial spoofing, while filtering retrieved chunks in Python *after* vector search risks leaking restricted documents into the top-k candidate pool.
* **Decision:**
  1. **Zero-Trust Identity Extraction:** Derive `tenant_id` and `role` exclusively from the cryptographically verified JWT via FastAPI Dependency Injection (`Depends(get_current_tenant)`). The request payload only accepts `query` and `top_k`.
  2. **Database-Layer Pre-Filtering in Both CTEs:** Execute `WHERE tenant_id = :tenant_id AND :user_role = ANY(allowed_roles)` inside both the `vector_search` (`pgvector` cosine distance `<=>`) and `keyword_search` (`tsvector` + `plainto_tsquery`) CTEs *before* Reciprocal Rank Fusion (`k = 60`) runs.
  3. **Single SQL Round-Trip:** Fuse both CTEs via `FULL OUTER JOIN` in PostgreSQL to return `vector_rank`, `keyword_rank`, `cosine_similarity`, and `rrf_score` in one query, minimizing network latency and keeping retrieval explainable for observability and evals.
* **Consequences:**
  * **Positive:** Eliminates cross-tenant and role-escalation leaks at the SQL engine layer; keeps retrieval latency low with a single round-trip; surfaces transparent RRF diagnostics for debugging and golden-dataset evaluations.
  * **Negative / Mitigation:** Requests missing the `Authorization` header are rejected (`422` / `401`) at the API boundary, requiring client widgets and curl tests to mint/attach a valid Bearer JWT first.
* **Verification:**
  * Run the 4 verification commands in `docs/003.md` covering `customer` RBAC blocking, `billing_admin` RRF ranking, `nova_d2c` cross-tenant isolation, and unauthenticated rejection.