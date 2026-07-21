from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel

from .sleep import SleepStage
from .zones import HRZones, PowerZones


class EventRecordDetailBase(BaseModel):
    """Base schema for event record detail."""

    heart_rate_min: Decimal | int | None = None
    heart_rate_max: Decimal | int | None = None
    heart_rate_avg: Decimal | None = None

    steps_count: int | None = None
    energy_burned: Decimal | None = None
    distance: Decimal | None = None

    max_speed: Decimal | None = None
    max_watts: Decimal | None = None

    average_speed: Decimal | None = None
    average_cadence: Decimal | None = None
    average_watts: Decimal | None = None

    moving_time_seconds: int | None = None
    total_elevation_gain: Decimal | None = None

    elev_high: Decimal | None = None
    elev_low: Decimal | None = None

    # Workout enrichment (intervals.icu)
    name: str | None = None
    description: str | None = None
    perceived_exertion: Decimal | None = None
    feel: int | None = None
    average_weather_temp: Decimal | None = None
    icu_training_load: int | None = None

    # Race + load-metric enrichment (intervals.icu) -- added for the
    # training-effectiveness-predictor project (Phase 1 step 0, 2026-07-21):
    # race ground truth + the per-activity load cross-check (hr/power/pace/trimp).
    is_race: bool | None = None
    sub_type: str | None = None
    pace: Decimal | None = None
    gap: Decimal | None = None  # grade-adjusted pace
    trimp: Decimal | None = None
    hr_load: int | None = None
    power_load: int | None = None
    pace_load: int | None = None
    hr_load_type: str | None = None  # e.g. "HRSS" -- which method computed hr_load
    strava_id: str | None = None  # provenance: traces intervals.icu activities back to Strava

    # Per-activity load (garminconnect) -- an independent (EPOC-based) cross-check against
    # the intervals.icu hr_load/power_load/pace_load above. Added 2026-07-21, same project.
    garmin_training_load: Decimal | None = None  # activityTrainingLoad (EPOC/Firstbeat)
    aerobic_training_effect: Decimal | None = None
    anaerobic_training_effect: Decimal | None = None

    # Sleep-specific fields
    sleep_total_duration_minutes: int | None = None
    sleep_time_in_bed_minutes: int | None = None
    sleep_efficiency_score: Decimal | None = None
    sleep_deep_minutes: int | None = None
    sleep_rem_minutes: int | None = None
    sleep_light_minutes: int | None = None
    sleep_awake_minutes: int | None = None
    is_nap: bool | None = None

    sleep_stages: list[SleepStage] | None = None

    segments: list[dict] | None = None
    hr_zones: HRZones | None = None
    power_zones: PowerZones | None = None


class EventRecordDetailCreate(EventRecordDetailBase):
    """Schema for creating an event record detail entry."""

    record_id: UUID


class EventRecordDetailUpdate(EventRecordDetailBase):
    """Schema for updating an event record detail entry."""


class EventRecordDetailResponse(EventRecordDetailBase):
    """Schema returned to API consumers."""

    record_id: UUID
