from typing import List
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AuditLog, Role, User
from app.schemas import (
    AdminUserUpdateRequest,
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)
from app.security import (
    create_access_token,
    get_current_user,
    hash_password,
    log_audit,
    require_roles,
    verify_password,
)

router = APIRouter(tags=["Authentication & RBAC"])


def _user_to_resp(u: User) -> UserResponse:
    return UserResponse(
        id=u.id,
        email=u.email,
        full_name=u.full_name,
        role=u.role.name if u.role else "consumer",
        organization=u.organization,
        is_active=u.is_active,
        is_demo=u.is_demo,
        created_at=u.created_at,
    )


@router.post("/api/auth/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegisterRequest, request: Request, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.email == payload.email.lower()).first()
    if existing:
        raise HTTPException(status_code=400, detail="An account with this email already exists.")

    # Self-registration allows consumer or manufacturer; elevated admin/inspector must be provisioned by admin
    requested_role = payload.role.lower()
    if requested_role not in ("consumer", "manufacturer"):
        requested_role = "consumer"

    role_obj = db.query(Role).filter(Role.name == requested_role).first()
    if not role_obj:
        raise HTTPException(status_code=500, detail="System roles not initialized.")

    user = User(
        email=payload.email.lower(),
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        role_id=role_obj.id,
        organization=payload.organization,
        is_active=True,
        is_demo=False,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    log_audit(db, "user_register", "user", user.id, user.id, {"role": requested_role}, request)

    token = create_access_token({"sub": str(user.id), "role": requested_role, "is_demo": False})
    return TokenResponse(access_token=token, user=_user_to_resp(user))


@router.post("/api/auth/login", response_model=TokenResponse)
def login(payload: UserLoginRequest, request: Request, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is deactivated.")

    role_name = user.role.name if user.role else "consumer"
    log_audit(db, "user_login", "user", user.id, user.id, {"is_demo": user.is_demo}, request)
    token = create_access_token({"sub": str(user.id), "role": role_name, "is_demo": user.is_demo})
    return TokenResponse(access_token=token, user=_user_to_resp(user))


@router.get("/api/auth/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)):
    return _user_to_resp(current_user)


@router.get("/api/auth/demo-accounts")
def list_demo_accounts():
    """Return clearly labeled hackathon demonstration accounts (isolated from production records)."""
    return {
        "notice": "Demo accounts are strictly for hackathon demonstration and cannot modify real production/admin records.",
        "accounts": [
            {"role": "consumer", "email": "consumer.demo@niyam360.in", "password": "Demo@1234", "label": "Demo Consumer"},
            {"role": "inspector", "email": "inspector.demo@niyam360.in", "password": "Demo@1234", "label": "Demo Legal Metrology Inspector"},
            {"role": "manufacturer", "email": "manufacturer.demo@niyam360.in", "password": "Demo@1234", "label": "Demo Manufacturer"},
            {"role": "admin", "email": "admin.demo@niyam360.in", "password": "Demo@1234", "label": "Demo Sandbox Admin"},
        ],
    }


@router.get("/api/admin/users")
def admin_list_users(
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    q = db.query(User)
    # Demo admins only see demo users
    if current_user.is_demo:
        q = q.filter(User.is_demo == True)  # noqa: E712
    users = q.order_by(User.id.asc()).all()
    return [_user_to_resp(u) for u in users]


@router.patch("/api/admin/users/{user_id}")
def admin_update_user(
    user_id: int,
    payload: AdminUserUpdateRequest,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")
    if current_user.is_demo and not target.is_demo:
        raise HTTPException(status_code=403, detail="Demo admin accounts cannot modify non-demo production accounts.")

    if payload.role:
        role_obj = db.query(Role).filter(Role.name == payload.role.lower()).first()
        if not role_obj:
            raise HTTPException(status_code=400, detail="Invalid role name.")
        target.role_id = role_obj.id
    if payload.is_active is not None:
        target.is_active = payload.is_active

    db.commit()
    db.refresh(target)
    log_audit(db, "admin_update_user", "user", target.id, current_user.id, payload.model_dump(), request)
    return _user_to_resp(target)


@router.get("/api/admin/audit-logs")
def admin_audit_logs(
    limit: int = 50,
    current_user: User = Depends(require_roles("admin", "inspector")),
    db: Session = Depends(get_db),
):
    logs = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(min(limit, 200)).all()
    return [
        {
            "id": l.id,
            "user_id": l.user_id,
            "action": l.action,
            "resource_type": l.resource_type,
            "resource_id": l.resource_id,
            "details": l.details,
            "ip_address": l.ip_address,
            "created_at": l.created_at.isoformat() if l.created_at else None,
        }
        for l in logs
    ]
