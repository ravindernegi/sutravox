# ADR-004: Stateful LangGraph Orchestration, Durable HITL Approval Gates & FastMCP Tool Isolation

* **Status:** Accepted (2026-12-27)
* **Deciders:** Ravinder Singh (Lead AI Solutions Architect)
* **Context:**
  Enterprise B2B support and operations agents cannot rely on stateless request/response LLM calls or in-memory conversation dictionaries for multi-step workflows that trigger real financial mutations (e.g., refunds > $50 USD). Three production failure modes must be solved:
  1. **Volatile State:** In-memory agent state disappears when containers restart, autoscale, or redeploy while waiting hours for a human supervisor to approve an action.
  2. **Unsupervised High-Risk Side Effects:** Allowing an LLM to autonomously invoke write APIs or rely on prompt-based warnings risks unauthorized refunds and duplicate mutations on retry.
  3. **Flat Token Spend & Coupled Tools:** Routing every routine status check to a heavyweight reasoning model inflates inference costs, while hard-coding CRM/SQS logic directly inside prompts creates brittle tool contracts.

* **Decision:**
  1. **Durable Thread Persistence (`LangGraph` + `PostgresSaver`):**
     Compile the `SutraVoxState` workflow with `PostgresSaver` backed by the existing PostgreSQL 16 database (`sutravox_db`), scoping every thread key by tenant (`f"{ctx.tenant_id}:{req.thread_id}"`) so paused runs survive server restarts and can be resumed by any API worker.
  2. **Deterministic Policy-as-Code Gate (`interrupt()` + `Command(resume=...)`):**
     Enforce a deterministic ABAC check inside the `policy_gate` node—any refund request exceeding `$50 USD` initiated by a non-`billing_admin` role calls `interrupt()`, suspending execution and persisting the waiting checkpoint in PostgreSQL. Only an authenticated `billing_admin` can invoke `POST /agent/resume` with `Command(resume={"approved": bool})` to continue the graph.
  3. **Separate "Decide" from "Act" with Idempotent Side Effects:**
     Keep `policy_gate` (decision) in a distinct graph node from `execute_and_respond` (action). Because LangGraph replays the interrupted node from the top on resume, isolating side effects ensures AWS SQS refund jobs are enqueued only after approval, protected by deterministic idempotency keys (`{tenant_id}:{session_id}:{order_id}:refund`).
  4. **FastMCP Tool Layer (`tools_server.py`):**
     Encapsulate deterministic read/write operations (`get_order_status`, `enqueue_refund_action`) behind FastMCP `@mcp.tool()` definitions with strict tenant scoping, decoupling business integrations from LLM prompt logic.
  5. **Tiered Gemini Model Router (`router.py`):**
     Classify incoming requests before invoking the LLM—routing routine FAQs/lookups to `tier1_fast` and escalating complex disputes, overrides, or refunds > `$50` to `tier2_reasoning` (configured via `.env` using `gemini-3.5-flash-lite`).

* **Alternatives Considered:**
  * **In-Memory Checkpointer (`InMemorySaver`):** Rejected for production paths because process restarts wipe pending supervisor approvals and prevent multi-worker horizontal scaling.
  * **Prompt-Only Confirmation (*"Ask the user if they are sure"*):** Rejected because probabilistic instructions do not provide an enforceable RBAC/ABAC boundary or durable pause/resume lifecycle.
  * **Synchronous CRM Write Inside the Agent Loop:** Rejected to avoid blocking user latency on third-party API calls and to preserve retry isolation via AWS SQS + DLQ.

* **Consequences & Trade-offs:**
  * **Positive:** Paused workflows survive restarts; unauthorized high-value refunds are blocked deterministically; tool schemas remain reusable across LangGraph and external MCP clients; side effects are separated from decision nodes and protected by idempotency keys.
  * **Negative / Mitigation:** Nodes containing `interrupt()` re-execute code prior to the `interrupt()` call upon resume.
    * *Mitigation:* Keep all pre-interrupt logic strictly pure/read-only and place mutations strictly inside the downstream `execute_and_respond` node.

* **Verification:**
  * **Pause Check:** Call `POST /agent/run` as `support_agent` with `requested_refund_usd: 120` on `ORD-8821` → confirm response returns `PAUSED_FOR_HITL` with the interrupt payload saved in PostgreSQL.
  * **Resume & Queue Check:** Call `POST /agent/resume` as `billing_admin` with `approved: true` → confirm response returns `RESUMED_AND_COMPLETED`, `RefundApprovalCard`, and `QUEUED_TO_SQS` with `idempotency_key: "acme_saas:sess-102:ORD-8821:refund"`.