"""intervals.icu provider strategy. API-key (HTTP Basic) auth, REST pull only."""

from app.services.providers.base_strategy import (
    BaseProviderStrategy,
    ProviderCapabilities,
    ProviderCoverage,
)
from app.services.providers.intervals_icu import client, coverage
from app.services.providers.intervals_icu.data_247 import IntervalsIcuData247
from app.services.providers.intervals_icu.workouts import IntervalsIcuWorkouts


class IntervalsIcuStrategy(BaseProviderStrategy):
    """intervals.icu: personal-API-key REST pull (activities + wellness). No OAuth."""

    def __init__(self) -> None:
        super().__init__()
        self.oauth = None  # API-key auth; handlers use HTTP Basic via client.py
        self.data_247 = IntervalsIcuData247(
            provider_name=self.name, api_base_url=self.api_base_url, oauth=None,
        )
        self.workouts = IntervalsIcuWorkouts(
            workout_repo=self.workout_repo,
            connection_repo=self.connection_repo,
            provider_name=self.name,
            api_base_url=self.api_base_url,
            oauth=None,
        )

    @property
    def name(self) -> str:
        return "intervals_icu"

    @property
    def api_base_url(self) -> str:
        return client.API_BASE_URL

    @property
    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(rest_pull=True)

    @property
    def coverage(self) -> ProviderCoverage:
        return ProviderCoverage(
            timeseries=coverage.TIMESERIES,
            workout_fields=coverage.WORKOUT_FIELDS,
            sleep_fields=coverage.SLEEP_FIELDS,
            health_scores=coverage.HEALTH_SCORES,
        )
