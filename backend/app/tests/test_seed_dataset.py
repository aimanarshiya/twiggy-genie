from __future__ import annotations

import pytest
from sqlalchemy import create_engine, event, func, inspect, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database.base import Base
from app.models import Dish, Restaurant
from scripts import seed_dataset


def _make_sqlite_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_fks(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


def test_seed_refuses_to_create_missing_schema():
    engine = _make_sqlite_engine()
    try:
        with pytest.raises(RuntimeError) as exc_info:
            seed_dataset.seed_database(target_engine=engine)
        msg = str(exc_info.value)
        assert "restaurants" in msg and "dishes" in msg
        assert "Supabase SQL migrations" in msg
        # Confirm seed_dataset did NOT create any tables
        assert inspect(engine).get_table_names() == []
    finally:
        engine.dispose()


def test_seed_refuses_when_only_one_table_exists():
    engine = _make_sqlite_engine()
    try:
        Restaurant.__table__.create(bind=engine)
        with pytest.raises(RuntimeError) as exc_info:
            seed_dataset.seed_database(target_engine=engine)
        assert "dishes" in str(exc_info.value)
        assert inspect(engine).get_table_names() == ["restaurants"]
    finally:
        engine.dispose()


def test_seed_is_idempotent_and_preserves_counts_and_batch_size():
    assert seed_dataset.BATCH_SIZE == 500
    engine = _make_sqlite_engine()
    try:
        # Simulate schema already created by Supabase migrations
        Base.metadata.create_all(bind=engine)

        r1, d1 = seed_dataset.seed_database(target_engine=engine)
        assert (r1, d1) == (120, 3000)

        # Second run must remain idempotent with zero duplicate records
        r2, d2 = seed_dataset.seed_database(target_engine=engine)
        assert (r2, d2) == (120, 3000)

        with Session(engine) as session:
            assert session.scalar(select(func.count()).select_from(Restaurant)) == 120
            assert session.scalar(select(func.count()).select_from(Dish)) == 3000
    finally:
        engine.dispose()


def test_seed_rolls_back_on_error(monkeypatch):
    engine = _make_sqlite_engine()
    try:
        Base.metadata.create_all(bind=engine)
        original_upsert = seed_dataset.upsert_records
        call_count = {"n": 0}

        def _failing_upsert(session, model, records, *, batch_size=500):
            call_count["n"] += 1
            if call_count["n"] == 2:
                raise RuntimeError("simulated dish batch failure")
            return original_upsert(session, model, records, batch_size=batch_size)

        monkeypatch.setattr(seed_dataset, "upsert_records", _failing_upsert)

        with pytest.raises(RuntimeError, match="simulated dish batch failure"):
            seed_dataset.seed_database(target_engine=engine)

        with Session(engine) as session:
            assert session.scalar(select(func.count()).select_from(Restaurant)) == 0
            assert session.scalar(select(func.count()).select_from(Dish)) == 0
    finally:
        engine.dispose()
