from collections.abc import Generator
from datetime import date, datetime
from decimal import Decimal
from email.message import EmailMessage
from pathlib import Path
import smtplib
import ssl
from cryptography.fernet import Fernet
from pydantic import SecretStr

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.database import Base
from app.models.charging_session import (
    ChargingSession,
)
from app.models.invoice import Invoice, InvoiceItem
from app.models.rfid_card import RFIDCard
from app.models.user import User
from app.services.invoice_archive import (
    archive_invoice_pdf,
)
from app.models.global_settings import GlobalSettings

from app.services.invoice_email import (
    InvoiceEmailConfigurationError,
    InvoiceEmailDeliveryError,
    InvoiceEmailRecipientError,
    InvoiceEmailStateError,
    send_invoice_email,
    send_smime_test_email,
    send_smtp_test_email,
)
from app.services.smime import SmimeSigningError
from app.services.smtp_secret import (
    encrypt_smime_password,
    encrypt_smtp_password,
)


class FakeSMTP:
    instances: list["FakeSMTP"] = []

    def __init__(
        self,
        host: str,
        port: int,
        timeout: float,
    ) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self.login_username: str | None = None
        self.login_password: str | None = None
        self.ehlo_calls = 0
        self.starttls_called = False
        self.starttls_context: (
            ssl.SSLContext | None
        ) = None
        self.message: EmailMessage | None = None
        self.mail_from: str | None = None
        self.rcpt_tos: list[str] | None = None
        self.raw_message: bytes | None = None

        self.instances.append(self)

    def __enter__(self) -> "FakeSMTP":
        return self

    def __exit__(
        self,
        exc_type: object,
        exc_value: object,
        traceback: object,
    ) -> bool:
        return False

    def ehlo(self) -> tuple[int, bytes]:
        self.ehlo_calls += 1
        return 250, b"OK"

    def starttls(
        self,
        *,
        context: ssl.SSLContext,
    ) -> tuple[int, bytes]:
        self.starttls_called = True
        self.starttls_context = context
        return 220, b"Ready to start TLS"

    def login(
        self,
        user: str,
        password: str,
    ) -> tuple[int, bytes]:
        self.login_username = user
        self.login_password = password
        return 235, b"Authentication successful"

    def send_message(
        self,
        message: EmailMessage,
    ) -> dict[str, tuple[int, bytes]]:
        self.message = message
        return {}

    def sendmail(
        self,
        from_addr: str,
        to_addrs: list[str],
        msg: str | bytes,
    ) -> dict[str, tuple[int, bytes]]:
        self.mail_from = from_addr
        self.rcpt_tos = list(to_addrs)
        self.raw_message = (
            msg.encode()
            if isinstance(msg, str)
            else msg
        )

        return {}


class FailingSMTP(FakeSMTP):
    def send_message(
        self,
        message: EmailMessage,
    ) -> dict[str, tuple[int, bytes]]:
        raise smtplib.SMTPException(
            "Testfehler"
        )

    def sendmail(
        self,
        from_addr: str,
        to_addrs: list[str],
        msg: str | bytes,
    ) -> dict[str, tuple[int, bytes]]:
        raise smtplib.SMTPException(
            "Testfehler"
        )


@pytest.fixture
def database_session() -> Generator[
    Session,
    None,
    None,
]:
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={
            "check_same_thread": False,
        },
        poolclass=StaticPool,
    )

    Base.metadata.create_all(engine)

    with Session(engine) as db:
        yield db

    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture(autouse=True)
def configure_mail_settings(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    FakeSMTP.instances.clear()

    monkeypatch.setattr(
        settings,
        "smtp_settings_encryption_key",
        SecretStr(
            Fernet.generate_key().decode("ascii")
        ),
    )
    monkeypatch.setattr(
        settings,
        "invoice_pdf_archive_dir",
        tmp_path,
    )
    monkeypatch.setattr(
        settings,
        "smtp_host",
        "smtp.example.test",
    )
    monkeypatch.setattr(
        settings,
        "smtp_port",
        2525,
    )
    monkeypatch.setattr(
        settings,
        "smtp_username",
        None,
    )
    monkeypatch.setattr(
        settings,
        "smtp_password",
        None,
    )
    monkeypatch.setattr(
        settings,
        "smtp_timeout_seconds",
        7.5,
    )
    monkeypatch.setattr(
        settings,
        "smtp_starttls",
        False,
    )
    monkeypatch.setattr(
        settings,
        "mail_from_address",
        "rechnung@example.test",
    )
    monkeypatch.setattr(
        settings,
        "mail_from_name",
        "Erika Mustermann",
    )
    monkeypatch.setattr(
        settings,
        "mail_smime_enabled",
        False,
    )
    monkeypatch.setattr(
        settings,
        "mail_smime_pkcs12_path",
        None,
    )
    monkeypatch.setattr(
        settings,
        "mail_smime_pkcs12_password_file",
        None,
    )


def create_finalized_invoice(
    db: Session,
) -> Invoice:
    user = User(
        email="recipient@example.test",
        password_hash="not-used",
        first_name="Mail",
        last_name="Empfänger",
        address=(
            "Musterweg 5\n"
            "54321 Musterstadt"
        ),
        phone=None,
        invoice_delivery_email=True,
        invoice_delivery_post=False,
        active=True,
        is_admin=False,
    )

    card = RFIDCard(
        rfid_number="MAIL-CARD",
        description="Mailtest",
        active=True,
    )

    charging_session = ChargingSession(
        hager_session_id=None,
        station_id="WB2",
        start_time=datetime(
            2026,
            6,
            17,
            10,
            0,
        ),
        end_time=datetime(
            2026,
            6,
            17,
            11,
            0,
        ),
        rfid_card=card,
        energy_total_kwh=10.0,
        energy_pv_kwh=4.0,
        cost_grid_net=Decimal("1.8000"),
        cost_pv_net=Decimal("0.4000"),
        vat_rate=Decimal("19.00"),
        invoiced=True,
        invoice_id=None,
        import_hash="m" * 64,
        source="xlsx",
    )

    invoice = Invoice(
        invoice_number="RE-2026-000001",
        document_type="invoice",
        user=user,
        issuer_name="Witty Accounting GmbH",
        issuer_address=(
            "Teststraße 1\n"
            "12345 Teststadt"
        ),
        issuer_tax_number="123/456/78901",
        issuer_vat_id=None,
        recipient_name="Mail Empfänger",
        recipient_address=(
            "Musterweg 5\n"
            "54321 Musterstadt"
        ),
        status="finalized",
        issue_date=date(2026, 7, 5),
        due_date=date(2026, 7, 19),
        service_period_start=datetime(
            2026,
            6,
            1,
        ),
        service_period_end=datetime(
            2026,
            7,
            1,
        ),
        currency="EUR",
        total_net=Decimal("2.20"),
        vat_amount=Decimal("0.42"),
        total_gross=Decimal("2.62"),
        finalized_at=datetime(
            2026,
            7,
            5,
            10,
            0,
        ),
        pdf_storage_path=None,
        pdf_sha256=None,
        pdf_size_bytes=None,
        pdf_created_at=None,
    )

    invoice.items = [
        InvoiceItem(
            item_type="charging_session",
            charging_session=charging_session,
            position_number=1,
            description="Ladevorgang",
            session_start=datetime(
                2026,
                6,
                17,
                10,
                0,
            ),
            session_end=datetime(
                2026,
                6,
                17,
                11,
                0,
            ),
            station_id="WB2",
            energy_total_kwh=Decimal(
                "10.0000"
            ),
            energy_grid_kwh=Decimal(
                "6.0000"
            ),
            energy_pv_kwh=Decimal(
                "4.0000"
            ),
            grid_price_net=Decimal(
                "0.3000"
            ),
            pv_price_net=Decimal(
                "0.1000"
            ),
            cost_grid_net=Decimal(
                "1.8000"
            ),
            cost_pv_net=Decimal(
                "0.4000"
            ),
            net_amount=Decimal("2.2000"),
            vat_rate=Decimal("19.00"),
            vat_amount=Decimal("0.42"),
            gross_amount=Decimal("2.62"),
        )
    ]

    db.add(invoice)
    db.flush()

    charging_session.invoice_id = invoice.id

    db.commit()
    db.refresh(invoice)

    return invoice


def archive_invoice(
    db: Session,
    invoice: Invoice,
    tmp_path: Path,
) -> None:
    archive_invoice_pdf(
        db,
        invoice_id=invoice.id,
        archive_root=tmp_path,
    )


def test_sends_archived_invoice_pdf(
    database_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invoice = create_finalized_invoice(
        database_session
    )
    archive_invoice(
        database_session,
        invoice,
        tmp_path,
    )

    monkeypatch.setattr(
        "app.services.invoice_email.smtplib.SMTP",
        FakeSMTP,
    )

    result = send_invoice_email(
        database_session,
        invoice_id=invoice.id,
    )

    assert result.recipient_email == (
        "recipient@example.test"
    )
    assert result.subject == (
        "Rechnung RE-2026-000001"
    )

    assert len(FakeSMTP.instances) == 1

    smtp = FakeSMTP.instances[0]

    assert smtp.host == "smtp.example.test"
    assert smtp.port == 2525
    assert smtp.timeout == 7.5
    assert smtp.ehlo_calls == 1
    assert smtp.starttls_called is False
    assert smtp.login_username is None
    assert smtp.login_password is None

    message = smtp.message

    assert message is not None
    assert message["From"] == (
        "Erika Mustermann "
        "<rechnung@example.test>"
    )
    assert message["To"] == (
        "recipient@example.test"
    )
    assert message["Subject"] == (
        "Rechnung RE-2026-000001"
    )

    plain_body = message.get_body(
        preferencelist=("plain",)
    )

    assert plain_body.get_content() == (
        "Guten Tag,\n\n"
        "im Anhang erhalten Sie Ihre "
        "Ladestrom-Rechnung RE-2026-000001 "
        "als PDF-Datei.\n\n"
        "Mit freundlichen Grüßen\n"
        "Erika Mustermann\n"
    )
    assert (
        "RE-2026-000001"
        in plain_body.get_content()
    )

    attachments = list(
        message.iter_attachments()
    )

    assert len(attachments) == 1

    attachment = attachments[0]

    assert (
        attachment.get_content_type()
        == "application/pdf"
    )
    assert attachment.get_filename() == (
        "RE-2026-000001.pdf"
    )

    pdf_data = attachment.get_payload(
        decode=True
    )

    assert pdf_data is not None
    assert pdf_data.startswith(b"%PDF")

def test_uses_database_smtp_settings_and_login(
    database_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invoice = create_finalized_invoice(
        database_session
    )
    archive_invoice(
        database_session,
        invoice,
        tmp_path,
    )

    database_session.add(
        GlobalSettings(
            id=1,
            smtp_use_database_settings=True,
            mail_sending_enabled=True,
            smtp_host="smtp.database.test",
            smtp_port=587,
            smtp_timeout_seconds=Decimal("12.50"),
            smtp_starttls=True,
            smtp_username="database-user",
            smtp_password_encrypted=(
                encrypt_smtp_password(
                    "database-password"
                )
            ),
            mail_from_address=(
                "database-sender@example.test"
            ),
            mail_from_name="Database Sender",
        )
    )
    database_session.commit()

    monkeypatch.setattr(
        "app.services.invoice_email.smtplib.SMTP",
        FakeSMTP,
    )

    result = send_invoice_email(
        database_session,
        invoice_id=invoice.id,
    )

    assert result.recipient_email == (
        "recipient@example.test"
    )

    assert len(FakeSMTP.instances) == 1

    smtp = FakeSMTP.instances[0]

    assert smtp.host == "smtp.database.test"
    assert smtp.port == 587
    assert smtp.timeout == 12.5
    assert smtp.starttls_called is True
    assert smtp.ehlo_calls == 2
    assert smtp.login_username == "database-user"
    assert smtp.login_password == (
        "database-password"
    )

    message = smtp.message

    assert message is not None
    assert message["From"] == (
        "Database Sender "
        "<database-sender@example.test>"
    )

    plain_body = message.get_body(
        preferencelist=("plain",)
    )

    assert plain_body is not None
    assert plain_body.get_content().endswith(
        "Mit freundlichen Grüßen\n"
        "Database Sender\n"
    )


def test_rejects_draft_invoice(
    database_session: Session,
) -> None:
    invoice = create_finalized_invoice(
        database_session
    )
    invoice.status = "draft"
    database_session.commit()

    with pytest.raises(
        InvoiceEmailStateError,
        match="finalized",
    ):
        send_invoice_email(
            database_session,
            invoice_id=invoice.id,
        )


def test_rejects_disabled_email_delivery(
    database_session: Session,
) -> None:
    invoice = create_finalized_invoice(
        database_session
    )

    assert invoice.user is not None

    invoice.user.invoice_delivery_email = False
    invoice.user.invoice_delivery_post = True
    database_session.commit()

    with pytest.raises(
        InvoiceEmailRecipientError,
        match="Postal delivery",
    ):
        send_invoice_email(
            database_session,
            invoice_id=invoice.id,
        )


def test_sends_portal_download_notification_without_pdf(
    database_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invoice = create_finalized_invoice(
        database_session
    )
    archive_invoice(
        database_session,
        invoice,
        tmp_path,
    )

    assert invoice.user is not None
    invoice.user.invoice_delivery_email = False
    invoice.user.invoice_delivery_post = False
    database_session.commit()

    monkeypatch.setattr(
        "app.services.invoice_email.smtplib.SMTP",
        FakeSMTP,
    )

    send_invoice_email(
        database_session,
        invoice_id=invoice.id,
    )

    message = FakeSMTP.instances[0].message
    assert message is not None
    assert list(message.iter_attachments()) == []

    plain_body = message.get_body(
        preferencelist=("plain",)
    )
    assert plain_body is not None
    assert (
        "steht im Portal zum Download bereit:\n"
        in plain_body.get_content()
    )
    assert "manuellen" not in plain_body.get_content()
    assert (
        f"/invoices/{invoice.id}"
        in plain_body.get_content()
    )


def test_rejects_missing_sender_address(
    database_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invoice = create_finalized_invoice(
        database_session
    )

    monkeypatch.setattr(
        settings,
        "mail_from_address",
        "   ",
    )

    with pytest.raises(
        InvoiceEmailConfigurationError,
        match="sender address",
    ):
        send_invoice_email(
            database_session,
            invoice_id=invoice.id,
        )


def test_reports_missing_archived_pdf(
    database_session: Session,
) -> None:
    invoice = create_finalized_invoice(
        database_session
    )

    with pytest.raises(
        InvoiceEmailStateError,
        match="archived",
    ):
        send_invoice_email(
            database_session,
            invoice_id=invoice.id,
        )


def test_wraps_smtp_delivery_error(
    database_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invoice = create_finalized_invoice(
        database_session
    )
    archive_invoice(
        database_session,
        invoice,
        tmp_path,
    )

    monkeypatch.setattr(
        "app.services.invoice_email.smtplib.SMTP",
        FailingSMTP,
    )

    with pytest.raises(
        InvoiceEmailDeliveryError,
        match="not be sent by email",
    ):
        send_invoice_email(
            database_session,
            invoice_id=invoice.id,
        )


def test_uses_starttls_when_enabled(
    database_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invoice = create_finalized_invoice(
        database_session
    )
    archive_invoice(
        database_session,
        invoice,
        tmp_path,
    )

    monkeypatch.setattr(
        settings,
        "smtp_starttls",
        True,
    )
    monkeypatch.setattr(
        "app.services.invoice_email.smtplib.SMTP",
        FakeSMTP,
    )

    send_invoice_email(
        database_session,
        invoice_id=invoice.id,
    )

    smtp = FakeSMTP.instances[0]

    assert smtp.starttls_called is True
    assert isinstance(
        smtp.starttls_context,
        ssl.SSLContext,
    )
    assert smtp.ehlo_calls == 2


def test_sends_signed_message_when_smime_enabled(
    database_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invoice = create_finalized_invoice(
        database_session
    )
    archive_invoice(
        database_session,
        invoice,
        tmp_path,
    )

    pkcs12_path = tmp_path / "signing.p12"
    password_file = tmp_path / "password"
    pkcs12_path.write_bytes(b"test-pkcs12-data")
    password_file.write_text(
        "certificate-password",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        settings,
        "mail_smime_enabled",
        True,
    )
    monkeypatch.setattr(
        settings,
        "mail_smime_pkcs12_path",
        pkcs12_path,
    )
    monkeypatch.setattr(
        settings,
        "mail_smime_pkcs12_password_file",
        password_file,
    )

    signed_bytes = (
        b"From: rechnung@example.test\r\n"
        b"To: recipient@example.test\r\n"
        b"Subject: Signed test\r\n"
        b"\r\n"
        b"Signed content"
    )

    sign_calls: list[
        tuple[
            EmailMessage,
            str,
            bytes,
            bytes,
        ]
    ] = []

    def fake_sign_message(
        *,
        message: EmailMessage,
        sender_email: str,
        pkcs12_data: bytes,
        password: bytes,
    ) -> bytes:
        sign_calls.append(
            (
                message,
                sender_email,
                pkcs12_data,
                password,
            )
        )

        return signed_bytes

    monkeypatch.setattr(
        "app.services.mail_smime.sign_message_from_data",
        fake_sign_message,
    )
    monkeypatch.setattr(
        "app.services.invoice_email.smtplib.SMTP",
        FakeSMTP,
    )

    result = send_invoice_email(
        database_session,
        invoice_id=invoice.id,
    )

    assert result.recipient_email == (
        "recipient@example.test"
    )
    assert result.subject == (
        "Rechnung RE-2026-000001"
    )

    assert len(sign_calls) == 1

    (
        unsigned_message,
        sender_email,
        used_pkcs12_data,
        used_password,
    ) = sign_calls[0]

    assert sender_email == "rechnung@example.test"
    assert used_pkcs12_data == b"test-pkcs12-data"
    assert used_password == b"certificate-password"
    assert unsigned_message["To"] == (
        "recipient@example.test"
    )

    assert len(FakeSMTP.instances) == 1

    smtp = FakeSMTP.instances[0]

    assert smtp.message is None
    assert smtp.mail_from == "rechnung@example.test"
    assert smtp.rcpt_tos == [
        "recipient@example.test"
    ]
    assert smtp.raw_message == signed_bytes


def test_uses_uploaded_smime_material_for_invoice(
    database_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invoice = create_finalized_invoice(
        database_session
    )
    archive_invoice(
        database_session,
        invoice,
        tmp_path,
    )
    database_session.add(
        GlobalSettings(
            id=1,
            mail_smime_enabled=True,
            mail_smime_pkcs12_data=(
                b"uploaded-pkcs12-data"
            ),
            mail_smime_pkcs12_filename=(
                "uploaded.p12"
            ),
            mail_smime_pkcs12_password_encrypted=(
                encrypt_smime_password(
                    "uploaded-password"
                )
            ),
        )
    )
    database_session.commit()

    sign_calls: list[tuple[bytes, bytes]] = []

    def fake_sign_message(
        *,
        message: EmailMessage,
        sender_email: str,
        pkcs12_data: bytes,
        password: bytes,
    ) -> bytes:
        del message, sender_email
        sign_calls.append(
            (pkcs12_data, password)
        )
        return b"signed-uploaded-message"

    monkeypatch.setattr(
        "app.services.mail_smime.sign_message_from_data",
        fake_sign_message,
    )
    monkeypatch.setattr(
        "app.services.invoice_email.smtplib.SMTP",
        FakeSMTP,
    )

    send_invoice_email(
        database_session,
        invoice_id=invoice.id,
    )

    assert sign_calls == [
        (
            b"uploaded-pkcs12-data",
            b"uploaded-password",
        )
    ]
    assert FakeSMTP.instances[0].raw_message == (
        b"signed-uploaded-message"
    )


@pytest.mark.parametrize(
    (
        "pkcs12_path",
        "password_file",
        "expected_message",
    ),
    [
        (
            None,
            Path("/tmp/password"),
            "PKCS#12",
        ),
        (
            Path("/tmp/signing.p12"),
            None,
            "password file",
        ),
    ],
)
def test_rejects_incomplete_smime_configuration(
    database_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    pkcs12_path: Path | None,
    password_file: Path | None,
    expected_message: str,
) -> None:
    invoice = create_finalized_invoice(
        database_session
    )
    archive_invoice(
        database_session,
        invoice,
        tmp_path,
    )

    monkeypatch.setattr(
        settings,
        "mail_smime_enabled",
        True,
    )
    monkeypatch.setattr(
        settings,
        "mail_smime_pkcs12_path",
        pkcs12_path,
    )
    monkeypatch.setattr(
        settings,
        "mail_smime_pkcs12_password_file",
        password_file,
    )
    monkeypatch.setattr(
        "app.services.invoice_email.smtplib.SMTP",
        FakeSMTP,
    )

    with pytest.raises(
        InvoiceEmailConfigurationError,
        match=expected_message,
    ):
        send_invoice_email(
            database_session,
            invoice_id=invoice.id,
        )

    assert FakeSMTP.instances == []


def test_does_not_send_unsigned_mail_on_smime_error(
    database_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invoice = create_finalized_invoice(
        database_session
    )
    archive_invoice(
        database_session,
        invoice,
        tmp_path,
    )

    monkeypatch.setattr(
        settings,
        "mail_smime_enabled",
        True,
    )
    monkeypatch.setattr(
        settings,
        "mail_smime_pkcs12_path",
        tmp_path / "signing.p12",
    )
    monkeypatch.setattr(
        settings,
        "mail_smime_pkcs12_password_file",
        tmp_path / "password",
    )
    (tmp_path / "signing.p12").write_bytes(
        b"invalid-test-data"
    )
    (tmp_path / "password").write_text(
        "test-password",
        encoding="utf-8",
    )

    def fail_signing(
        **kwargs: object,
    ) -> bytes:
        raise SmimeSigningError(
            "Testsignatur fehlgeschlagen."
        )

    monkeypatch.setattr(
        "app.services.mail_smime.sign_message_from_data",
        fail_signing,
    )
    monkeypatch.setattr(
        "app.services.invoice_email.smtplib.SMTP",
        FakeSMTP,
    )

    with pytest.raises(
        InvoiceEmailConfigurationError,
        match="S/MIME",
    ):
        send_invoice_email(
            database_session,
            invoice_id=invoice.id,
        )

    assert FakeSMTP.instances == []


def test_wraps_signed_smtp_delivery_error(
    database_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invoice = create_finalized_invoice(
        database_session
    )
    archive_invoice(
        database_session,
        invoice,
        tmp_path,
    )

    monkeypatch.setattr(
        settings,
        "mail_smime_enabled",
        True,
    )
    monkeypatch.setattr(
        settings,
        "mail_smime_pkcs12_path",
        tmp_path / "signing.p12",
    )
    monkeypatch.setattr(
        settings,
        "mail_smime_pkcs12_password_file",
        tmp_path / "password",
    )
    (tmp_path / "signing.p12").write_bytes(
        b"invalid-test-data"
    )
    (tmp_path / "password").write_text(
        "test-password",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "app.services.mail_smime.sign_message_from_data",
        lambda **kwargs: b"Signed message",
    )
    monkeypatch.setattr(
        "app.services.invoice_email.smtplib.SMTP",
        FailingSMTP,
    )

    with pytest.raises(
        InvoiceEmailDeliveryError,
        match="not be sent by email",
    ):
        send_invoice_email(
            database_session,
            invoice_id=invoice.id,
        )


def test_sends_smtp_test_email(
    database_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.services.invoice_email.smtplib.SMTP",
        FakeSMTP,
    )

    result = send_smtp_test_email(
        database_session,
        recipient_email=(
            "  admin@example.test  "
        ),
    )

    assert result.recipient_email == (
        "admin@example.test"
    )
    assert result.subject == (
        "Witty-Accounting Mailserver-Test / mail server test"
    )

    assert len(FakeSMTP.instances) == 1

    smtp = FakeSMTP.instances[0]

    assert smtp.host == "smtp.example.test"
    assert smtp.port == 2525
    assert smtp.timeout == 7.5

    message = smtp.message

    assert message is not None
    assert message["To"] == "admin@example.test"
    assert message["From"] == (
        "Erika Mustermann "
        "<rechnung@example.test>"
    )
    assert message["Subject"] == (
        "Witty-Accounting Mailserver-Test / mail server test"
    )

    plain_body = message.get_body(
        preferencelist=("plain",)
    )

    assert plain_body is not None
    assert (
        "Mailserver-Einstellungen funktionieren"
        in plain_body.get_content()
    )
    # zweisprachig: Deutsch oben, Englisch darunter
    content = plain_body.get_content()
    assert content.index("Guten Tag,") < content.index("Hello,")
    assert "mail server settings work" in content


def test_sends_signed_smime_test_even_when_disabled(
    database_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    pkcs12_path = tmp_path / "signing.p12"
    password_path = tmp_path / "password"
    pkcs12_path.write_bytes(b"test-pkcs12-data")
    password_path.write_text(
        "certificate-password",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        settings,
        "mail_smime_enabled",
        False,
    )
    monkeypatch.setattr(
        settings,
        "mail_smime_pkcs12_path",
        pkcs12_path,
    )
    monkeypatch.setattr(
        settings,
        "mail_smime_pkcs12_password_file",
        password_path,
    )

    signed_bytes = b"signed-smime-test"
    sign_calls: list[tuple[str, bytes, bytes]] = []

    def fake_sign_message(
        *,
        message: EmailMessage,
        sender_email: str,
        pkcs12_data: bytes,
        password: bytes,
    ) -> bytes:
        assert message["Subject"] == (
            "Witty-Accounting S/MIME-Test / S/MIME test"
        )
        sign_calls.append(
            (
                sender_email,
                pkcs12_data,
                password,
            )
        )
        return signed_bytes

    monkeypatch.setattr(
        "app.services.mail_smime.sign_message_from_data",
        fake_sign_message,
    )
    monkeypatch.setattr(
        "app.services.invoice_email.smtplib.SMTP",
        FakeSMTP,
    )

    result = send_smime_test_email(
        database_session,
        recipient_email="admin@example.test",
    )

    assert result.subject == (
        "Witty-Accounting S/MIME-Test / S/MIME test"
    )
    assert sign_calls == [
        (
            "rechnung@example.test",
            b"test-pkcs12-data",
            b"certificate-password",
        )
    ]

    smtp = FakeSMTP.instances[0]

    assert smtp.message is None
    assert smtp.raw_message == signed_bytes
    assert smtp.rcpt_tos == [
        "admin@example.test"
    ]


def test_records_email_sent_at(
    database_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invoice = create_finalized_invoice(database_session)
    archive_invoice(database_session, invoice, tmp_path)
    monkeypatch.setattr(
        "app.services.invoice_email.smtplib.SMTP",
        FakeSMTP,
    )
    assert invoice.email_sent_at is None

    result = send_invoice_email(database_session, invoice_id=invoice.id)

    database_session.refresh(invoice)
    assert result.sent_at is not None
    assert invoice.email_sent_at == result.sent_at


def test_failed_email_does_not_record_sent_at(
    database_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invoice = create_finalized_invoice(database_session)
    archive_invoice(database_session, invoice, tmp_path)
    monkeypatch.setattr(
        "app.services.invoice_email.smtplib.SMTP",
        FailingSMTP,
    )

    with pytest.raises(InvoiceEmailDeliveryError):
        send_invoice_email(database_session, invoice_id=invoice.id)

    database_session.refresh(invoice)
    assert invoice.email_sent_at is None
