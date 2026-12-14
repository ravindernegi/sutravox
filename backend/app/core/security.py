from fastapi import Header, HTTPException, Depends
from pydantic import BaseModel
import jwt

SECRET_KEY = "sutravox-local-dev-secret"

class TenantContext(BaseModel):
    user_id: str
    tenant_id: str
    role: str  # customer | support_agent | billing_admin

def get_current_tenant(authorization: str = Header(...)) -> TenantContext:
    """FastAPI Dependency Injection: extracts verified tenant & role from JWT."""
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Invalid Bearer token format")
    token = authorization.split(" ", 1)[1]
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=["HS256"])
        return TenantContext(**payload)
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail=f"Token verification failed: {exc}")

def require_roles(allowed_roles: list[str]):
    """Reusable RBAC guard dependency."""
    def role_checker(ctx: TenantContext = Depends(get_current_tenant)) -> TenantContext:
        if ctx.role not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail=f"RBAC Denied: role '{ctx.role}' requires one of {allowed_roles}",
            )
        return ctx
    return role_checker