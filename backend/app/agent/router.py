import os
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI

load_dotenv()


def select_model_tier(query: str, requested_refund_usd: float | None = None) -> tuple[str, ChatGoogleGenerativeAI]:
    """Tiered FinOps Router: sends routine lookups to Flash-Lite, escalates high-value/complex queries."""
    lower = query.lower()
    is_complex = (
        (requested_refund_usd is not None and requested_refund_usd > 50.0)
        or any(word in lower for word in ["dispute", "chargeback", "override", "escalate", "refund"])
    )
    if is_complex:
        model_name = os.getenv("GEMINI_REASONING_MODEL", "gemini-3.5-flash")
        tier = "tier2_reasoning"
    else:
        model_name = os.getenv("GEMINI_FAST_MODEL", "gemini-3.5-flash-lite")
        tier = "tier1_fast"

    return tier, ChatGoogleGenerativeAI(model=model_name, temperature=0.1)