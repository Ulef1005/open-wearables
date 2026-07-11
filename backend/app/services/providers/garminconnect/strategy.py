"""garminconnect provider strategy. Token-store auth (no OAuth), REST pull only."""

from app.services.providers.base_strategy import (
    BaseProviderStrategy,
    ProviderCapabilities,
    ProviderCoverage,
)
from app.services.providers.garminconnect import coverage
from app.services.providers.garminconnect.data_247 import GarminconnectData247


class GarminconnectStrategy(BaseProviderStrategy):
    """python-garminconnect: on-disk-token auth, REST pull. Distinct from native ``garmin``."""

    def __init__(self) -> None:
        super().__init__()
        self.oauth = None  # token-store auth; the client handles it (no OAuth flow)
        self.data_247 = GarminconnectData247(
            provider_name=self.name, api_base_url=self.api_base_url, oauth=None,
        )
        # slice 1: no workouts handler (activities are fed via the intervals.icu provider)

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
            workout_fields=frozenset(),
            sleep_fields=frozenset(),
            health_scores=frozenset(),
        )
