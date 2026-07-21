"""garminconnect provider strategy. Token-store auth (no OAuth), REST pull only."""

from app.services.providers.base_strategy import (
    BaseProviderStrategy,
    ProviderCapabilities,
    ProviderCoverage,
)
from app.services.providers.garminconnect import coverage
from app.services.providers.garminconnect.data_247 import GarminconnectData247
from app.services.providers.garminconnect.workouts import GarminconnectWorkouts


class GarminconnectStrategy(BaseProviderStrategy):
    """python-garminconnect: on-disk-token auth, REST pull. Distinct from native ``garmin``."""

    def __init__(self) -> None:
        super().__init__()
        self.oauth = None  # token-store auth; the client handles it (no OAuth flow)
        self.data_247 = GarminconnectData247(
            provider_name=self.name, api_base_url=self.api_base_url, oauth=None,
        )
        # Workouts (2026-07-21): activities, incl. Garmin's own EPOC-based per-activity
        # load (activityTrainingLoad) -- an independent cross-check against intervals.icu's
        # hr_load/power_load/pace_load. Stored as its own row, never merged with the
        # intervals.icu row for the same session (same coexist pattern as sleep).
        self.workouts = GarminconnectWorkouts(
            workout_repo=self.workout_repo,
            connection_repo=self.connection_repo,
            provider_name=self.name,
            api_base_url=self.api_base_url,
            oauth=None,
        )

    @property
    def name(self) -> str:
        return "garminconnect"

    @property
    def api_base_url(self) -> str:
        return ""  # the garminconnect library owns its own base URLs

    @property
    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(rest_pull=True)

    @property
    def coverage(self) -> ProviderCoverage:
        return ProviderCoverage(
            timeseries=coverage.TIMESERIES,
            workout_fields=coverage.WORKOUT_FIELDS,
            sleep_fields=frozenset(),
            health_scores=frozenset(),
        )
