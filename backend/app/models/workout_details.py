from sqlalchemy import Index, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.mappings import FKEventRecordDetail, json_binary, numeric_5_2, numeric_10_3, str_32, str_64, str_255

from .event_record_detail import EventRecordDetail


class WorkoutDetails(EventRecordDetail):
    """Per-workout aggregates and metrics."""

    __tablename__ = "workout_details"
    __mapper_args__ = {"polymorphic_identity": "workout"}
    __table_args__ = (
        Index(
            "ix_workout_details_segments_gin",
            "segments",
            postgresql_using="gin",
            postgresql_ops={"segments": "jsonb_path_ops"},
        ),
        Index(
            "ix_workout_details_hr_zones_gin",
            "hr_zones",
            postgresql_using="gin",
            postgresql_ops={"hr_zones": "jsonb_path_ops"},
        ),
        Index(
            "ix_workout_details_power_zones_gin",
            "power_zones",
            postgresql_using="gin",
            postgresql_ops={"power_zones": "jsonb_path_ops"},
        ),
    )

    record_id: Mapped[FKEventRecordDetail]

    heart_rate_min: Mapped[int | None]
    heart_rate_max: Mapped[int | None]
    heart_rate_avg: Mapped[numeric_5_2 | None]
    energy_burned: Mapped[numeric_10_3 | None]
    distance: Mapped[numeric_10_3 | None]
    steps_count: Mapped[int | None]

    max_speed: Mapped[numeric_5_2 | None]
    max_watts: Mapped[numeric_10_3 | None]
    moving_time_seconds: Mapped[int | None]
    total_elevation_gain: Mapped[numeric_10_3 | None]
    average_speed: Mapped[numeric_5_2 | None]
    average_cadence: Mapped[numeric_5_2 | None]
    average_watts: Mapped[numeric_10_3 | None]
    elev_high: Mapped[numeric_10_3 | None]
    elev_low: Mapped[numeric_10_3 | None]

    # Enrichment (intervals.icu): activity title/notes + subjective + context.
    name: Mapped[str_255 | None]
    description: Mapped[str | None] = mapped_column(Text)
    perceived_exertion: Mapped[numeric_5_2 | None]  # RPE ~1-10 (intervals.icu icu_rpe)
    feel: Mapped[int | None]  # Garmin post-activity rating 1-5
    average_weather_temp: Mapped[numeric_5_2 | None]  # deg C
    icu_training_load: Mapped[int | None]  # per-activity TSS

    # Race + load-metric enrichment (intervals.icu) -- training-effectiveness-predictor
    # Phase 1 step 0 (2026-07-21): race ground truth + the per-activity load cross-check.
    is_race: Mapped[bool | None]  # intervals.icu's own `race` flag
    sub_type: Mapped[str_32 | None]  # e.g. "RACE"
    pace: Mapped[numeric_5_2 | None]
    gap: Mapped[numeric_5_2 | None]  # grade-adjusted pace
    trimp: Mapped[numeric_10_3 | None]
    hr_load: Mapped[int | None]
    power_load: Mapped[int | None]
    pace_load: Mapped[int | None]
    hr_load_type: Mapped[str_32 | None]  # e.g. "HRSS" -- which method computed hr_load
    strava_id: Mapped[str_64 | None]  # provenance: traces back to Strava

    # Per-activity load (garminconnect) -- an independent (EPOC-based) cross-check against
    # hr_load/power_load/pace_load above. Added 2026-07-21, same project.
    garmin_training_load: Mapped[numeric_10_3 | None]  # activityTrainingLoad (EPOC/Firstbeat)
    aerobic_training_effect: Mapped[numeric_5_2 | None]
    anaerobic_training_effect: Mapped[numeric_5_2 | None]

    segments: Mapped[json_binary | None]
    hr_zones: Mapped[json_binary | None]
    power_zones: Mapped[json_binary | None]
