# SafiCity — Backend

Stack : FastAPI · Pydantic · SQLAlchemy 2 · psycopg 3 · Alembic · Neon PostgreSQL 18 · hébergé sur Render.

## Architecture (couches et principes)

```
app/
  core/config.py          Configuration (variables d'environnement, aucun secret en dur)
  domain/                 Métier pur, sans framework
    enums.py              Statuts, rôles, résultats de vérification
    status_machine.py     Machine à états des signalements (pattern State)
  db.py                   Engine Neon, sessions, convention de nommage
  models.py               Tables SQLAlchemy + contraintes
  repositories/           (étape 2) Accès aux données derrière des interfaces (pattern Repository)
  services/               Cas d'usage + adaptateurs (hachage, stockage photo, Halisi)
  schemas/                (étape 2) Entrées/sorties Pydantic
  api/                    (étape 2) Routes publiques et agents
alembic/                  Migrations versionnées
scripts/create_agent.py   Provisionnement des comptes agents
sql/schema.sql            Export SQL du schéma (lecture/revue, généré par Alembic)
tests/                    Tests unitaires (domaine) et d'intégration (base)
```

- S : chaque module a une seule responsabilité (config, domaine, persistance, transport HTTP).
- O : nouvelle transition ou nouveau fournisseur de stockage = ajout, pas réécriture.
- L / I : les adaptateurs (hachage, stockage, Halisi) respectent de petits `Protocol`.
- D : les services dépendent d'abstractions, injectées via `Depends` de FastAPI.

## Modèle de données (Neon)

| Table | Rôle | Invariants garantis par la base |
|---|---|---|
| `agents` | Comptes provisionnés par l'équipe | login unique et normalisé en minuscules, hash Argon2id, rôle `admin`/`agent`/`viewer`, `is_active` |
| `reports` | Signalements | UUID généré par le serveur, description 1–1000 car., lat ∈ [-90, 90], lon ∈ [-180, 180], `photo_key` = clé d'objet seulement, création toujours en `pending` |
| `report_events` | Historique en ajout seul | changement réel de statut, agent obligatoire sauf à la création, clôture = vérifiée Halisi + agent, une seule clôture par signalement, UPDATE interdit |
| `resolution_attempts` | Tentatives de clôture Halisi | une seule tentative en cours par signalement, `idempotency_key` unique (une requête rejouée ne crée pas de doublon), expiration (5 min par défaut) |

Triggers : `set_updated_at` (agents, reports), `enforce_report_status_transition` (miroir de
`status_machine.py`), `forbid_report_event_mutation` (journal d'audit).

Transitions : `pending → validated → in_progress → resolved` ; `rejected` possible depuis tout état non clôturé.
`resolved` et `rejected` sont terminaux.

Aucune donnée biométrique ni réponse brute Halisi n'est stockée : seulement `outcome` et `halisi_ref`.

## Neon

- Projet : `saficity` (aws-eu-central-1, Francfort), base `saficity`, rôle `saficity_owner`.
- Branche `main` : production. Branche `dev` : tests d'intégration et essais.
- `DATABASE_URL` = URL pooled (`-pooler`) pour l'API. `DIRECT_DATABASE_URL` = URL directe pour Alembic.
- Les deux URL incluent `sslmode=require` (TLS obligatoire).

## Installation locale

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env    # puis coller les URL Neon (console Neon > Connect)
alembic upgrade head    # applique les migrations
python -m scripts.create_agent --login gildas --role admin
```

## Tests

```bash
pytest tests/test_status_machine.py                        # sans base
TEST_DATABASE_URL="<url branche dev>" pytest               # + invariants de la base
```

Chaque test d'intégration tourne dans une transaction annulée : la branche reste propre.

## Nouvelle migration

```bash
# modifier app/models.py, puis :
alembic revision --autogenerate -m "description"
alembic upgrade head
alembic check    # doit afficher "No new upgrade operations detected."
```
