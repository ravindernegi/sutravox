import os
import re
from dotenv import load_dotenv
from psycopg_pool import ConnectionPool
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import interrupt

from app.agent.state import SutraVoxState
from app.agent.router import select_model_tier
from app.db.session import SessionLocal
from app.rag.retriever import hybrid_search
from app.mcp_server.tools_server import get_order_status, enqueue_refund_action

load_dotenv()

RAW_DB_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://sutra_user:sutra_password@localhost:5432/sutravox_db",
).replace("postgresql+psycopg://", "postgresql://")

_pool = ConnectionPool(conninfo=RAW_DB_URL, max_size=5, kwargs={"autocommit": True})
checkpointer = PostgresSaver(_pool)
checkpointer.setup()


def retrieve_and_lookup(state: SutraVoxState) -> SutraVoxState:
    """Node 1: Enforces RBAC Hybrid RAG + extracts optional order_id via MCP tool."""
    db = SessionLocal()
    try:
        chunks = hybrid_search(
            db=db,
            tenant_id=state["tenant_id"],
            user_role=state["user_role"],
            query_text=state["user_query"],
            top_k=3,
        )
    finally:
        db.close()

    order_id = state.get("order_id")
    if not order_id:
        match = re.search(r"ORD-\d+", state["user_query"].upper())
        order_id = match.group(0) if match else None

    order_data = get_order_status(state["tenant_id"], order_id) if order_id else None
    tier, _ = select_model_tier(state["user_query"], state.get("requested_refund_usd"))

    gen_ui = None
    if order_data and order_data.get("found"):
        gen_ui = {"component": "OrderStatusCard", "props": order_data}

    return {
        "rag_context": chunks,
        "order_id": order_id,
        "order_data": order_data,
        "model_tier": tier,
        "gen_ui_card": gen_ui,
    }


def policy_gate(state: SutraVoxState) -> SutraVoxState:
    """Node 2: Deterministic ABAC gate. Pauses with LangGraph interrupt() for refunds > $50."""
    amount = state.get("requested_refund_usd")
    if amount is None or amount <= 0:
        return {"hitl_required": False}

    if amount > 50.0 and state["user_role"] != "billing_admin":
        decision = interrupt(
            {
                "reason": f"ABAC Policy: Refund of ${amount} exceeds $50 autonomous limit.",
                "order_id": state.get("order_id"),
                "tenant_id": state["tenant_id"],
                "requested_role": "billing_admin",
            }
        )
        approved = bool(decision.get("approved", False))
        return {
            "hitl_required": True,
            "hitl_approved": approved,
            "gen_ui_card": {
                "component": "RefundApprovalCard",
                "props": {"order_id": state.get("order_id"), "amount_usd": amount, "approved": approved},
            },
        }

    return {"hitl_required": False, "hitl_approved": True}


def execute_and_respond(state: SutraVoxState) -> SutraVoxState:
    """Node 3: Executes approved SQS refund tool and synthesizes grounded Gemini response."""
    amount = state.get("requested_refund_usd")
    action_result = None

    if amount and amount > 0:
        if state.get("hitl_approved") is False:
            action_result = {"status": "REJECTED_BY_SUPERVISOR"}
        else:
            action_result = enqueue_refund_action(
                tenant_id=state["tenant_id"],
                session_id=state["thread_id"],
                order_id=state.get("order_id") or "ORD-UNKNOWN",
                amount_usd=amount,
            )

    _, llm = select_model_tier(state["user_query"], amount)
    context_text = "\n".join(f"- [{c['doc_id']}] {c['title']}: {c['content']}" for c in state.get("rag_context", []))
    prompt = (
        f"You are SutraVox, an enterprise support agent for tenant '{state['tenant_id']}'.\n"
        f"User Query: {state['user_query']}\n"
        f"Authorized Policy Context:\n{context_text or 'None'}\n"
        f"Order Lookup: {state.get('order_data')}\n"
        f"Refund Action Result: {action_result}\n"
        "Respond concisely in 2-3 sentences using only the facts above."
    )
    answer = llm.invoke(prompt).content
    return {"action_result": action_result, "final_answer": str(answer)}


def build_agent_graph():
    builder = StateGraph(SutraVoxState)
    builder.add_node("retrieve_and_lookup", retrieve_and_lookup)
    builder.add_node("policy_gate", policy_gate)
    builder.add_node("execute_and_respond", execute_and_respond)

    builder.add_edge(START, "retrieve_and_lookup")
    builder.add_edge("retrieve_and_lookup", "policy_gate")
    builder.add_edge("policy_gate", "execute_and_respond")
    builder.add_edge("execute_and_respond", END)
    return builder.compile(checkpointer=checkpointer)


sutravox_agent = build_agent_graph()