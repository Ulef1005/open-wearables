"""garminconnect activities -> workouts (EventRecord + EventRecordDetail).

Fetches activities via python-garminconnect's get_activities_by_date (token-store
session, same auth as data_247.py -- no OAuth). Populates the standard metrics (HR,
distance, duration, cadence, calories) plus Garmin's own per-activity EPOC-based load
-- activityTrainingLoad, aerobic/anaerobicTrainingEffect -- an independent cross-check
against intervals.icu's hr_load/power_load/pace_load (see the
training-effectiveness-predictor project, Phase 1 step 0, 2026-07-21).

Stored as its own event_record row (source_name="garminconnect"), never merged with
the intervals.icu row for the same physical activity -- the same coexist-not-merge
pattern already used for sleep (garminconnect vs. intervals_icu sleep rows). Matching
the two rows for a given session is a query-time join (by date/duration proximity),
not a storage-time merge -- deliberately, so each provider's own numbers stay
independently inspectable.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text

from app.constants.workout_types.garmin import get_unified_workout_type
from app.database import DbSession
from app.schemas.model_crud.activities import (
    EventRecordCreate,
    EventRecordDetailCreate,
    EventRecordMetrics,
)
from app.services.event_record_service import event_record_service
from app.services.providers.garminconnect.client import GarminClient
from app.services.providers.templates.base_workouts import BaseWorkoutsTemplate
from app.utils.dates import offset_to_iso
from app.utils.structured_logging import log_structured


class GarminconnectWorkouts(BaseWorkoutsTemplate):
    """garminconnect activities handler. Token-store auth (no OAuth), REST pull."""

    def __init__(
        self,
        workout_repo: Any,
        connection_repo: Any,
        provider_name: str,
        api_base_url: str,
        oauth: Any = None,
    ) -> None:
        super().__init__(workout_repo, connection_repo, provider_name, api_base_url, oauth)
        self.client = GarminClient()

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
        """List activities in [start_date, end_date] via the garminconnect client."""
        g = self.client.session()
        return g.get_activities_by_date(self._d(start_date), self._d(end_date))

    def _build_metrics(self, raw: dict[str, Any]) -> EventRecordMetrics:
        metrics: EventRecordMetrics = {}

        if raw.get("averageHR") is not None:
            metrics["heart_rate_avg"] = self._dec(raw["averageHR"])
        if raw.get("maxHR") is not None:
            metrics["heart_rate_max"] = int(raw["maxHR"])

        if raw.get("distance") is not None:
            metrics["distance"] = self._dec(raw["distance"])

        if raw.get("averageSpeed") is not None:
            metrics["average_speed"] = self._dec(raw["averageSpeed"])
        if raw.get("maxSpeed") is not None:
            metrics["max_speed"] = self._dec(raw["maxSpeed"])

        if raw.get("calories") is not None:
            metrics["energy_burned"] = self._dec(raw["calories"])

        # Cadence field name varies by sport (running vs. cycling).
        cadence = raw.get("averageRunningCadenceInStepsPerMinute")
        if cadence is None:
            cadence = raw.get("averageBikingCadenceInRevPerMinute")
        if cadence is not None:
            metrics["average_cadence"] = self._dec(cadence)

        if raw.get("elevationGain") is not None:
            metrics["total_elevation_gain"] = self._dec(raw["elevationGain"])

        moving = raw.get("movingDuration") or raw.get("duration")
        if moving is not None:
            metrics["moving_time_seconds"] = int(moving)

        return metrics

    def _normalize_workout(
        self,
        raw: dict[str, Any],
        user_id: UUID,
    ) -> tuple[EventRecordCreate, EventRecordDetailCreate]:
        """Normalize a garminconnect activity dict to EventRecord + EventRecordDetail."""
        workout_id = uuid4()

        type_key = ((raw.get("activityType") or {}).get("typeKey") or "").upper()
        workout_type = get_unified_workout_type(type_key)

        # startTimeGMT is "YYYY-MM-DD HH:MM:SS", naive but actually UTC.
        start_dt = datetime.strptime(raw["startTimeGMT"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        duration_seconds = int(raw.get("duration") or 0)
        end_dt = start_dt + timedelta(seconds=duration_seconds)

        zone_offset = None
        local_str = raw.get("startTimeLocal")
        if local_str:
            local_naive = datetime.strptime(local_str, "%Y-%m-%d %H:%M:%S")
            offset_seconds = int((local_naive - start_dt.replace(tzinfo=None)).total_seconds())
            zone_offset = offset_to_iso(offset_seconds)

        metrics = self._build_metrics(raw)

        record = EventRecordCreate(
            category="workout",
            type=workout_type.value,
            source_name="garminconnect",
            device_model=None,
            duration_seconds=duration_seconds,
            start_datetime=start_dt,
            end_datetime=end_dt,
            zone_offset=zone_offset,
            id=workout_id,
            external_id=str(raw["activityId"]) if raw.get("activityId") is not None else None,
            source="garminconnect",
            user_id=user_id,
        )

        detail = EventRecordDetailCreate(
            record_id=workout_id,
            name=raw.get("activityName"),
            garmin_training_load=self._dec(raw.get("activityTrainingLoad")),
            aerobic_training_effect=self._dec(raw.get("aerobicTrainingEffect")),
            anaerobic_training_effect=self._dec(raw.get("anaerobicTrainingEffect")),
            **metrics,
        )

        return record, detail

    def _existing_external_ids(self, db: DbSession, user_id: UUID) -> set[str]:
        """external_ids already stored for garminconnect workouts -- makes load_data
        idempotent (safe to re-run/resume/overlap) since event_record has no upsert path
        of its own (a plain create(), and a unique index on
        (data_source_id, start_datetime, end_datetime) that would otherwise raise on a
        re-run). event_record has no user_id column (association is via data_source_id);
        source_name + category scope this correctly for this single-user store. Queried
        once per load_data call, not per activity."""
        rows = db.execute(
            text(
                "select external_id from event_record "
                "where category = 'workout' "
                "and source_name = 'garminconnect' and external_id is not null"
            ),
        ).all()
        return {r[0] for r in rows}

    def load_data(
        self,
        db: DbSession,
        user_id: UUID,
        **kwargs: Any,
    ) -> int:
        """Fetch activities in a date range and create EventRecord + detail for any not
        already stored. Returns count of NEWLY stored activities (idempotent)."""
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
        existing = self._existing_external_ids(db, user_id)

        count = 0
        for raw in raw_activities:
            if not isinstance(raw, dict) or not raw.get("startTimeGMT"):
                log_structured(
                    self.logger,
                    "warning",
                    "Skipping garminconnect activity without startTimeGMT",
                    provider="garminconnect",
                    action="garminconnect_skip_no_start",
                    user_id=str(user_id),
                    activity_id=str(raw.get("activityId")) if isinstance(raw, dict) else None,
                )
                continue
            ext_id = str(raw["activityId"]) if raw.get("activityId") is not None else None
            if ext_id is not None and ext_id in existing:
                continue  # already stored -- resume/overlap safe
            record, detail = self._normalize_workout(raw, user_id)
            created_record = event_record_service.create(db, record)
            detail_for_record = detail.model_copy(update={"record_id": created_record.id})
            event_record_service.create_detail(db, detail_for_record)
            if ext_id is not None:
                existing.add(ext_id)
            count += 1

        return count
