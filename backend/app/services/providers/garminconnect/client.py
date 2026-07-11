"""garminconnect auth wrapper — token-first resume, password fallback, display_name patch, 429 backoff.

python-garminconnect (0.3.6) carries an on-disk token cache (the ``GARMINTOKENS`` dir) and a
429-prone mobile login. We resume from a pre-seeded token store — that path never hits the
login endpoint, so it never rate-limits. Email/password (``GARMINCONNECT_EMAIL`` /
``GARMINCONNECT_PASSWORD``) are only a refresh fallback for when the token eventually expires;
that path re-dumps a fresh token into the store. Token-only resume also leaves ``display_name``
unset, which makes the daily-summary endpoints (get_stats / get_user_summary / ...) fail with
"Display name is not set" — so we patch it from user settings after every auth.
"""

import logging
import os
import time
from typing import Any

from garminconnect import Garmin

try:  # 0.3.x keeps these under garminconnect.exceptions; guard defensively
    from garminconnect.exceptions import GarminConnectTooManyRequestsError
except Exception:  # pragma: no cover
    try:
        from garminconnect import GarminConnectTooManyRequestsError
    except Exception:
        class GarminConnectTooManyRequestsError(Exception):
            ...

logger = logging.getLogger(__name__)

_TOKENSTORE = os.getenv("GARMINTOKENS", "/garmin-token")
_MAX_LOGIN_RETRIES = 4


def _backoff_seconds(attempt: int) -> float:
    """Exponential backoff, capped — for the 429-prone password-login fallback."""
    return min(60.0, 5.0 * (2 ** attempt))


class GarminClient:
    """One authenticated Garmin session, lazily created and reused across calls."""

    def __init__(self) -> None:
        self._session: Garmin | None = None

    def session(self) -> Garmin:
        if self._session is None:
            self._session = self._authenticate()
        return self._session

    def _authenticate(self) -> Garmin:
        # 1) Preferred: token-only resume (no login endpoint => no 429).
        try:
            g = Garmin()
            g.login(_TOKENSTORE)
            self._patch_display_name(g)
            logger.info("garminconnect: resumed from token store %s", _TOKENSTORE)
            return g
        except Exception as exc:  # noqa: BLE001 - fall through to password login
            logger.warning("garminconnect: token resume failed (%s); trying password login", exc)

        # 2) Fallback: password login (re-dumps a fresh token), with 429 backoff.
        email = os.getenv("GARMINCONNECT_EMAIL")
        password = os.getenv("GARMINCONNECT_PASSWORD")
        if not email or not password:
            raise RuntimeError(
                "garminconnect: token resume failed and no GARMINCONNECT_EMAIL/PASSWORD set"
            )
        last_exc: Exception | None = None
        for attempt in range(_MAX_LOGIN_RETRIES):
            try:
                g = Garmin(email=email, password=password)
                g.login(_TOKENSTORE)  # re-dumps a fresh token into the store
                self._patch_display_name(g)
                logger.info("garminconnect: password login OK; token re-dumped to %s", _TOKENSTORE)
                return g
            except GarminConnectTooManyRequestsError as exc:
                last_exc = exc
                wait = _backoff_seconds(attempt)
                logger.warning(
                    "garminconnect: 429 on login; backoff %.0fs (attempt %d/%d)",
                    wait, attempt + 1, _MAX_LOGIN_RETRIES,
                )
                time.sleep(wait)
        raise RuntimeError(
            f"garminconnect: login failed after {_MAX_LOGIN_RETRIES} attempts: {last_exc}"
        )

    @staticmethod
    def _patch_display_name(g: Garmin) -> None:
        """Token-only resume leaves display_name unset -> daily-summary endpoints 500."""
        if getattr(g, "display_name", None):
            return
        try:
            settings: dict[str, Any] = g.get_userprofile_settings()
            g.display_name = settings.get("displayName")
        except Exception:  # noqa: BLE001
            logger.exception("garminconnect: could not patch display_name")
