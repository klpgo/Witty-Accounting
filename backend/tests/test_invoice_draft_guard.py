"""
Absicherung manueller Korrekturen: Entwurf neu erstellen und Hinweise vor
dem manuellen Anlegen.

Alle Zeiten der Tests sind Ortszeit Europe/Berlin (siehe conftest.py).
"""
from collections.abc import Generator
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_db
from app.auth import get_current_user, require_admin
from app.database import Base
from app.main import app
from app.models.billing_run import BillingRun
from app.models.charging_session import ChargingSession
from app.models.energy_price import EnergyPrice
from app.models.global_settings import GlobalSettings
from app.models.invoice import Invoice
from app.models.monthly_base_fee_charge import MonthlyBaseFeeCharge
from app.models.rfid_card import RFIDCard
from app.models.rfid_card_assignment import RFIDCardAssignment
from app.models.user import User
from app.services import billing_email
from app.services.auto_billing import process_tenant, request_review_hold
from app.services.invoice_draft_guard import (
    InvoiceRegenerateStateError,
    check_draft_period,
    regenerate_invoice_draft,
)
from app.services.invoicing import (
    InvoiceDraftError,
    create_invoice_draft,
    finalize_invoice,
)
from app.utils.local_time import LOCAL_TIMEZONE


def at(*args: int) -> datetime:
    return datetime(*args, tzinfo=LOCAL_TIMEZONE)


@pytest.fixture
def db() -> Generator[Session, None, None]:
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        session.add(
            GlobalSettings(
                id=1,
                monthly_base_fee_net=Decimal("0.0000"),
                monthly_base_fee_vat_rate=Decimal("19.00"),
                invoice_issuer_name="Witty Test",
                invoice_issuer_address="Testweg 1, 12345 Teststadt",
                invoice_tax_number="12345",
                invoice_payment_term_days=14,
                auto_billing_enabled=True,
                auto_billing_interval="monthly",
                auto_billing_cutoff_day=0,
                auto_billing_grace_days=2,
                auto_billing_review_days=7,
                auto_billing_run_time="06:00",
                invoice_issuer_email="rechnung@example.com",
                auto_billing_active_since=date(2026, 10, 10),
            )
        )
        session.add(
            EnergyPrice(
                valid_from=datetime(2026, 1, 1),
                grid_price_net=Decimal("0.3000"),
                pv_price_net=Decimal("0.1000"),
                vat_rate=Decimal("19.00"),
            )
        )
        session.commit()

        yield session

    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def mails(monkeypatch: pytest.MonkeyPatch) -> dict[str, list]:
    sent: dict[str, list] = {"review": [], "other": []}

    monkeypatch.setattr(
        billing_email,
        "send_review_email",
        lambda db, invoice: sent["review"].append(invoice.id) or "x@example.com",
    )

    for name in (
        "send_waiting_for_data_email",
        "send_drafts_created_email",
        "send_finalized_email",
        "send_inquiry_email",
    ):
        monkeypatch.setattr(
            billing_email,
            name,
            lambda db, **kwargs: sent["other"].append(kwargs),
        )

    return sent


_session_counter = 0


def add_session(
    db: Session,
    assignment: RFIDCardAssignment,
    start: datetime,
) -> ChargingSession:
    global _session_counter
    _session_counter += 1

    session = ChargingSession(
        station_id="WB1",
        start_time=start,
        end_time=start.replace(hour=start.hour + 1),
        rfid_card=assignment.rfid_card,
        rfid_assignment=assignment,
        energy_total_kwh=10.0,
        energy_pv_kwh=4.0,
        cost_grid_net=Decimal("1.8000"),
        cost_pv_net=Decimal("0.4000"),
        vat_rate=Decimal("19.00"),
        invoiced=False,
        import_hash=sha256(f"guard-{_session_counter}".encode()).hexdigest(),
        source="xlsx",
    )
    db.add(session)
    db.commit()

    return session


def add_customer(
    db: Session,
    suffix: str,
    *,
    session_start: datetime | None = datetime(2026, 10, 15, 10, 0),
) -> tuple[User, RFIDCardAssignment]:
    user = User(
        email=f"kunde-{suffix}@example.com",
        password_hash="not-used",
        first_name="Kunde",
        last_name=suffix,
        address="Teststraße 1, 12345 Teststadt",
        invoice_delivery_email=True,
        invoice_delivery_post=False,
        active=True,
        is_admin=False,
    )
    card = RFIDCard(
        rfid_number=f"CARD-{suffix}",
        description=f"Karte {suffix}",
        active=True,
    )
    assignment = RFIDCardAssignment(
        rfid_card=card,
        user=user,
        valid_from=datetime(2026, 1, 1),
        valid_to=None,
    )
    db.add_all([user, card, assignment])
    db.commit()

    if session_start is not None:
        add_session(db, assignment, session_start)

    db.refresh(user)

    return user, assignment


def invoices(db: Session) -> list[Invoice]:
    db.expire_all()
    return list(db.scalars(select(Invoice).order_by(Invoice.id)).all())


# --- Entwurf neu erstellen -------------------------------------------------


def test_regenerated_run_draft_keeps_run_and_is_reviewed_again(
    db: Session,
    mails,
) -> None:
    user, assignment = add_customer(db, "a")
    process_tenant(db, at(2026, 11, 3, 6, 0))
    [draft] = invoices(db)
    run_id = draft.billing_run_id
    assert run_id is not None
    assert mails["review"] == [draft.id]

    # Korrektur: weiterer Ladevorgang im Zeitraum (z. B. nach geänderter
    # Kartenzuordnung)
    add_session(db, assignment, datetime(2026, 10, 20, 9, 0))

    result = regenerate_invoice_draft(
        db,
        draft.id,
        now=at(2026, 11, 5, 9, 0),
    )

    # SQLite vergibt die gelöschte ID erneut (MariaDB nicht); daher den
    # neuen Entwurf am Inhalt erkennen, nicht an der ID
    [new] = invoices(db)
    assert result.previous_invoice_id == draft.id
    assert new.id == result.invoice.id
    assert new.user_id == user.id
    assert new.service_period_start == datetime(2026, 10, 1)
    assert new.service_period_end == datetime(2026, 11, 1)
    assert len(new.items) == 2
    assert new.billing_run_id == run_id
    assert new.review_status == "in_review"
    # volle Prüffrist ab der Neuerstellung
    assert new.review_due_date == date(2026, 11, 12)
    assert new.review_notified_at is not None
    assert result.review_notified is True
    # zweite Prüf-E-Mail für den neuen Entwurf
    assert mails["review"] == [draft.id, new.id]
    assert len(mails["review"]) == 2


def test_regenerated_draft_on_hold_stays_on_hold(db: Session, mails) -> None:
    user, _ = add_customer(db, "a")
    process_tenant(db, at(2026, 11, 3, 6, 0))
    [draft] = invoices(db)
    request_review_hold(db, invoice_id=draft.id, user=user)
    [draft] = invoices(db)
    inquiry_at = draft.inquiry_at

    result = regenerate_invoice_draft(db, draft.id, now=at(2026, 11, 5, 9, 0))

    [new] = invoices(db)
    assert new.review_status == "on_hold"
    assert new.inquiry_at == inquiry_at
    assert new.billing_run_id == draft.billing_run_id
    assert result.review_notified is False
    # keine neue Prüf-E-Mail
    assert mails["review"] == [draft.id]


def test_regenerated_manual_draft_stays_manual(db: Session, mails) -> None:
    user, _ = add_customer(db, "a")
    draft = create_invoice_draft(
        db,
        user_id=user.id,
        service_period_start=datetime(2026, 10, 1),
        service_period_end=datetime(2026, 11, 1),
    )

    result = regenerate_invoice_draft(db, draft.id, now=at(2026, 11, 5, 9, 0))

    [new] = invoices(db)
    assert new.id == result.invoice.id
    assert new.billing_run_id is None
    assert new.review_status is None
    assert new.review_due_date is None
    assert mails["review"] == []


def test_regenerate_keeps_prorated_base_fee(db: Session, mails) -> None:
    db.get(GlobalSettings, 1).monthly_base_fee_net = Decimal("10.0000")
    db.commit()
    user, _ = add_customer(db, "a", session_start=None)

    draft = create_invoice_draft(
        db,
        user_id=user.id,
        service_period_start=datetime(2026, 10, 5),
        service_period_end=datetime(2026, 10, 12),
        prorate_base_fee=True,
    )
    total = draft.total_net
    assert total > Decimal("0") and total < Decimal("10.00")

    regenerate_invoice_draft(db, draft.id, now=at(2026, 11, 5, 9, 0))

    [new] = invoices(db)
    assert new.total_net == total
    assert len(
        db.scalars(select(MonthlyBaseFeeCharge)).all()
    ) == 1


def test_failed_regeneration_keeps_previous_draft(db: Session, mails) -> None:
    user, _ = add_customer(db, "a")
    draft = create_invoice_draft(
        db,
        user_id=user.id,
        service_period_start=datetime(2026, 10, 1),
        service_period_end=datetime(2026, 11, 1),
    )
    draft_id = draft.id

    # ohne Adresse kann kein Entwurf erstellt werden
    db.get(User, user.id).address = None
    db.commit()

    with pytest.raises(InvoiceDraftError):
        regenerate_invoice_draft(db, draft_id, now=at(2026, 11, 5, 9, 0))

    [kept] = invoices(db)
    assert kept.id == draft_id
    assert kept.status == "draft"
    assert len(kept.items) == 1


def test_finalized_invoice_cannot_be_regenerated(db: Session, mails) -> None:
    user, _ = add_customer(db, "a")
    draft = create_invoice_draft(
        db,
        user_id=user.id,
        service_period_start=datetime(2026, 10, 1),
        service_period_end=datetime(2026, 11, 1),
    )
    finalize_invoice(db, invoice_id=draft.id, issue_date=date(2026, 11, 5))

    with pytest.raises(InvoiceRegenerateStateError):
        regenerate_invoice_draft(db, draft.id)


# --- Prüfung vor dem manuellen Anlegen -------------------------------------


def test_check_reports_open_period_and_earlier_sessions(db: Session) -> None:
    # November-Ladevorgang, Entwurf für Dezember am 08.12. (der Fall aus
    # RE-2026-000003)
    user, _ = add_customer(db, "a", session_start=datetime(2026, 11, 5, 10, 0))

    check = check_draft_period(
        db,
        user_id=user.id,
        service_period_start=datetime(2026, 12, 1),
        service_period_end=datetime(2027, 1, 1),
        now=at(2026, 12, 8, 8, 0),
    )

    assert check.period_end_in_future is True
    assert check.earlier_sessions == 1
    assert check.earliest_earlier_session_end == datetime(2026, 11, 5, 11, 0)
    assert check.existing_draft_id is None
    assert check.overlapping_runs == []


def test_check_is_quiet_for_previous_month(db: Session) -> None:
    user, _ = add_customer(db, "a", session_start=datetime(2026, 11, 5, 10, 0))

    check = check_draft_period(
        db,
        user_id=user.id,
        service_period_start=datetime(2026, 11, 1),
        service_period_end=datetime(2026, 12, 1),
        now=at(2026, 12, 8, 8, 0),
    )

    assert check.period_end_in_future is False
    assert check.earlier_sessions == 0
    assert check.existing_draft_id is None
    assert check.overlapping_runs == []


def test_check_reports_runs_and_existing_draft(db: Session, mails) -> None:
    user, _ = add_customer(db, "a")
    process_tenant(db, at(2026, 11, 3, 6, 0))
    [draft] = invoices(db)
    [run] = db.scalars(select(BillingRun)).all()

    same = check_draft_period(
        db,
        user_id=user.id,
        service_period_start=datetime(2026, 10, 1),
        service_period_end=datetime(2026, 11, 1),
        now=at(2026, 11, 5, 9, 0),
    )

    assert same.existing_draft_id == draft.id
    assert [(r.id, r.same_period) for r in same.overlapping_runs] == [
        (run.id, True)
    ]

    partial = check_draft_period(
        db,
        user_id=user.id,
        service_period_start=datetime(2026, 10, 15),
        service_period_end=datetime(2026, 11, 15),
        now=at(2026, 11, 20, 9, 0),
    )

    assert [(r.id, r.same_period) for r in partial.overlapping_runs] == [
        (run.id, False)
    ]
    assert partial.overlapping_runs[0].period_start == datetime(2026, 10, 1)


# --- API -------------------------------------------------------------------


@pytest.fixture
def client(db: Session) -> Generator[TestClient, None, None]:
    def override_get_db() -> Generator[Session, None, None]:
        yield db

    def override_get_current_user() -> User:
        return User(
            id=0,
            email="admin@example.com",
            password_hash="not-used",
            first_name="Admin",
            last_name="Test",
            address=None,
            phone=None,
            invoice_delivery_email=False,
            invoice_delivery_post=False,
            active=True,
            is_admin=True,
        )

    app.dependency_overrides.clear()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[require_admin] = lambda: None
    app.dependency_overrides[get_current_user] = override_get_current_user

    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


def test_api_regenerates_draft(client: TestClient, db: Session, mails) -> None:
    user, _ = add_customer(db, "a")
    draft = create_invoice_draft(
        db,
        user_id=user.id,
        service_period_start=datetime(2026, 10, 1),
        service_period_end=datetime(2026, 11, 1),
    )
    draft_id = draft.id

    response = client.post(f"/api/invoices/{draft_id}/regenerate")

    assert response.status_code == 201
    body = response.json()
    assert body["previous_invoice_id"] == draft_id
    assert body["review_notified"] is False
    assert body["invoice"]["status"] == "draft"
    assert body["invoice"]["user_id"] == user.id
    assert body["invoice"]["service_period_start"] == "2026-10-01T00:00:00"
    assert len(body["invoice"]["items"]) == 1
    # genau ein Entwurf (SQLite kann die gelöschte ID erneut vergeben)
    assert [invoice.id for invoice in invoices(db)] == [
        body["invoice"]["id"]
    ]


def test_api_regenerate_rejects_unknown_and_finalized(
    client: TestClient,
    db: Session,
    mails,
) -> None:
    assert client.post("/api/invoices/999/regenerate").status_code == 404

    user, _ = add_customer(db, "a")
    draft = create_invoice_draft(
        db,
        user_id=user.id,
        service_period_start=datetime(2026, 10, 1),
        service_period_end=datetime(2026, 11, 1),
    )
    finalize_invoice(db, invoice_id=draft.id, issue_date=date(2026, 11, 5))

    response = client.post(f"/api/invoices/{draft.id}/regenerate")

    assert response.status_code == 409
    assert response.json()["code"] == "invoice.onlyDraftRegenerable"


def test_api_checks_draft_period(client: TestClient, db: Session) -> None:
    user, _ = add_customer(db, "a", session_start=datetime(2026, 11, 5, 10, 0))

    response = client.post(
        "/api/invoices/drafts/check",
        json={
            "user_id": user.id,
            "service_period_start": "2026-12-01T00:00:00",
            "service_period_end": "2027-01-01T00:00:00",
        },
    )

    assert response.status_code == 200
    body = response.json()
    # Ende liegt (vom Testlauf aus gesehen) in der Zukunft oder nicht – nur
    # die Struktur und die älteren Ladevorgänge prüfen
    assert body["earlier_sessions"] == 1
    assert body["existing_draft_id"] is None
    assert body["overlapping_runs"] == []
    assert "period_end_in_future" in body

    invalid = client.post(
        "/api/invoices/drafts/check",
        json={
            "user_id": user.id,
            "service_period_start": "2026-12-01T00:00:00",
            "service_period_end": "2026-12-01T00:00:00",
        },
    )

    assert invalid.status_code == 422
