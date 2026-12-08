from datetime import datetime, timedelta, timezone
from uuid import UUID

from jose import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.enums import AgentRole
from app.models import Agent
from app.services.password_hasher import Argon2idPasswordHasher


def authenticate_agent(db: Session, login: str, password: str) -> Agent | None:
    normalized = login.strip().lower()
    agent = db.scalar(
        select(Agent).where(Agent.login == normalized, Agent.is_active.is_(True))
    )
    if agent is None:
        return None
    if not Argon2idPasswordHasher().verify(agent.password_hash, password):
        return None
    return agent


def create_access_token(
    agent_id: UUID,
    role: AgentRole,
    secret: str,
    expire_minutes: int,
) -> str:
    expires = datetime.now(timezone.utc) + timedelta(minutes=expire_minutes)
    return jwt.encode(
        {"sub": str(agent_id), "role": role.value, "exp": expires},
        secret,
        algorithm="HS256",
    )
