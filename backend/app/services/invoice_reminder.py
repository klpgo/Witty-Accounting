"""
Mahnung (Zahlungserinnerung) zu einer finalisierten Rechnung.

Der Administrator löst den Versand auf der Detailseite der Rechnung aus.
Betreff und Text stehen je Sprache in den Einstellungen; ohne eigenen Text
gilt der Standardtext unten. Platzhalter in geschweiften Klammern werden
beim Versand ersetzt, auf Deutsch und auf Englisch benannt (beide Namen
funktionieren in beiden Sprachen).

Die Rechnung geht als PDF mit; Kunden mit Zustellung über das Portal
bekommen statt des Anhangs nur den Link. Kunden mit Postversand erhalten
die Mahnung per E-Mail, sofern eine Adresse hinterlegt ist.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr
import re

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.i18n import normalize_language
from app.models.global_settings import GlobalSettings
from app.models.invoice import Invoice
from app.services.invoice_archive import (
    InvoiceArchiveError,
    get_archived_invoice_pdf,
)
from app.services.invoice_email import (
    InvoiceEmailNotFoundError,
    InvoiceEmailRecipientError,
    InvoiceEmailStateError,
    deliver_email_message,
    load_smtp_configuration,
    sign_invoice_message,
)
from app.utils.locale_format import format_date, format_money
from app.utils.utc import utc_now


# Platzhalter: Schlüssel intern, je Schlüssel der deutsche und der englische
# Name
PLACEHOLDER_NAMES: dict[str, tuple[str, str]] = {
    "name": ("name", "name"),
    "invoice_number": ("rechnungsnummer", "invoice_number"),
    "invoice_date": ("rechnungsdatum", "invoice_date"),
    "due_date": ("faellig_am", "due_date"),
    "amount": ("betrag", "amount"),
    "link": ("link", "link"),
    "sender": ("absender", "sender"),
    "reminder_number": ("mahnung_nr", "reminder_number"),
}

_NAME_TO_KEY: dict[str, str] = {
    name: key
    for key, names in PLACEHOLDER_NAMES.items()
    for name in names
}

_PLACEHOLDER_PATTERN = re.compile(r"\{([A-Za-z_]+)\}")


DEFAULT_REMINDER_TEXTS: dict[str, tuple[str, str]] = {
    "de": (
        "Zahlungserinnerung zur Rechnung {rechnungsnummer}",
        "Guten Tag {name},\n"
        "\n"
        "zu unserer Rechnung {rechnungsnummer} vom {rechnungsdatum} über "
        "{betrag} konnten wir bis heute keinen Zahlungseingang feststellen. "
        "Die Rechnung war am {faellig_am} fällig.\n"
        "\n"
        "Bitte überweisen Sie den Betrag in den nächsten Tagen. Die Rechnung "
        "können Sie jederzeit hier abrufen:\n"
        "{link}\n"
        "\n"
        "Sollte sich Ihre Zahlung mit dieser Erinnerung überschnitten haben, "
        "betrachten Sie dieses Schreiben bitte als gegenstandslos.\n"
        "\n"
        "Mit freundlichen Grüßen\n"
        "{absender}\n",
    ),
    "en": (
        "Payment reminder for invoice {invoice_number}",
        "Hello {name},\n"
        "\n"
        "we have not yet received payment for our invoice {invoice_number} "
        "of {invoice_date} amounting to {amount}. The invoice was due on "
        "{due_date}.\n"
        "\n"
        "Please transfer the amount within the next few days. You can view "
        "the invoice at any time here:\n"
        "{link}\n"
        "\n"
        "If your payment has crossed with this reminder, please disregard "
        "this message.\n"
        "\n"
        "Kind regards\n"
        "{sender}\n",
    ),
}


class InvoiceReminderTemplateError(ValueError):
    """Der Mahnungstext enthält unbekannte Platzhalter."""


@dataclass(frozen=True)
class InvoiceReminderResult:
    recipient_email: str
    subject: str
    reminder_count: int
    last_reminder_at: datetime


def allowed_placeholders() -> list[str]:
    """Alle erlaubten Platzhalter (für Hinweise und Fehlermeldungen)."""
    return sorted(_NAME_TO_KEY)


def validate_template(text: str | None) -> None:
    """Fehler, wenn der Text Platzhalter enthält, die es nicht gibt."""
    if not text:
        return

    unknown = sorted(
        {
            name
            for name in _PLACEHOLDER_PATTERN.findall(text)
            if name not in _NAME_TO_KEY
        }
    )

    if unknown:
        placeholders = ", ".join("{" + name + "}" for name in unknown)
        allowed = ", ".join(
            "{" + name + "}" for name in allowed_placeholders()
        )

        raise InvoiceReminderTemplateError(
            "Unknown placeholder(s) in the reminder text: "
            f"{placeholders}. Allowed: {allowed}."
        )


def render_template(text: str, values: dict[str, str]) -> str:
    """Platzhalter ersetzen; anderer Text in Klammern bleibt stehen."""

    def replace(match: re.Match[str]) -> str:
        key = _NAME_TO_KEY.get(match.group(1))

        if key is None:
            return match.group(0)

        return values.get(key, "")

    return _PLACEHOLDER_PATTERN.sub(replace, text)


def reminder_texts(
    global_settings: GlobalSettings | None,
    language: str | None,
) -> tuple[str, str]:
    """Betreff und Text in der Sprache; leer bedeutet Standardtext."""
    language = normalize_language(language)
    default_subject, default_body = DEFAULT_REMINDER_TEXTS[language]

    if global_settings is None:
        return default_subject, default_body

    subject = getattr(global_settings, f"reminder_subject_{language}", None)
    body = getattr(global_settings, f"reminder_body_{language}", None)

    return (
        (subject or "").strip() or default_subject,
        body if (body or "").strip() else default_body,
    )


def portal_invoice_url(
    global_settings: GlobalSettings | None,
    invoice_id: int,
) -> str:
    base_url = (
        global_settings.frontend_base_url
        if global_settings is not None
        else settings.frontend_base_url
    ).strip().rstrip("/")

    return f"{base_url}/invoices/{invoice_id}"


def placeholder_values(
    invoice: Invoice,
    *,
    sender_name: str,
    link: str,
    reminder_number: int,
) -> dict[str, str]:
    locale = invoice.locale

    return {
        "name": invoice.recipient_name,
        "invoice_number": invoice.invoice_number or "",
        "invoice_date": (
            format_date(invoice.issue_date, locale)
            if invoice.issue_date is not None
            else "–"
        ),
        "due_date": (
            format_date(invoice.due_date, locale)
            if invoice.due_date is not None
            else "–"
        ),
        "amount": format_money(invoice.total_gross, invoice.currency, locale),
        "link": link,
        "sender": sender_name,
        "reminder_number": str(reminder_number),
    }


def check_reminder_allowed(invoice: Invoice) -> None:
    if invoice.status != "finalized" or not invoice.invoice_number:
        raise InvoiceEmailStateError(
            "Only finalized invoices can be reminded."
        )

    if invoice.document_type != "invoice":
        raise InvoiceEmailStateError(
            "No reminder can be sent for a cancellation invoice."
        )

    if invoice.cancellation_invoice is not None:
        raise InvoiceEmailStateError(
            "The invoice has been cancelled or a cancellation is in "
            "progress."
        )

    if invoice.total_gross <= 0:
        raise InvoiceEmailStateError(
            "The invoice has no amount to be paid."
        )


def send_invoice_reminder(
    db: Session,
    *,
    invoice_id: int,
) -> InvoiceReminderResult:
    invoice = db.scalar(
        select(Invoice)
        .options(
            selectinload(Invoice.user),
            selectinload(Invoice.cancellation_invoice),
        )
        .where(Invoice.id == invoice_id)
    )

    if invoice is None:
        raise InvoiceEmailNotFoundError(
            f"Invoice {invoice_id} was not found."
        )

    check_reminder_allowed(invoice)

    user = invoice.user

    if user is None:
        raise InvoiceEmailRecipientError(
            "No user is assigned to the invoice."
        )

    recipient_email = (user.email or "").strip()

    if not recipient_email:
        raise InvoiceEmailRecipientError(
            "No email address is stored for the user."
        )

    is_portal_delivery = (
        not user.invoice_delivery_email
        and not user.invoice_delivery_post
    )

    smtp_configuration = load_smtp_configuration(db)
    global_settings = db.get(GlobalSettings, 1)

    pdf_data: bytes | None = None
    pdf_filename: str | None = None

    if not is_portal_delivery:
        try:
            archived_pdf = get_archived_invoice_pdf(
                db,
                invoice_id=invoice.id,
            )
        except InvoiceArchiveError as exc:
            raise InvoiceEmailStateError(
                f"The archived invoice PDF is not available: {exc}"
            ) from exc

        pdf_data = archived_pdf.absolute_path.read_bytes()
        pdf_filename = archived_pdf.absolute_path.name

    reminder_number = invoice.reminder_count + 1
    subject_template, body_template = reminder_texts(
        global_settings,
        invoice.language,
    )
    values = placeholder_values(
        invoice,
        sender_name=smtp_configuration.from_name,
        link=portal_invoice_url(global_settings, invoice.id),
        reminder_number=reminder_number,
    )

    message = EmailMessage()
    message["From"] = formataddr(
        (
            smtp_configuration.from_name,
            smtp_configuration.from_address,
        )
    )
    message["To"] = recipient_email
    # Zeilenumbrüche im Betreff sind nicht erlaubt
    message["Subject"] = " ".join(
        render_template(subject_template, values).split()
    )
    message.set_content(
        render_template(body_template, values).rstrip("\n") + "\n",
        subtype="plain",
        charset="utf-8",
    )

    if pdf_data is not None and pdf_filename is not None:
        message.add_attachment(
            pdf_data,
            maintype="application",
            subtype="pdf",
            filename=pdf_filename,
        )

    signed_message = sign_invoice_message(
        db,
        message=message,
        sender_email=smtp_configuration.from_address,
    )

    deliver_email_message(
        smtp_configuration,
        message=message,
        recipient_email=recipient_email,
        signed_message=signed_message,
        delivery_error_message=(
            "The payment reminder could not be sent by email."
        ),
    )

    timestamp = utc_now()
    invoice.reminder_count = reminder_number
    invoice.last_reminder_at = timestamp
    db.commit()

    return InvoiceReminderResult(
        recipient_email=recipient_email,
        subject=str(message["Subject"]),
        reminder_count=reminder_number,
        last_reminder_at=timestamp,
    )
