from getpass import getpass

from sqlalchemy import select

from app.db import SessionLocal
from app.domain.enums import AgentRole
from app.models import Agent
from app.services.password_hasher import Argon2idPasswordHasher


def main() -> None:
    login = input("Login de l'agent : ").strip().lower()
    if not 3 <= len(login) <= 64:
        raise SystemExit("Le login doit contenir de 3 à 64 caractères.")

    role_value = input("Rôle (admin, agent, viewer) [admin] : ").strip().lower() or "admin"
    try:
        role = AgentRole(role_value)
    except ValueError:
        raise SystemExit("Rôle invalide.")

    password = getpass("Mot de passe (12 caractères minimum) : ")
    confirmation = getpass("Confirme le mot de passe : ")

    if len(password) < 12:
        raise SystemExit("Le mot de passe doit contenir au moins 12 caractères.")
    if password != confirmation:
        raise SystemExit("Les mots de passe ne correspondent pas.")

    with SessionLocal() as db:
        existing = db.scalar(select(Agent).where(Agent.login == login))
        if existing is not None:
            raise SystemExit("Ce login existe déjà.")

        agent = Agent(
            login=login,
            password_hash=Argon2idPasswordHasher().hash(password),
            role=role,
            is_active=True,
        )
        db.add(agent)
        db.commit()

    print(f"Compte {role.value} créé pour « {login} ».")


if __name__ == "__main__":
    main()    