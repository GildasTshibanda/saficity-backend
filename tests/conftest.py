"""Les tests DB tournent sur TEST_DATABASE_URL (Postgres local ou branche Neon dédiée).

Chaque test s'exécute dans une transaction annulée à la fin : la base reste propre.
"""

import os

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import _to_psycopg_url

TEST_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture(scope="session")
def engine():
    if not TEST_URL:
        pytest.skip("TEST_DATABASE_URL non défini")
    eng = create_engine(_to_psycopg_url(TEST_URL))
    yield eng
    eng.dispose()


@pytest.fixture
def db(engine):
    conn = engine.connect()
    trans = conn.begin()
    session = Session(bind=conn, join_transaction_mode="create_savepoint")
    yield session
    session.close()
    trans.rollback()
    conn.close()
