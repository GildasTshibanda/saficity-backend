"""Provisionne un compte agent (pas d'inscription publique pour le MVP).

Usage :
    python -m scripts.create_agent --login mael --role agent
Le mot de passe est demandé de façon masquée (jamais en argument ni dans les logs).
"""

import argparse
import getpass
import sys

from sqlalchemy import select

from app.db import SessionLocal
from app.domain.enums import AgentRole
from app.models import Agent
from app.services.password_hasher import Argon2idPasswordHasher

MIN_PASSWORD_LEN = 12


def main() -> int:
    parser = argparse.ArgumentParser(description="Créer ou réactiver un agent SafiCity")
    parser.add_argument("--login", required=True)
    parser.add_argument("--role", choices=[r.value for r in AgentRole], default=AgentRole.AGENT.value)
    args = parser.parse_args()

    login = args.login.strip().lower()
    password = getpass.getpass("Mot de passe : ")
    if len(password) < MIN_PASSWORD_LEN:
        print(f"Mot de passe trop court (min {MIN_PASSWORD_LEN} caractères).", file=sys.stderr)
        return 1
    if password != getpass.getpass("Confirmation : "):
        print("Les mots de passe ne correspondent pas.", file=sys.stderr)
        return 1

    hasher = Argon2idPasswordHasher()
    with SessionLocal.begin() as db:
        agent = db.scalar(select(Agent).where(Agent.login == login))
        if agent:
            agent.password_hash, agent.role, agent.is_active = hasher.hash(password), AgentRole(args.role), True
            print(f"Agent '{login}' mis à jour (rôle {args.role}).")
        else:
            db.add(Agent(login=login, password_hash=hasher.hash(password), role=AgentRole(args.role)))
            print(f"Agent '{login}' créé (rôle {args.role}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
