"""FastAPI dependencies: database session, authenticated principal, RBAC."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import jwt
from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.db import User, get_db
from backend.errors import ApiError
from backend.security import decode_access_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/token", auto_error=False)


@dataclass(frozen=True)
class Principal:
    id: int | None
    email: str
    role: str

    @property
    def is_anonymous(self) -> bool:
        return self.id is None


def _unauthenticated(message: str = "Not authenticated.") -> ApiError:
    return ApiError(401, "not_authenticated", message)


def get_current_user(
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> Principal:
    settings = get_settings()

    if not settings.auth_enabled:
        # SEC-03 (BAC-03): this switch used to hand *every* request an admin
        # principal, so one env-var flip silently disabled all RBAC - it failed
        # open.  It is now honoured only in ``development``; anywhere else the
        # API refuses to serve rather than impersonate an administrator.
        # Staging and CI both pin ``AUTH_ENABLED=true`` (docker-compose.yml,
        # .github/workflows/ci.yml), so neither is affected.
        if settings.environment != "development":
            raise ApiError(
                503,
                "auth_disabled",
                "Authentication is disabled but this environment is not "
                "'development'; refusing to grant unauthenticated admin access.",
            )
        return Principal(id=None, email="anonymous@local", role="admin")

    if not token:
        raise _unauthenticated()

    try:
        payload = decode_access_token(token, settings)
    except jwt.ExpiredSignatureError as exc:
        raise _unauthenticated("Access token has expired.") from exc
    except jwt.PyJWTError as exc:
        raise _unauthenticated("Access token is invalid.") from exc

    subject = payload.get("sub")
    if not subject:
        raise _unauthenticated("Access token is missing a subject.")

    user = db.scalar(select(User).where(User.email == subject))
    if user is None or not user.is_active:
        raise _unauthenticated("User is inactive or no longer exists.")

    return Principal(id=user.id, email=user.email, role=user.role)


def require_roles(*roles: str):
    """Dependency factory enforcing that the caller holds one of ``roles``."""
    allowed = set(roles)

    def _dependency(principal: Principal = Depends(get_current_user)) -> Principal:
        if principal.role not in allowed:
            raise ApiError(
                403,
                "forbidden",
                f"This action requires one of the roles: {', '.join(sorted(allowed))}.",
            )
        return principal

    return _dependency


#: Roles permitted to mutate business data.
WRITE_ROLES: Iterable[str] = ("admin", "manager", "rep")
#: Roles permitted to delete leads and manage users.
ADMIN_ROLES: Iterable[str] = ("admin", "manager")
#: Roles that may read **any** lead in the workspace.
#:
#: ``admin``/``manager`` are organisation-wide by design (they can delete any
#: lead, so hiding it from them would be theatre).  ``viewer`` is the read-only
#: auditor role: it appears in no WRITE/ADMIN set, so it can observe a lead but
#: can never mutate one.  Every other role - today only ``rep`` - is subject to
#: object-level ownership checks in ``backend.routers._helpers``.
READ_ALL_ROLES: frozenset[str] = frozenset({"admin", "manager", "viewer"})

require_writer = require_roles(*WRITE_ROLES)
require_manager = require_roles(*ADMIN_ROLES)
require_admin = require_roles("admin")
