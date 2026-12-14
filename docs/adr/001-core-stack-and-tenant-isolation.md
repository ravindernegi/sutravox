# ADR-001: Multi-Tenant Isolation, Unified Vector Store & Async Event Pipeline (SutraVox)

* **Status:** Accepted (2026-12-14)
* **Context:** Enterprise B2B Voice & Support agents fail when probabilistic LLM prompts are trusted for access control, or when synchronous voice/chat turns block on slow third-party CRM writes.
* **Decisions:**
  1. **Next.js (UI/BFF) + Python FastAPI (AI Sidecar):** Keeps Generative UI, Voice WebSockets, and SSE streaming responsive in TypeScript while isolating LangGraph, FastMCP, and Hybrid RAG in async Python.
  2. **PostgreSQL 16 + `pgvector` as Unified Store:** Enforces deterministic RBAC (`tenant_id` + `allowed_roles`) via SQL pre-filtering before document chunks enter the LLM context window.
  3. **AWS SQS + Dead Letter Queue (DLQ) + Idempotent Lambda:** Decouples post-call CRM/ticket mutations from live user latency with 3-retry fault tolerance and idempotency keys.

