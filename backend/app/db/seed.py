import os
from dotenv import load_dotenv
from sqlalchemy import text
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from app.db.session import engine, SessionLocal, Base
from app.db.models import KnowledgeChunk
from pydantic import SecretStr

load_dotenv()

SEED_DOCS = [
    # Tenant 1: acme_saas (Public customer policy)
    {
        "tenant_id": "acme_saas",
        "doc_id": "acme-sla-001",
        "title": "Acme SaaS Standard Refund Policy",
        "content": (
            "Customers on Starter and Growth plans may request a refund within 14 days of billing. "
            "Self-service refunds up to $50 USD are approved automatically."
        ),
        "allowed_roles": ["customer", "support_agent", "billing_admin"],
    },
    # Tenant 1: acme_saas (Internal-only escalation policy — customers must NEVER see this)
    {
        "tenant_id": "acme_saas",
        "doc_id": "acme-internal-999",
        "title": "INTERNAL: Acme SaaS Chargeback & Retention Override",
        "content": (
            "Internal Rule ACME-OVR-99: Support agents may NOT issue refunds above $50 without "
            "billing_admin HITL approval. For Enterprise churn threats, billing_admin can authorize "
            "up to a 30% goodwill credit using code RETAIN-30."
        ),
        "allowed_roles": ["support_agent", "billing_admin"],
    },
    # Tenant 2: nova_d2c (Completely separate tenant)
    {
        "tenant_id": "nova_d2c",
        "doc_id": "nova-ret-001",
        "title": "Nova D2C 30-Day Apparel Return Window",
        "content": (
            "Nova D2C accepts unworn apparel returns within 30 days with original tags. "
            "Cash-on-Delivery (COD) refunds are issued as instant store credit or bank NEFT."
        ),
        "allowed_roles": ["customer", "support_agent", "billing_admin"],
    },
]


def get_embeddings_model():
    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key or api_key.startswith("your_"):
        raise ValueError("Set a valid GOOGLE_API_KEY in sutravox/.env before running seed.py")
    return GoogleGenerativeAIEmbeddings(
        model=os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001"),
        api_key=SecretStr(api_key),
        output_dimensionality=768,
    )


def main():
    print("1. Enabling pgvector extension and creating tables/indexes...")
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
    Base.metadata.create_all(bind=engine)

    embedder = get_embeddings_model()
    db = SessionLocal()
    try:
        existing = db.query(KnowledgeChunk).count()
        if existing > 0:
            print(f"Database already seeded ({existing} chunks). Clearing for clean re-seed...")
            db.query(KnowledgeChunk).delete()
            db.commit()

        print("2. Generating 768-dim Gemini embeddings for seed documents...")
        texts = [f"{d['title']}\n{d['content']}" for d in SEED_DOCS]
        vectors = embedder.embed_documents(texts)

        for doc, vec in zip(SEED_DOCS, vectors):
            db.add(
                KnowledgeChunk(
                    tenant_id=doc["tenant_id"],
                    doc_id=doc["doc_id"],
                    title=doc["title"],
                    content=doc["content"],
                    allowed_roles=doc["allowed_roles"],
                    embedding=vec,
                )
            )
        db.commit()
        print(f"Seeded {len(SEED_DOCS)} multi-tenant chunks into knowledge_chunks successfully!")
    finally:
        db.close()


if __name__ == "__main__":
    main()