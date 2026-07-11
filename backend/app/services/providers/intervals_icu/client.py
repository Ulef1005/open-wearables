"""intervals.icu REST client — HTTP Basic auth (username 'API_KEY', password = personal key).

This deliberately bypasses app.services.providers.api_client.make_authenticated_request
(which forces an OAuth `Authorization: Bearer` header). intervals.icu uses a static
personal API key over HTTP Basic, so the provider's handlers fetch through here instead.
The key is read from the user's UserConnection.access_token.
"""

from typing import Any

import httpx

API_BASE_URL = "https://intervals.icu/api/v1"
_TIMEOUT = httpx.Timeout(60.0, connect=15.0)


def _auth(api_key: str) -> httpx.BasicAuth:
    return httpx.BasicAuth("API_KEY", api_key)


def _get(api_key: str, path: str, params: dict[str, Any] | None = None) -> Any:
    resp = httpx.get(f"{API_BASE_URL}{path}", params=params, auth=_auth(api_key), timeout=_TIMEOUT)
    resp.raise_for_status()
    return resp.json()


def get_athlete(api_key: str, athlete_id: str = "0") -> dict[str, Any]:
    """Resolve the authenticated athlete ('0' is a self-alias)."""
    return _get(api_key, f"/athlete/{athlete_id}")


def get_activities(api_key: str, oldest: str, newest: str, athlete_id: str = "0") -> list[dict[str, Any]]:
    """List activities in [oldest, newest] (YYYY-MM-DD). Returns summary objects."""
    return _get(api_key, f"/athlete/{athlete_id}/activities", {"oldest": oldest, "newest": newest})


def get_wellness(api_key: str, oldest: str, newest: str, athlete_id: str = "0") -> list[dict[str, Any]]:
    """Daily wellness records in [oldest, newest] (YYYY-MM-DD): ctl/atl, restingHR, hrv, sleep, weight, ..."""
    return _get(api_key, f"/athlete/{athlete_id}/wellness", {"oldest": oldest, "newest": newest})
