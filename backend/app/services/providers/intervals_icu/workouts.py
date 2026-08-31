"""intervals.icu activities -> workouts (EventRecord + EventRecordDetail).

Fetches activity summaries via client.get_activities (HTTP Basic, static API key)
rather than the OAuth-based _make_api_request. Numeric-core mapping plus enrichment
(name, description, weather, training load, RPE) and, since 2026-07-21, race ground
truth (is_race, sub_type) and the per-activity load-metric cross-check (pace, gap,
trimp, hr_load/power_load/pace_load + hr_load_type, strava_id) -- added for the
training-effectiveness-predictor project's Phase 0 audit findings.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from app.constants.workout_types.intervals_icu import get_unified_workout_type
from app.database import DbSession
from app.schemas.enums import ProviderName
from app.schemas.model_crud.activities import (
    EventRecordCreate,
    EventRecordDetailCreate,
    EventRecordMetrics,
)
from app.services.event_record_service import event_record_service
from app.services.providers.intervals_icu import client
from app.services.providers.templates.base_workouts import BaseWorkoutsTemplate
from app.utils.dates import offset_to_iso
from app.utils.structured_logging import log_structured


class IntervalsIcuWorkouts(BaseWorkoutsTemplate):
    """intervals.icu activities handler. REST pull, API-key (HTTP Basic) auth."""

    # Fields intervals.icu can still change after an activity has been imported, and which
    # a re-sync must therefore refresh on the stored row. The numeric core (HR, distance,
    # speed, watts, calories, cadence) comes from the uploaded FIT file and does not change,
    # so it is deliberately absent. Sleep and garminconnect columns share the detail schema
    # but belong to other providers -- never write them from here.
    REFRESHABLE_DETAIL_FIELDS = (
        "name",
        "description",
        "perceived_exertion",
        "feel",
        "average_weather_temp",
        "icu_training_load",
        "is_race",
        "sub_type",
        "pace",
        "gap",
        "trimp",
        "hr_load",
        "power_load",
        "pace_load",
        "hr_load_type",
        "strava_id",
    )

    def _api_key(self, db: DbSession, user_id: UUID) -> str:
        conn = self.connection_repo.get_active_connection(db, user_id, ProviderName.INTERVALS_ICU.value)
        if not conn or not conn.access_token:
            raise ValueError("No active intervals.icu connection / API key for user")
        return conn.access_token

    @staticmethod
    def _d(dt: datetime) -> str:
        return dt.strftime("%Y-%m-%d")

    @staticmethod
    def _dec(v: Any) -> Decimal | None:
        return None if v is None else Decimal(str(v))

    def get_workouts(
        self,
        db: DbSession,
        user_id: UUID,
        start_date: datetime,
        end_date: datetime,
    ) -> list[Any]:
        """List activities in [start_date, end_date] via the intervals.icu REST client."""
        return client.get_activities(self._api_key(db, user_id), self._d(start_date), self._d(end_date))

    def _build_metrics(self, raw: dict[str, Any]) -> EventRecordMetrics:
        metrics: EventRecordMetrics = {}

        if raw.get("average_heartrate") is not None:
            metrics["heart_rate_avg"] = self._dec(raw["average_heartrate"])
        if raw.get("max_heartrate") is not None:
            metrics["heart_rate_max"] = int(raw["max_heartrate"])

        if raw.get("distance") is not None:
            metrics["distance"] = self._dec(raw["distance"])

        if raw.get("average_speed") is not None:
            metrics["average_speed"] = self._dec(raw["average_speed"])
        if raw.get("max_speed") is not None:
            metrics["max_speed"] = self._dec(raw["max_speed"])

        # Power: intervals.icu-computed value preferred, fall back to raw average_watts.
        avg_watts = raw.get("icu_average_watts")
        if avg_watts is None:
            avg_watts = raw.get("average_watts")
        if avg_watts is not None:
            metrics["average_watts"] = self._dec(avg_watts)
        if raw.get("max_watts") is not None:
            metrics["max_watts"] = self._dec(raw["max_watts"])

        if raw.get("total_elevation_gain") is not None:
            metrics["total_elevation_gain"] = self._dec(raw["total_elevation_gain"])

        if raw.get("calories") is not None:
            metrics["energy_burned"] = self._dec(raw["calories"])

        if raw.get("average_cadence") is not None:
            metrics["average_cadence"] = self._dec(raw["average_cadence"])

        if raw.get("moving_time") is not None:
            metrics["moving_time_seconds"] = int(raw["moving_time"])

        return metrics

    def _normalize_workout(
        self,
        raw_workout: dict[str, Any],
        user_id: UUID,
    ) -> tuple[EventRecordCreate, EventRecordDetailCreate]:
        """Normalize an intervals.icu activity dict to EventRecord + EventRecordDetail."""
        workout_id = uuid4()

        workout_type = get_unified_workout_type(raw_workout.get("type"))

        start_iso = raw_workout["start_date"]  # presence guaranteed by caller
        start_dt = datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
        if start_dt.tzinfo is None:
            start_dt = start_dt.replace(tzinfo=timezone.utc)

        duration_seconds = raw_workout.get("elapsed_time") or raw_workout.get("moving_time") or 0
        end_dt = start_dt + timedelta(seconds=duration_seconds)

        # zone_offset = local wall-clock minus UTC instant.
        zone_offset = None
        local_iso = raw_workout.get("start_date_local")
        if local_iso:
            local_naive = datetime.fromisoformat(local_iso)
            offset_seconds = int((local_naive - start_dt.replace(tzinfo=None)).total_seconds())
            zone_offset = offset_to_iso(offset_seconds)

        metrics = self._build_metrics(raw_workout)

        record = EventRecordCreate(
            category="workout",
            type=workout_type.value,
            source_name="intervals.icu",
            device_model=None,
            duration_seconds=duration_seconds,
            start_datetime=start_dt,
            end_datetime=end_dt,
            zone_offset=zone_offset,
            id=workout_id,
            external_id=str(raw_workout.get("id")) if raw_workout.get("id") is not None else None,
            source="intervals_icu",
            user_id=user_id,
        )

        # RPE: intervals.icu's own icu_rpe is the populated field; perceived_exertion
        # (Garmin/manual) is the fallback. Both on a ~1-10 scale.
        rpe = raw_workout.get("icu_rpe")
        if rpe is None:
            rpe = raw_workout.get("perceived_exertion")

        # Race ground truth + per-activity load-metric cross-check (training-effectiveness-
        # predictor Phase 1 step 0, 2026-07-21) -- see workout_race_and_load_columns migration.
        strava_id = raw_workout.get("strava_id")

        detail = EventRecordDetailCreate(
            record_id=workout_id,
            name=raw_workout.get("name"),
            description=raw_workout.get("description"),
            perceived_exertion=self._dec(rpe),
            feel=raw_workout.get("feel"),
            average_weather_temp=self._dec(raw_workout.get("average_weather_temp")),
            icu_training_load=raw_workout.get("icu_training_load"),
            is_race=raw_workout.get("race"),
            sub_type=raw_workout.get("sub_type"),
            pace=self._dec(raw_workout.get("pace")),
            gap=self._dec(raw_workout.get("gap")),
            trimp=self._dec(raw_workout.get("trimp")),
            hr_load=raw_workout.get("hr_load"),
            power_load=raw_workout.get("power_load"),
            pace_load=raw_workout.get("pace_load"),
            hr_load_type=raw_workout.get("hr_load_type"),
            strava_id=str(strava_id) if strava_id is not None else None,
            **metrics,
        )

        return record, detail

    def load_data(
        self,
        db: DbSession,
        user_id: UUID,
        **kwargs: Any,
    ) -> int:
        """Fetch activities in a date range and upsert EventRecord + detail. Returns count stored."""
        start = kwargs.get("start") or kwargs.get("start_date")
        end = kwargs.get("end") or kwargs.get("end_date")

        def _coerce(v: Any, default: datetime) -> datetime:
            if isinstance(v, datetime):
                return v
            if isinstance(v, str):
                return datetime.fromisoformat(v.replace("Z", "+00:00"))
            return default

        now = datetime.now(timezone.utc)
        start_dt = _coerce(start, now - timedelta(days=30))
        end_dt = _coerce(end, now)

        raw_activities = self.get_workouts(db, user_id, start_dt, end_dt)

        count = 0
        for raw in raw_activities:
            if not isinstance(raw, dict) or not raw.get("start_date"):
                log_structured(
                    self.logger,
                    "warning",
                    "Skipping intervals.icu activity without start_date",
                    provider="intervals_icu",
                    action="intervals_icu_skip_no_start",
                    user_id=str(user_id),
                    activity_id=str(raw.get("id")) if isinstance(raw, dict) else None,
                )
                continue
            record, detail = self._normalize_workout(raw, user_id)
            created_record = event_record_service.create(db, record)
            detail_for_record = detail.model_copy(update={"record_id": created_record.id})

            # event_record_service.create() is insert-once: on the unique
            # (data_source_id, start_datetime, end_datetime) index it rolls the INSERT back
            # and returns the stored row unchanged. A plain create_detail() here is then
            # swallowed as a duplicate, so anything edited on intervals.icu after an
            # activity was first imported -- renames, the Hevy set/rep breakdown that
            # arrives via Strava, RPE/feel filled in later, load metrics recomputed on a
            # zone change -- stays invisible to the store forever. Upsert instead.
            existing_detail = event_record_service.event_record_detail_repo.get_by_record_id(
                db,
                created_record.id,
            )
            if existing_detail is None:
                event_record_service.create_detail(db, detail_for_record)
            else:
                refreshed = {
                    field: value
                    for field in self.REFRESHABLE_DETAIL_FIELDS
                    if (value := getattr(detail_for_record, field, None)) is not None
                }
                if refreshed:
                    event_record_service.event_record_detail_repo.update_workout_fields(
                        db,
                        created_record.id,
                        refreshed,
                    )
                    db.commit()
            count += 1

        return count
