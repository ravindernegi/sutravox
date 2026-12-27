from typing import Any, TypedDict


class SutraVoxState(TypedDict, total=False):
    thread_id: str
    tenant_id: str
    user_role: str
    user_query: str
    order_id: str | None
    requested_refund_usd: float | None
    model_tier: str
    rag_context: list[dict[str, Any]]
    order_data: dict[str, Any] | None
    hitl_required: bool
    hitl_approved: bool | None
    action_result: dict[str, Any] | None
    gen_ui_card: dict[str, Any] | None
    final_answer: str