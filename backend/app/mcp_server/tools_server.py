import json
import os
import boto3
from fastmcp import FastMCP

mcp = FastMCP("SutraVox Enterprise Tools")

MOCK_ORDERS = {
    "ORD-8821": {"tenant_id": "acme_saas", "status": "In Transit", "amount_usd": 120.0, "plan": "Growth"},
    "ORD-4410": {"tenant_id": "acme_saas", "status": "Delivered", "amount_usd": 35.0, "plan": "Starter"},
    "ORD-9902": {"tenant_id": "nova_d2c", "status": "Delayed", "amount_usd": 45.0, "plan": "COD Apparel"},
}

sqs = boto3.client(
    "sqs",
    region_name=os.getenv("AWS_REGION", "ap-south-1"),
    endpoint_url=os.getenv("AWS_ENDPOINT_URL") or None,
    aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID", "test"),
    aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY", "test"),
)
QUEUE_URL = os.getenv(
    "SQS_QUEUE_URL",
    "http://localhost:4566/000000000000/sutravox-postcall-queue",
)


@mcp.tool()
def get_order_status(tenant_id: str, order_id: str) -> dict:
    """Look up live order status scoped strictly by tenant_id."""
    order = MOCK_ORDERS.get(order_id.upper())
    if not order or order["tenant_id"] != tenant_id:
        return {"found": False, "order_id": order_id, "message": "Order not found for this tenant."}
    return {"found": True, "order_id": order_id.upper(), **order}


@mcp.tool()
def enqueue_refund_action(tenant_id: str, session_id: str, order_id: str, amount_usd: float) -> dict:
    """Queues an idempotent refund action onto AWS SQS for post-call Lambda processing."""
    idem_key = f"{tenant_id}:{session_id}:{order_id.upper()}:refund"
    payload = {
        "idempotency_key": idem_key,
        "tenant_id": tenant_id,
        "action_type": "EXECUTE_REFUND",
        "payload": {"order_id": order_id.upper(), "amount_usd": amount_usd},
    }
    res = sqs.send_message(QueueUrl=QUEUE_URL, MessageBody=json.dumps(payload))
    return {"status": "QUEUED_TO_SQS", "sqs_message_id": res["MessageId"], "idempotency_key": idem_key}