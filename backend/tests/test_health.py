from datetime import datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import main
from app.database import Base
from app.models.global_settings import GlobalSettings
from app.services.health import hager_fetch_health


NOW = datetime(2026, 12, 26, 10, 30)


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        yield session

    engine.dispose()


def add_settings(db: Session, **values) -> None:
    db.add(
        GlobalSettings(
            id=1,
            monthly_base_fee_net=Decimal("0.0000"),
            monthly_base_fee_vat_rate=Decimal("19.00"),
            **values,
        )
    )
    db.commit()


def test_no_hager_entry_when_auto_import_is_off(db: Session) -> None:
    add_settings(
        db,
        hager_auto_import_enabled=False,
        hager_last_successful_fetch_at=datetime(2026, 12, 26, 9, 0),
    )

    assert hager_fetch_health(db, NOW) is None


def test_age_of_last_successful_fetch(db: Session) -> None:
    add_settings(
        db,
        hager_auto_import_enabled=True,
        hager_last_successful_fetch_at=datetime(2026, 12, 26, 8, 15, 40),
    )

    assert hager_fetch_health(db, NOW) == {
        "hager_last_successful_fetch_at": "2026-12-26T08:15:40Z",
        "hager_fetch_age_minutes": 134,
    }


def test_never_fetched(db: Session) -> None:
    add_settings(db, hager_auto_import_enabled=True)

    assert hager_fetch_health(db, NOW) == {
        "hager_last_successful_fetch_at": None,
        "hager_fetch_age_minutes": None,
    }


def test_health_endpoint_includes_hager_age(
    monkeypatch: pytest.MonkeyPatch,
    db: Session,
) -> None:
    add_settings(
        db,
        hager_auto_import_enabled=True,
        hager_last_successful_fetch_at=datetime(2026, 12, 26, 10, 0),
    )

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, statement):
            return None

    class FakeEngine:
        def connect(self):
            return FakeConnection()

    monkeypatch.setattr(main.tenant_registry, "engine", FakeEngine(), raising=False)
    monkeypatch.setattr(
        main.tenant_session_provider,
        "create_session",
        lambda tenant: db,
    )
    monkeypatch.setattr(db, "close", lambda: None)
    monkeypatch.setattr(
        main,
        "hager_fetch_health",
        lambda session: hager_fetch_health(session, NOW),
    )

    response = TestClient(main.app).get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "database": "ok",
        "scheduler": "running",
        "hager_last_successful_fetch_at": "2026-12-26T10:00:00Z",
        "hager_fetch_age_minutes": 30,
    }
