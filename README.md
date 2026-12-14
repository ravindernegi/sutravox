# SutraVox — Governed, Low-Latency Enterprise Voice & Agentic Support Platform

**SutraVox** is a multi-tenant **AI Solutions Architect Reference Platform** built to solve the last-mile trust, latency, and unit-economics bottlenecks that stall enterprise agentic AI pilots in production.

> <!-- **Live Showcase & Architecture Walkthrough:**  [ravindernegi.com/sutravox](https://ravindernegi.com/sutravox) *(Deployment is pending)* -->

---

## 🎯 Business Problems Solved (Why SutraVox Exists)

| Enterprise Bottleneck | How Naive AI Demos Fail | How **SutraVox** Solves It |
| :--- | :--- | :--- |
| **1. Cross-Tenant Data Leaks & Prompt Injection** | Relying on system prompts (*"Don't show admin rules to customers"*) fails against prompt injection. | Enforces **deterministic RBAC & ABAC outside the LLM** via signed JWT claims (`tenant_id`, `role`), FastAPI Dependency Injection, and mandatory SQL pre-filtering inside PostgreSQL (`pgvector` + `tsvector`) before chunks enter the model context. |
| **2. High Voice Latency & Clunky Chat UX** | Sequential STT → LLM → TTS loops lag by 2.5–4 seconds, and text bots dump walls of raw markdown. | Streams real-time Voice audio (WebSockets) and Server-Sent Events (SSE) targeting **< 800ms Time-to-First-Byte (TTFB)** while emitting structured JSON payloads that render interactive **Next.js Generative UI cards**. |
| **3. Runaway LLM & Voice Token Bills (AI FinOps)** | Routing routine *"Where is my order?"* queries through frontier reasoning models drains API budgets. | Implements a **Tiered Model Router** (routing ~75% of routine FAQs to `gemini-2.5-flash-lite` and escalating only complex disputes to reasoning models) paired with **Redis Semantic Caching** (<50ms repeat hits at near-$0 token cost), reducing inference spend by ~60%. |
| **4. Rogue Autonomous Actions** | Enterprises refuse to let AI agents issue high-value refunds or mutate CRM/billing systems unsupervised. | Wraps LangGraph + FastMCP tool execution in **Policy-as-Code ABAC + Human-in-the-Loop (HITL) checkpoints**—auto-executing low-risk tasks (`<= $50`) while pausing high-risk refunds in durable PostgreSQL checkpoints for supervisor approval. |
| **5. Slow & Fragile Legacy CRM Integrations** | Blocking live voice calls on slow CRM/ERP APIs causes timeouts, and network retries risk duplicate refunds. | Decouples live user interactions from slow post-call CRM writes via an asynchronous **AWS SQS + Dead Letter Queue (DLQ) + EventBridge + idempotent Lambda** pipeline. |

---

## 🏗️ System Architecture

```text
┌────────────────────────────────────┐      JWT + WSS / SSE      ┌──────────────────────────────────────────────┐
│   Customer & Supervisor Portal     │ ◄───────────────────────► │      FastAPI + LangGraph AI Engine           │
│   (Next.js TypeScript + GenUI)     │                           │  • Tiered Gemini Router + Redis Cache        │
│   • Embeddable Voice/Chat Widget   │                           │  • Hybrid RAG (pgvector + tsvector RRF)      │
│   • /architect-console (FinOps)    │                           │  • FastMCP Tools + HITL Approval Gate        │
└────────────────────────────────────┘                           └──────────────────────┬───────────────────────┘
                                                                                        │
┌────────────────────────────────────┐      Async SQS Event                             │
│   AWS SQS + DLQ + EventBridge      │ ◄────────────────────────────────────────────────┘
│   + Idempotent Lambda Worker       │ ──► Safely syncs CRM tickets, refunds & audit logs
└────────────────────────────────────┘
