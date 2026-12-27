import os
import asyncio
import json
from dotenv import load_dotenv
import boto3
import jwt
from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from app.core.security import SECRET_KEY, TenantContext, get_current_tenant, require_roles
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.rag.retriever import hybrid_search
from langgraph.types import Command
from app.agent.graph import sutravox_agent

load_dotenv(dotenv_path="../.env")

app = FastAPI(title="SutraVox AI & Orchestration Engine", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "https://ravindernegi.com"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Uses Floci locally when AWS_ENDPOINT_URL is set, and real AWS when cleared
sqs = boto3.client(
    "sqs",
    region_name=os.getenv("AWS_REGION", "ap-south-1"),
    endpoint_url=os.getenv("AWS_ENDPOINT_URL") or None,
)
QUEUE_URL = os.getenv(
    "SQS_QUEUE_URL",
    "http://localhost:4566/000000000000/sutravox-postcall-queue",
)

class DevTokenRequest(BaseModel):
    user_id: str = "usr_101"
    tenant_id: str = "acme_saas"
    role: str = "support_agent"

class RefundActionRequest(BaseModel):
    session_id: str
    order_id: str
    amount_usd: float

@app.post("/auth/dev-token")
def issue_dev_token(req: DevTokenRequest):
    """Mints test JWTs so you can test multi-tenant RBAC live."""
    token = jwt.encode(req.model_dump(), SECRET_KEY, algorithm="HS256")
    return {"access_token": token, "claims": req.model_dump()}

@app.get("/agent/stream")
async def stream_agent_response(
    query: str,
    ctx: TenantContext = Depends(get_current_tenant),
):
    """SSE endpoint streaming tenant-scoped trace + Generative UI card payload."""
    async def event_generator():
        steps = [
            {"type": "trace", "step": f"Verified tenant={ctx.tenant_id}, role={ctx.role}"},
            {"type": "trace", "step": f"Enforcing SQL RBAC pre-filter: allowed_roles @> ['{ctx.role}']"},
            {"type": "token", "content": f"SutraVox ready for {ctx.tenant_id}. Checking: '{query}'... "},
            {"type": "gen_ui", "component": "OrderStatusCard", "props": {"order_id": "ORD-8821", "status": "In Transit"}},
        ]
        for item in steps:
            yield f"data: {json.dumps(item)}\n\n"
            await asyncio.sleep(0.3)
        yield "data: [DONE]\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")

@app.post("/actions/refund")
def trigger_post_call_refund(
    req: RefundActionRequest,
    ctx: TenantContext = Depends(require_roles(["support_agent", "billing_admin"])),
):
    """Combines RBAC + ABAC ($50 threshold) + Idempotent AWS SQS queuing."""
    if req.amount_usd > 50.0 and ctx.role != "billing_admin":
        return {
            "status": "PAUSED_FOR_HITL",
            "reason": f"ABAC Policy: Refunds > $50 require 'billing_admin' approval (current role: {ctx.role}).",
        }

    idem_key = f"{ctx.tenant_id}:{req.session_id}:{req.order_id}:refund"
    msg = {
        "idempotency_key": idem_key,
        "tenant_id": ctx.tenant_id,
        "action_type": "EXECUTE_REFUND",
        "payload": req.model_dump(),
    }
    res = sqs.send_message(QueueUrl=QUEUE_URL, MessageBody=json.dumps(msg))
    return {"status": "QUEUED_TO_SQS", "sqs_message_id": res["MessageId"], "idempotency_key": idem_key}

class RagSearchRequest(BaseModel):
    query: str
    top_k: int = 3

@app.post("/rag/search")
def search_knowledge_base(
    req: RagSearchRequest,
    ctx: TenantContext = Depends(get_current_tenant),
    db: Session = Depends(get_db),
):
    """JWT-scoped Hybrid RAG search (pgvector + tsvector merged via RRF)."""
    results = hybrid_search(
        db=db,
        tenant_id=ctx.tenant_id,
        user_role=ctx.role,
        query_text=req.query,
        top_k=req.top_k,
    )
    return {
        "tenant_id": ctx.tenant_id,
        "role": ctx.role,
        "query": req.query,
        "count": len(results),
        "results": results,
    }


class AgentRunRequest(BaseModel):
    thread_id: str
    query: str
    order_id: str | None = None
    requested_refund_usd: float | None = None


class AgentResumeRequest(BaseModel):
    thread_id: str
    approved: bool


@app.post("/agent/run")
def run_agent(
    req: AgentRunRequest,
    ctx: TenantContext = Depends(get_current_tenant),
):
    """Runs stateful LangGraph workflow with Postgres checkpointing and HITL interrupts."""
    config = {"configurable": {"thread_id": f"{ctx.tenant_id}:{req.thread_id}"}}
    result = sutravox_agent.invoke(
        {
            "thread_id": req.thread_id,
            "tenant_id": ctx.tenant_id,
            "user_role": ctx.role,
            "user_query": req.query,
            "order_id": req.order_id,
            "requested_refund_usd": req.requested_refund_usd,
        },
        config=config,
    )
    if "__interrupt__" in result:
        return {
            "status": "PAUSED_FOR_HITL",
            "thread_id": req.thread_id,
            "interrupt": [i.value for i in result["__interrupt__"]],
        }
    return {
        "status": "COMPLETED",
        "model_tier": result.get("model_tier"),
        "final_answer": result.get("final_answer"),
        "gen_ui_card": result.get("gen_ui_card"),
        "action_result": result.get("action_result"),
    }


@app.post("/agent/resume")
def resume_agent(
    req: AgentResumeRequest,
    ctx: TenantContext = Depends(require_roles(["billing_admin"])),
):
    """Resumes a paused LangGraph checkpoint after billing_admin approval/rejection."""
    config = {"configurable": {"thread_id": f"{ctx.tenant_id}:{req.thread_id}"}}
    result = sutravox_agent.invoke(Command(resume={"approved": req.approved}), config=config)
    return {
        "status": "RESUMED_AND_COMPLETED",
        "final_answer": result.get("final_answer"),
        "gen_ui_card": result.get("gen_ui_card"),
        "action_result": result.get("action_result"),
    }    