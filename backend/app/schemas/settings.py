import re
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


AppName = Annotated[
    str,
    Field(
        min_length=1,
        max_length=255,
    ),
]

BaseFeeDecimal = Annotated[
    Decimal,
    Field(
        ge=Decimal("0"),
        max_digits=12,
        decimal_places=4,
    ),
]

VatDecimal = Annotated[
    Decimal,
    Field(
        ge=Decimal("0"),
        le=Decimal("100"),
        max_digits=5,
        decimal_places=2,
    ),
]

PaymentTermDays = Annotated[
    int,
    Field(
        ge=0,
        le=3650,
    ),
]

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

OptionalEmail = Annotated[
    str,
    Field(max_length=320),
]

OptionalShortText = Annotated[
    str,
    Field(
        min_length=1,
        max_length=255,
    ),
]

OptionalAddress = Annotated[
    str,
    Field(
        min_length=1,
        max_length=500,
    ),
]

OptionalIdentifier = Annotated[
    str,
    Field(
        min_length=1,
        max_length=50,
    ),
]

InvoiceIban = Annotated[
    str,
    Field(
        min_length=15,
        max_length=34,
        pattern=r"^[A-Z0-9]+$",
    ),
]

InvoiceBic = Annotated[
    str,
    Field(
        pattern=r"^[A-Z0-9]{8}([A-Z0-9]{3})?$",
    ),
]

InvoiceNumberPrefix = Annotated[
    str,
    Field(
        min_length=1,
        max_length=20,
        pattern=r"^[A-Z0-9]+$",
    ),
]

PasswordMinLength = Annotated[
    int,
    Field(
        ge=8,
        le=128,
    ),
]

FrontendBaseUrl = Annotated[
    str,
    Field(
        min_length=1,
        max_length=2048,
    ),
]

PasswordResetTokenExpireMinutes = Annotated[
    int,
    Field(
        ge=1,
        le=10080,
    ),
]

DashboardNote = Annotated[
    str,
    Field(
        max_length=4000,
    ),
]

InvoicePdfFormat = Literal[
    "standard",
    "pdfa-2b",
]


# Unterstützte Gebietsschemata und Währungen (siehe app/utils/locale_format.py)
LocaleCode = Literal["de-DE", "de-AT", "de-CH", "en-GB", "en-US"]
LanguageCode = Literal["de", "en"]
CurrencyCode = Literal["EUR", "CHF", "GBP", "USD"]


class PublicSettingsResponse(BaseModel):
    app_name: str
    tenant_name: str
    # Zeitzone der Installation für die Anzeige im Frontend
    timezone: str
    # Gebietsschema und Währung für Zahlen-, Datums- und Betragsformat
    locale: str = "de-DE"
    currency: str = "EUR"
    # Sprache für Benutzer ohne eigene Wahl und vor der Anmeldung
    default_language: str = "de"
    # Umsatzsteuer ausweisen (aus bei Kleinunternehmern)
    vat_enabled: bool = True


class GlobalSettingsResponse(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
    )

    app_name: str
    maintenance_mode: bool
    dashboard_note: str | None
    monthly_base_fee_net: Decimal
    monthly_base_fee_vat_rate: Decimal
    postal_delivery_fee_net: Decimal
    billing_start_date: date | None
    invoice_payment_term_days: int
    invoice_issuer_name: str | None
    invoice_issuer_address: str | None
    invoice_tax_number: str | None
    invoice_vat_id: str | None
    invoice_bank_name: str | None
    invoice_iban: str | None
    invoice_bic: str | None
    invoice_issuer_phone: str | None
    invoice_issuer_email: str | None = None
    invoice_issuer_email_on_invoice: bool = False
    vat_enabled: bool = True
    vat_exemption_note: str | None = None
    invoice_number_prefix: str
    invoice_pdf_format: InvoicePdfFormat
    invoice_girocode_enabled: bool
    password_min_length: int
    password_require_uppercase: bool
    password_require_lowercase: bool
    password_require_digit: bool
    password_require_special: bool
    frontend_base_url: str
    password_reset_token_expire_minutes: int
    locale: str
    currency: str
    default_language: str
    # Mahnungstext je Sprache; ohne eigenen Text der Standardtext
    reminder_subject_de: str | None = None
    reminder_body_de: str | None = None
    reminder_subject_en: str | None = None
    reminder_body_en: str | None = None

    @model_validator(mode="after")
    def fill_reminder_defaults(self) -> "GlobalSettingsResponse":
        # Ohne eigenen Text zeigt die Oberfläche den Standardtext, damit der
        # Administrator ihn als Vorlage anpassen kann
        from app.services.invoice_reminder import DEFAULT_REMINDER_TEXTS

        for language, (subject, body) in DEFAULT_REMINDER_TEXTS.items():
            if not (getattr(self, f"reminder_subject_{language}") or "").strip():
                setattr(self, f"reminder_subject_{language}", subject)

            if not (getattr(self, f"reminder_body_{language}") or "").strip():
                setattr(self, f"reminder_body_{language}", body)

        return self


ReminderSubject = Annotated[
    str,
    Field(max_length=255),
]

ReminderBody = Annotated[
    str,
    Field(max_length=10000),
]


class GlobalSettingsUpdate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )

    app_name: AppName | None = None
    maintenance_mode: bool | None = None
    locale: LocaleCode | None = None
    currency: CurrencyCode | None = None
    default_language: LanguageCode | None = None
    dashboard_note: DashboardNote | None = None
    monthly_base_fee_net: BaseFeeDecimal | None = None
    monthly_base_fee_vat_rate: VatDecimal | None = None
    postal_delivery_fee_net: BaseFeeDecimal | None = None
    billing_start_date: date | None = None
    invoice_payment_term_days: (
        PaymentTermDays | None
    ) = None
    invoice_issuer_name: OptionalShortText | None = None
    invoice_issuer_address: OptionalAddress | None = None
    invoice_tax_number: OptionalIdentifier | None = None
    invoice_vat_id: OptionalIdentifier | None = None
    invoice_bank_name: OptionalShortText | None = None
    invoice_iban: InvoiceIban | None = None
    invoice_bic: InvoiceBic | None = None
    invoice_issuer_phone: (
        OptionalShortText | None
    ) = None
    invoice_issuer_email: OptionalEmail | None = None
    invoice_issuer_email_on_invoice: bool | None = None
    vat_enabled: bool | None = None
    # leer erlaubt (Hinweis bewusst entfernt)
    vat_exemption_note: Annotated[
        str,
        Field(max_length=500),
    ] | None = None
    invoice_number_prefix: (
        InvoiceNumberPrefix | None
    ) = None
    invoice_pdf_format: InvoicePdfFormat | None = None
    invoice_girocode_enabled: bool | None = None
    password_min_length: (
        PasswordMinLength | None
    ) = None
    password_require_uppercase: bool | None = None
    password_require_lowercase: bool | None = None
    password_require_digit: bool | None = None
    password_require_special: bool | None = None
    frontend_base_url: FrontendBaseUrl | None = None
    password_reset_token_expire_minutes: (
        PasswordResetTokenExpireMinutes | None
    ) = None
    # leer oder null: Standardtext
    reminder_subject_de: ReminderSubject | None = None
    reminder_body_de: ReminderBody | None = None
    reminder_subject_en: ReminderSubject | None = None
    reminder_body_en: ReminderBody | None = None

    @field_validator(
        "reminder_subject_de",
        "reminder_body_de",
        "reminder_subject_en",
        "reminder_body_en",
    )
    @classmethod
    def validate_reminder_text(
        cls,
        value: str | None,
    ) -> str | None:
        from app.services.invoice_reminder import validate_template

        if value is None or not value.strip():
            return None

        validate_template(value)

        return value.strip()

    @field_validator(
        "app_name",
        "monthly_base_fee_net",
        "monthly_base_fee_vat_rate",
        "postal_delivery_fee_net",
        "invoice_payment_term_days",
        "invoice_number_prefix",
        "invoice_pdf_format",
        "invoice_girocode_enabled",
        "invoice_issuer_email_on_invoice",
        "vat_enabled",
        "password_min_length",
        "password_require_uppercase",
        "password_require_lowercase",
        "password_require_digit",
        "password_require_special",
        "frontend_base_url",
        "password_reset_token_expire_minutes",
        mode="before",
    )
    @classmethod
    def reject_explicit_null(
        cls,
        value: object,
    ) -> object:
        if value is None:
            raise ValueError(
                "The setting value must not be null."
            )

        return value

    @field_validator("app_name")
    @classmethod
    def normalize_app_name(
        cls,
        value: str,
    ) -> str:
        normalized = value.strip()

        if not normalized:
            raise ValueError(
                "The application name must not be empty."
            )

        return normalized

    @field_validator("frontend_base_url")
    @classmethod
    def normalize_frontend_base_url(
        cls,
        value: str,
    ) -> str:
        normalized = value.strip().rstrip("/")
        parsed = urlsplit(normalized)

        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError(
                "The public frontend address must be a complete HTTP or "
                "HTTPS URL without credentials, parameters or fragment."
            )

        return normalized

    @field_validator(
        "maintenance_mode",
        "dashboard_note",
        "invoice_issuer_name",
        "invoice_issuer_address",
        "invoice_tax_number",
        "invoice_vat_id",
        "invoice_bank_name",
        "invoice_issuer_phone",
        "invoice_issuer_email",
        mode="before",
    )
    @classmethod
    def normalize_optional_text(
        cls,
        value: object,
    ) -> object:
        if value is None:
            return None

        if not isinstance(value, str):
            return value

        normalized = value.strip()

        return normalized or None

    @field_validator("vat_exemption_note", mode="before")
    @classmethod
    def normalize_vat_exemption_note(
        cls,
        value: object,
    ) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("invoice_issuer_email")
    @classmethod
    def validate_issuer_email(
        cls,
        value: str | None,
    ) -> str | None:
        if value is not None and not _EMAIL_PATTERN.match(value):
            raise ValueError(
                "The email address of the invoice issuer is not valid."
            )

        return value

    @field_validator(
        "invoice_iban",
        mode="before",
    )
    @classmethod
    def normalize_iban(
        cls,
        value: object,
    ) -> object:
        if value is None:
            return None

        if not isinstance(value, str):
            return value

        normalized = "".join(
            value.split()
        ).upper()

        return normalized or None

    @field_validator(
        "invoice_bic",
        "invoice_number_prefix",
        mode="before",
    )
    @classmethod
    def normalize_uppercase_identifier(
        cls,
        value: object,
    ) -> object:
        if value is None:
            return None

        if not isinstance(value, str):
            return value

        normalized = value.strip().upper()

        return normalized or None
