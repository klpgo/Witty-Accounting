from datetime import datetime
from typing import Annotated

from pydantic import (
    BaseModel,
    Field,
    field_validator,
)


SftpHost = Annotated[
    str,
    Field(min_length=1, max_length=255),
]
SftpPort = Annotated[
    int,
    Field(ge=1, le=65535),
]
SftpUsername = Annotated[
    str,
    Field(min_length=1, max_length=255),
]
SftpDirectory = Annotated[
    str,
    Field(min_length=1, max_length=1024),
]
SftpFilename = Annotated[
    str,
    Field(max_length=200),
]


class InvoiceExportSettingsResponse(BaseModel):
    enabled: bool
    host: str | None
    port: int
    username: str | None
    directory: str | None
    # Dateiname ohne .pdf, mit Platzhaltern
    filename_template: str
    private_key_configured: bool
    known_hosts_configured: bool


class InvoiceExportSettingsUpdate(BaseModel):
    enabled: bool | None = None
    host: SftpHost | None = None
    port: SftpPort | None = None
    username: SftpUsername | None = None
    directory: SftpDirectory | None = None
    # leer oder null: nur die Rechnungsnummer
    filename_template: SftpFilename | None = None

    @field_validator("filename_template")
    @classmethod
    def validate_filename_template(
        cls,
        value: str | None,
    ) -> str | None:
        from app.services.invoice_export import (
            DEFAULT_EXPORT_FILENAME,
            validate_export_filename_template,
        )

        if value is None:
            return None

        value = value.strip()

        if value.lower().endswith(".pdf"):
            value = value[:-4].rstrip()

        if not value or value == DEFAULT_EXPORT_FILENAME:
            return None

        validate_export_filename_template(value)

        return value

    @field_validator(
        "enabled",
        "host",
        "port",
        "username",
        "directory",
        mode="before",
    )
    @classmethod
    def reject_explicit_null(
        cls,
        value: object,
    ) -> object:
        if value is None:
            raise ValueError(
                "The SFTP setting value must not be null."
            )

        return value

    @field_validator(
        "host",
        "username",
        mode="before",
    )
    @classmethod
    def normalize_required_text(
        cls,
        value: object,
    ) -> object:
        if not isinstance(value, str):
            return value

        return value.strip()

    @field_validator("host")
    @classmethod
    def validate_host(cls, value: str) -> str:
        if any(
            character.isspace()
            for character in value
        ) or any(
            character in value
            for character in "/@"
        ):
            raise ValueError(
                "The SFTP host must be a host name or an IP address without "
                "a scheme."
            )

        return value

    @field_validator(
        "directory",
        mode="before",
    )
    @classmethod
    def normalize_directory(
        cls,
        value: object,
    ) -> object:
        if not isinstance(value, str):
            return value

        normalized = value.strip()

        if normalized != "/":
            normalized = normalized.rstrip("/")

        return normalized

    @field_validator("directory")
    @classmethod
    def validate_directory(
        cls,
        value: str,
    ) -> str:
        parts = value.split("/")

        if (
            not value.startswith("/")
            or "\x00" in value
            or ".." in parts
        ):
            raise ValueError(
                "The SFTP target directory must be an absolute path without "
                "'..'."
            )

        return value

class InvoiceExportTestResponse(BaseModel):
    host: str
    directory: str


class InvoiceExportResponse(BaseModel):
    remote_path: str
    exported_at: datetime
