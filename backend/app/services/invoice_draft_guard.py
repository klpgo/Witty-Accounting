"""
Absicherung manueller Korrekturen an Rechnungsentwürfen.

- ``regenerate_invoice_draft``: Entwurf in einem Schritt löschen und mit
  demselben Kunden und Leistungszeitraum neu erstellen (z. B. nach einer
  korrigierten Kartenzuordnung). Entwürfe der automatischen Abrechnung
  bleiben ihrem Lauf zugeordnet und durchlaufen die Prüfung durch den
  Kunden erneut.
- ``check_draft_period``: Hinweise vor dem manuellen Anlegen eines
  Entwurfs (Zeitraum noch nicht abgeschlossen, ältere offene Ladevorgänge,
  Überschneidung mit der automatischen Abrechnung oder einem anderen
  Entwurf).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.billing_run import BillingRun
from app.models.charging_session import (
    ChargingSession,
    billable_state_filter,
)
from app.models.global_settings import GlobalSettings
from app.models.invoice import (
    REVIEW_IN_REVIEW,
    REVIEW_ON_HOLD,
    Invoice,
)
from app.models.monthly_base_fee_charge import MonthlyBaseFeeCharge
from app.models.rfid_card_assignment import RFIDCardAssignment
from app.services.auto_billing import (
    local_now,
    overlapping_draft,
    send_review_notification,
)
from app.services.invoicing import (
    InvoiceDraftError,
    InvoiceNotFoundError,
    _charge_slice,
    create_invoice_draft,
)

logger = logging.getLogger(__name__)


class InvoiceRegenerateStateError(InvoiceDraftError):
    """Der Beleg kann nicht neu erstellt werden."""


# --- Entwurf neu erstellen -------------------------------------------------


def release_draft_base_fees(db: Session, invoice: Invoice) -> None:
    """
    Grundgebühren des Entwurfs freigeben, damit der Entwurf gelöscht werden
    kann (der Foreign Key verwendet ON DELETE RESTRICT) und ein neuer
    Entwurf dieselben Einträge wieder übernimmt.
    """
    charges = db.scalars(
        select(MonthlyBaseFeeCharge)
        .where(MonthlyBaseFeeCharge.invoice_id == invoice.id)
        .with_for_update()
    ).all()

    for charge in charges:
        charge.invoice_id = None
        charge.invoiced = False

    db.flush()


def _is_whole_month(start: date, end: date) -> bool:
    if start.day != 1:
        return False

    next_month = (start.replace(day=28) + timedelta(days=4)).replace(day=1)

    return end == next_month


def infer_prorate_base_fee(db: Session, invoice: Invoice) -> bool:
    """
    Wurde die Grundgebühr des Entwurfs anteilig berechnet? Die Einstellung
    wird nicht am Entwurf gespeichert. Entwürfe der automatischen Abrechnung
    rechnen immer anteilig; sonst zeigt ein nur teilweise abgerechneter
    Monat die anteilige Berechnung. Bei ganzen Kalendermonaten ergeben
    beide Varianten dasselbe.
    """
    if invoice.billing_run_id is not None:
        return True

    charges = db.scalars(
        select(MonthlyBaseFeeCharge).where(
            MonthlyBaseFeeCharge.invoice_id == invoice.id
        )
    ).all()

    return any(
        not _is_whole_month(*_charge_slice(charge)) for charge in charges
    )


@dataclass
class RegenerateResult:
    invoice: Invoice
    previous_invoice_id: int
    # Prüf-E-Mail an den Kunden versendet (nur Entwürfe der automatischen
    # Abrechnung, die nicht wegen einer Nachfrage angehalten sind)
    review_notified: bool = False


def regenerate_invoice_draft(
    db: Session,
    invoice_id: int,
    *,
    prorate_base_fee: bool | None = None,
    now: datetime | None = None,
) -> RegenerateResult:
    """
    Entwurf mit demselben Kunden und Leistungszeitraum neu erstellen.

    Löschen und Neuerstellen laufen in einer Transaktion: scheitert die
    Neuerstellung, bleibt der bisherige Entwurf unverändert erhalten.

    Entwürfe der automatischen Abrechnung behalten ihren Lauf. Bei einer
    Nachfrage des Kunden ("on_hold") bleibt der Entwurf angehalten; der
    Administrator finalisiert ihn wie bisher selbst. Sonst wird der neue
    Entwurf dem Kunden erneut zur Prüfung gesendet, mit voller Prüffrist.
    """
    invoice = db.get(Invoice, invoice_id)

    if invoice is None:
        raise InvoiceNotFoundError(f"Invoice {invoice_id} was not found.")

    if invoice.status != "draft" or invoice.document_type != "invoice":
        raise InvoiceRegenerateStateError(
            "Only an invoice draft can be regenerated."
        )

    if invoice.user_id is None:
        raise InvoiceRegenerateStateError(
            "The draft has no customer and cannot be regenerated."
        )

    previous_id = invoice.id
    user_id = invoice.user_id
    period_start = invoice.service_period_start
    period_end = invoice.service_period_end
    billing_run_id = invoice.billing_run_id
    review_status = invoice.review_status
    inquiry_at = invoice.inquiry_at

    if prorate_base_fee is None:
        prorate_base_fee = infer_prorate_base_fee(db, invoice)

    try:
        release_draft_base_fees(db, invoice)
        db.delete(invoice)
        db.flush()
    except Exception:
        db.rollback()
        raise

    # create_invoice_draft bestätigt die Transaktion erst am Ende und
    # macht sie bei Fehlern rückgängig; Fehler vor dem Anlegen (z. B.
    # fehlender Tarif) werfen ohne Rollback, daher hier zurücksetzen.
    try:
        new_invoice = create_invoice_draft(
            db,
            user_id=user_id,
            service_period_start=period_start,
            service_period_end=period_end,
            prorate_base_fee=prorate_base_fee,
        )
    except Exception:
        db.rollback()
        raise

    result = RegenerateResult(
        invoice=new_invoice,
        previous_invoice_id=previous_id,
    )

    if billing_run_id is None:
        return result

    global_settings = db.get(GlobalSettings, 1)
    review_days = (
        global_settings.auto_billing_review_days
        if global_settings is not None
        else 0
    )

    new_invoice.billing_run_id = billing_run_id
    new_invoice.review_due_date = local_now(now).date() + timedelta(
        days=review_days
    )
    new_invoice.notification_attempts = 0
    new_invoice.notification_error = None

    if review_status == REVIEW_ON_HOLD:
        new_invoice.review_status = REVIEW_ON_HOLD
        new_invoice.inquiry_at = inquiry_at
        db.commit()
        db.refresh(new_invoice)
        return result

    new_invoice.review_status = REVIEW_IN_REVIEW
    db.commit()

    # Fehler beim Versand werden am Entwurf festgehalten und vom
    # Scheduler erneut versucht (retry_review_notifications). Der neue
    # Entwurf ist bereits gespeichert; ein unerwarteter Fehler darf die
    # Antwort nicht scheitern lassen.
    try:
        result.review_notified = send_review_notification(db, new_invoice)
    except Exception as exc:
        db.rollback()
        logger.exception(
            "Regenerated draft %s: review email failed",
            new_invoice.id,
        )
        new_invoice.notification_attempts = 1
        new_invoice.notification_error = (
            f"Unexpected error: {type(exc).__name__}"
        )
        db.commit()

    db.refresh(new_invoice)

    return result


# --- Prüfung vor dem manuellen Anlegen -------------------------------------


@dataclass
class OverlappingRun:
    id: int
    period_start: datetime
    period_end: datetime
    # gleicher Zeitraum wie der Entwurf
    same_period: bool


@dataclass
class DraftPeriodCheck:
    # Ende des Zeitraums liegt nach jetzt: Monat noch nicht abgeschlossen,
    # Grundgebühren laufender Monate würden berechnet
    period_end_in_future: bool = False
    # offene Ladevorgänge, die vor dem Zeitraum enden; sie kämen trotzdem
    # in den Entwurf (Nachzügler)
    earlier_sessions: int = 0
    earliest_earlier_session_end: datetime | None = None
    # bereits vorhandener Entwurf des Kunden im Zeitraum
    existing_draft_id: int | None = None
    overlapping_runs: list[OverlappingRun] = field(default_factory=list)


def check_draft_period(
    db: Session,
    *,
    user_id: int,
    service_period_start: datetime,
    service_period_end: datetime,
    now: datetime | None = None,
) -> DraftPeriodCheck:
    check = DraftPeriodCheck(
        period_end_in_future=service_period_end > local_now(now),
    )

    session_filters = [
        RFIDCardAssignment.user_id == user_id,
        ChargingSession.end_time < service_period_start,
        ChargingSession.invoiced.is_(False),
        ChargingSession.discarded_at.is_(None),
        billable_state_filter(),
    ]

    global_settings = db.get(GlobalSettings, 1)

    if (
        global_settings is not None
        and global_settings.billing_start_date is not None
    ):
        session_filters.append(
            ChargingSession.start_time
            >= datetime.combine(global_settings.billing_start_date, time.min)
        )

    count, earliest_end = db.execute(
        select(
            func.count(ChargingSession.id),
            func.min(ChargingSession.end_time),
        )
        .join(
            RFIDCardAssignment,
            ChargingSession.rfid_assignment_id == RFIDCardAssignment.id,
        )
        .where(*session_filters)
    ).one()

    check.earlier_sessions = int(count or 0)
    check.earliest_earlier_session_end = earliest_end

    existing = overlapping_draft(
        db,
        user_id,
        service_period_start,
        service_period_end,
    )
    check.existing_draft_id = existing.id if existing is not None else None

    runs = db.scalars(
        select(BillingRun)
        .where(
            BillingRun.period_start < service_period_end,
            BillingRun.period_end > service_period_start,
        )
        .order_by(BillingRun.period_start)
    ).all()

    check.overlapping_runs = [
        OverlappingRun(
            id=run.id,
            period_start=run.period_start,
            period_end=run.period_end,
            same_period=(
                run.period_start == service_period_start
                and run.period_end == service_period_end
            ),
        )
        for run in runs
    ]

    return check
