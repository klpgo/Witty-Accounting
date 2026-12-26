"""
Angaben für /health über die Datenbank hinaus.

Alter des letzten erfolgreichen Hager-Abrufs, nur wenn der automatische
Abruf eingeschaltet ist: damit kann ein Monitoring (z. B. Uptime Kuma)
warnen, wenn der Abruf länger nicht geklappt hat.
"""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models.global_settings import GlobalSettings
from app.utils.utc import utc_now


def hager_fetch_health(
    db: Session,
    now: datetime | None = None,
) -> dict[str, object] | None:
    """
    None, wenn der automatische Abruf ausgeschaltet ist. Sonst Zeitpunkt
    (UTC, ISO 8601) und Alter in Minuten des letzten erfolgreichen Abrufs
    (manuell oder automatisch); beides None, wenn noch keiner gelang.
    """
    global_settings = db.get(GlobalSettings, 1)

    if global_settings is None or not global_settings.hager_auto_import_enabled:
        return None

    last_success = global_settings.hager_last_successful_fetch_at

    if last_success is None:
        return {
            "hager_last_successful_fetch_at": None,
            "hager_fetch_age_minutes": None,
        }

    now = now or utc_now()
    age_minutes = max(0, int((now - last_success).total_seconds() // 60))

    return {
        "hager_last_successful_fetch_at": (
            last_success.replace(tzinfo=UTC).isoformat().replace("+00:00", "Z")
        ),
        "hager_fetch_age_minutes": age_minutes,
    }
