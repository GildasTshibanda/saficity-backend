import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db import get_db
from app.domain.enums import AgentRole
from app.models import Agent

router = APIRouter()
bearer = HTTPBearer(auto_error=True)


def get_current_agent(
    credentials: HTTPAuthorizationCredentials = Depends(bearer),
    db: Session = Depends(get_db),
) -> Agent:
    settings = get_settings()
    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.jwt_secret,
            algorithms=["HS256"],
        )
        agent_id = payload.get("sub")
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Jeton invalide ou expiré")

    if not agent_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Jeton invalide")

    agent = db.scalar(
        select(Agent).where(Agent.id == uuid.UUID(str(agent_id)), Agent.is_active.is_(True))
    )
    if agent is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Compte agent introuvable ou désactivé")
    return agent


def require_moderator(agent: Agent = Depends(get_current_agent)) -> Agent:
    if agent.role not in (AgentRole.ADMIN, AgentRole.AGENT):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Rôle agent requis")
    return agent
