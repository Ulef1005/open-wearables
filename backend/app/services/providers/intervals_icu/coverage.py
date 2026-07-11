"""Coverage declaration for the intervals.icu provider (single source of truth)."""

from app.schemas.enums import SeriesType
from app.schemas.enums.health_score_category import HealthScoreCategory

# Direct intervals.icu wellness field -> SeriesType (handler reads this table).
DIRECT_WELLNESS: dict[str, SeriesType] = {
    "ctl": SeriesType.training_load_ctl,
    "atl": SeriesType.training_load_atl,
    "restingHR": SeriesType.resting_heart_rate,
    "hrv": SeriesType.heart_rate_variability_rmssd,      # intervals.icu hrv = rMSSD
    "hrvSDNN": SeriesType.heart_rate_variability_sdnn,
    "weight": SeriesType.weight,
    "steps": SeriesType.steps,
    "spO2": SeriesType.oxygen_saturation,
    "respiration": SeriesType.respiratory_rate,
}

# training_load_form is derived (ctl - atl), emitted in the handler.
TIMESERIES: frozenset[SeriesType] = frozenset({*DIRECT_WELLNESS.values(), SeriesType.training_load_form})

# EventRecordDetail fields the activities -> workouts handler populates (numeric core).
WORKOUT_FIELDS: frozenset[str] = frozenset({
    "heart_rate_avg",
    "heart_rate_max",
    "distance",
    "average_speed",
    "max_speed",
    "average_watts",
    "max_watts",
    "total_elevation_gain",
    "energy_burned",
    "average_cadence",
    "moving_time_seconds",
    # enrichment
    "name",
    "description",
    "perceived_exertion",
    "feel",
    "average_weather_temp",
    "icu_training_load",
})
SLEEP_FIELDS: frozenset[str] = frozenset({
    "sleep_total_duration_minutes",
    "sleep_time_in_bed_minutes",
})  # wellness sleepSecs only; no stages/efficiency/bed-wake times from intervals.icu
HEALTH_SCORES: frozenset[HealthScoreCategory] = frozenset()
