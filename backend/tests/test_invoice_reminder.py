"""Mahnung (Zahlungserinnerung) zu einer Rechnung per E-Mail."""
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.models.global_settings import GlobalSettings
from app.models.invoice import Invoice
from app.services.invoice_email import (
    InvoiceEmailDeliveryError,
    InvoiceEmailRecipientError,
    InvoiceEmailStateError,
)
from app.services.invoice_reminder import (
    InvoiceReminderTemplateError,
    render_template,
    send_invoice_reminder,
    validate_template,
)
from tests.test_invoice_email import (  # noqa: F401 (Fixtures)
    FailingSMTP,
    FakeSMTP,
    archive_invoice,
    configure_mail_settings,
    create_finalized_invoice,
    database_session,
)


@pytest.fixture
def archived_invoice(
    database_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Invoice:
    invoice = create_finalized_invoice(database_session)
    archive_invoice(database_session, invoice, tmp_path)

    monkeypatch.setattr(
        "app.services.invoice_email.smtplib.SMTP",
        FakeSMTP,
    )

    return invoice


def plain_text(message) -> str:
    return message.get_body(preferencelist=("plain",)).get_content()


def test_sends_default_reminder_with_pdf_and_counts_it(
    database_session: Session,
    archived_invoice: Invoice,
) -> None:
    result = send_invoice_reminder(
        database_session,
        invoice_id=archived_invoice.id,
    )

    assert result.recipient_email == "recipient@example.test"
    assert result.subject == "Zahlungserinnerung zur Rechnung RE-2026-000001"
    assert result.reminder_count == 1

    message = FakeSMTP.instances[0].message
    assert message is not None
    assert message["Subject"] == result.subject

    text = plain_text(message)
    assert text.startswith("Guten Tag Mail Empfänger,\n")
    assert "RE-2026-000001 vom 05.07.2026 über 2,62 EUR" in text
    assert "am 19.07.2026 fällig" in text
    assert f"/invoices/{archived_invoice.id}\n" in text
    assert text.endswith("Erika Mustermann\n")
    assert "{" not in text

    attachments = list(message.iter_attachments())
    assert [part.get_filename() for part in attachments] == [
        "RE-2026-000001.pdf"
    ]

    database_session.refresh(archived_invoice)
    assert archived_invoice.reminder_count == 1
    assert archived_invoice.last_reminder_at is not None

    second = send_invoice_reminder(
        database_session,
        invoice_id=archived_invoice.id,
    )
    assert second.reminder_count == 2


def test_uses_configured_text_in_invoice_language(
    database_session: Session,
    archived_invoice: Invoice,
) -> None:
    database_session.add(
        GlobalSettings(
            id=1,
            app_name="Witty",
            frontend_base_url="https://witty.example.test",
            reminder_subject_en="Reminder no. {reminder_number}: {invoice_number}",
            reminder_body_en=(
                "Dear {name}, please pay {betrag} by now. {unknown} stays."
            ),
            reminder_subject_de="Wird nicht verwendet",
        )
    )
    archived_invoice.language = "en"
    archived_invoice.locale = "en-GB"
    database_session.commit()

    result = send_invoice_reminder(
        database_session,
        invoice_id=archived_invoice.id,
    )

    assert result.subject == "Reminder no. 1: RE-2026-000001"

    message = FakeSMTP.instances[0].message
    assert message is not None
    assert plain_text(message) == (
        "Dear Mail Empfänger, please pay EUR 2.62 by now. {unknown} stays.\n"
    )


def test_portal_customer_gets_link_without_attachment(
    database_session: Session,
    archived_invoice: Invoice,
) -> None:
    assert archived_invoice.user is not None
    archived_invoice.user.invoice_delivery_email = False
    archived_invoice.user.invoice_delivery_post = False
    database_session.commit()

    send_invoice_reminder(database_session, invoice_id=archived_invoice.id)

    message = FakeSMTP.instances[0].message
    assert message is not None
    assert list(message.iter_attachments()) == []
    assert f"/invoices/{archived_invoice.id}" in plain_text(message)


def test_postal_customer_is_reminded_by_email(
    database_session: Session,
    archived_invoice: Invoice,
) -> None:
    assert archived_invoice.user is not None
    archived_invoice.user.invoice_delivery_email = False
    archived_invoice.user.invoice_delivery_post = True
    database_session.commit()

    send_invoice_reminder(database_session, invoice_id=archived_invoice.id)

    message = FakeSMTP.instances[0].message
    assert message is not None
    assert len(list(message.iter_attachments())) == 1


def test_rejects_draft(
    database_session: Session,
    archived_invoice: Invoice,
) -> None:
    archived_invoice.status = "draft"
    database_session.commit()

    with pytest.raises(InvoiceEmailStateError):
        send_invoice_reminder(
            database_session,
            invoice_id=archived_invoice.id,
        )

    assert FakeSMTP.instances == []


def test_rejects_cancelled_invoice(
    database_session: Session,
    archived_invoice: Invoice,
) -> None:
    cancellation = Invoice(
        invoice_number="ST-2026-000001",
        document_type="cancellation",
        original_invoice_id=archived_invoice.id,
        user_id=archived_invoice.user_id,
        issuer_name=archived_invoice.issuer_name,
        issuer_address=archived_invoice.issuer_address,
        recipient_name=archived_invoice.recipient_name,
        recipient_address=archived_invoice.recipient_address,
        status="finalized",
        issue_date=date(2026, 7, 20),
        service_period_start=archived_invoice.service_period_start,
        service_period_end=archived_invoice.service_period_end,
        currency="EUR",
        total_net=Decimal("-2.20"),
        vat_amount=Decimal("-0.42"),
        total_gross=Decimal("-2.62"),
    )
    database_session.add(cancellation)
    database_session.commit()

    with pytest.raises(InvoiceEmailStateError, match="cancelled"):
        send_invoice_reminder(
            database_session,
            invoice_id=archived_invoice.id,
        )

    with pytest.raises(InvoiceEmailStateError, match="cancellation invoice"):
        send_invoice_reminder(
            database_session,
            invoice_id=cancellation.id,
        )


def test_rejects_user_without_email(
    database_session: Session,
    archived_invoice: Invoice,
) -> None:
    assert archived_invoice.user is not None
    archived_invoice.user.email = " "
    database_session.commit()

    with pytest.raises(InvoiceEmailRecipientError):
        send_invoice_reminder(
            database_session,
            invoice_id=archived_invoice.id,
        )


def test_failed_delivery_is_not_counted(
    database_session: Session,
    archived_invoice: Invoice,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.services.invoice_email.smtplib.SMTP",
        FailingSMTP,
    )

    with pytest.raises(InvoiceEmailDeliveryError):
        send_invoice_reminder(
            database_session,
            invoice_id=archived_invoice.id,
        )

    database_session.refresh(archived_invoice)
    assert archived_invoice.reminder_count == 0
    assert archived_invoice.last_reminder_at is None


def test_template_validation_and_rendering() -> None:
    validate_template("{rechnungsnummer} {invoice_number} {mahnung_nr}")
    validate_template(None)

    with pytest.raises(InvoiceReminderTemplateError, match=r"\{kunde\}"):
        validate_template("Hallo {kunde}")

    assert render_template(
        "{name}: {betrag} / {amount} {x}",
        {"name": "A", "amount": "1,00 EUR"},
    ) == "A: 1,00 EUR / 1,00 EUR {x}"
