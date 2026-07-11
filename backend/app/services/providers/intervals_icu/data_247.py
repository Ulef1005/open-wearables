"""intervals.icu 24/7 handler: daily wellness -> timeseries (CTL/ATL/Form, RHR, HRV, weight, ...) + sleep."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from app.config import settings
from app.database import DbSession
from app.repositories.data_point_series_repository import WriteCounts
from app.repositories.user_connection_repository import UserConnectionRepository
from app.schemas.enums import ProviderName, SeriesType
from app.schemas.model_crud.activities import (
    EventRecordCreate,
    EventRecordDetailCreate,
    TimeSeriesSampleCreate,
)
from app.services.event_record_service import event_record_service
from app.services.providers.intervals_icu import client
from app.services.providers.intervals_icu.coverage import DIRECT_WELLNESS
from app.services.providers.templates.base_247_data import Base247DataTemplate
from app.services.timeseries_service import timeseries_service


class IntervalsIcuData247(Base247DataTemplate):
    """Wellness -> daily timeseries + sleep. intervals.icu wellness is the single daily source."""

    def __init__(self, provider_name: str, api_base_url: str, oauth: Any = None):
        super().__init__(provider_name, api_base_url, oauth)
        self.connection_repo = UserConnectionRepository()

    def _api_key(self, db: DbSession, user_id: UUID) -> str:
        conn = self.connection_repo.get_active_connection(db, user_id, ProviderName.INTERVALS_ICU.value)
        if not conn or not conn.access_token:
            raise ValueError("No active intervals.icu connection / API key for user")
        return conn.access_token

    @staticmethod
    def _d(dt: datetime) -> str:
        return dt.strftime("%Y-%m-%d")

    def _sample(self, user_id: UUID, recorded_at: datetime, st: SeriesType, val: Any) -> TimeSeriesSampleCreate:
        return TimeSeriesSampleCreate(
            id=uuid4(), user_id=user_id, source=self.provider_name,
            recorded_at=recorded_at, value=Decimal(str(val)), series_type=st, is_daily_total=True,
        )

    # ---- the method the sync task prefers (persists) ----
    def load_and_save_all(
        self, db: DbSession, user_id: UUID, start_time: datetime, end_time: datetime, is_first_sync: bool = False,
    ) -> dict[str, Any]:
        rows = client.get_wellness(self._api_key(db, user_id), self._d(start_time), self._d(end_time))
        samples: list[TimeSeriesSampleCreate] = []
        for row in rows:
            day = row.get("id")
            if not day:
                continue
            try:
                ts = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            for fld, st in DIRECT_WELLNESS.items():
                if fld == "weight" and row.get("tempWeight"):
                    continue
                v = row.get(fld)
                if v is not None:
                    samples.append(self._sample(user_id, ts, st, v))
            ctl, atl = row.get("ctl"), row.get("atl")
            if ctl is not None and atl is not None:
                samples.append(self._sample(user_id, ts, SeriesType.training_load_form, ctl - atl))
        counts = WriteCounts(0, 0)
        if samples:
            counts = timeseries_service.bulk_create_samples(db, samples)
            db.commit()
        sleep_saved = self.load_and_save_sleep(db, user_id, start_time, end_time)
        return {"wellness_timeseries": counts, "sleep_sessions": sleep_saved}

    # ---- sleep: wellness sleepSecs -> EventRecord(sleep) so OW computes its native score ----
    #
    # intervals.icu wellness exposes only a daily sleep aggregate: `sleepSecs` (total sleep),
    # `sleepScore` (Garmin proprietary), `sleepQuality`. No bed/wake timestamps and no stages.
    # We store the duration as a sleep EventRecord + SleepDetails so OW can compute its own
    # on-demand sleep score. We do NOT store intervals.icu / Garmin `sleepScore` (proprietary,
    # would collide with OW native scoring). Start/end are synthesised (nominal 06:00 UTC wake)
    # since no real times exist; the stages + consistency pillars are therefore limited.
    def load_and_save_sleep(
        self, db: DbSession, user_id: UUID, start_time: datetime, end_time: datetime,
    ) -> int:
        saved = 0
        for raw in self.get_sleep_data(db, user_id, start_time, end_time):
            norm = self._normalize_sleep_row(raw, user_id)
            if norm is None:
                continue
            record, detail = norm
            try:
                event_record_service.create_or_merge_sleep(
                    db, user_id, record, detail, settings.sleep_end_gap_minutes,
                )
                saved += 1
            except Exception:
                self.logger.exception("Failed to save intervals.icu sleep record %s", raw.get("id"))
        return saved

    def _normalize_sleep_row(
        self, raw: dict[str, Any], user_id: UUID,
    ) -> tuple[EventRecordCreate, EventRecordDetailCreate] | None:
        day = raw.get("id")
        secs = raw.get("sleepSecs") or 0
        if not day or secs <= 0:
            return None
        try:
            wake = datetime.strptime(day, "%Y-%m-%d").replace(hour=6, tzinfo=timezone.utc)
        except ValueError:
            return None
        start = wake - timedelta(seconds=int(secs))
        minutes = round(secs / 60)
        sleep_id = uuid4()
        record = EventRecordCreate(
            id=sleep_id,
            category="sleep",
            type="sleep_session",
            source_name="intervals.icu",
            provider=ProviderName.INTERVALS_ICU,
            external_id=f"intervals-sleep-{day}",
            duration_seconds=int(secs),
            start_datetime=start,
            end_datetime=wake,
            zone_offset="+00:00",
            user_id=user_id,
        )
        detail = EventRecordDetailCreate(
            record_id=sleep_id,
            sleep_total_duration_minutes=minutes,
            sleep_time_in_bed_minutes=minutes,
            is_nap=False,
        )
        return record, detail

    # ---- abstract-method satisfaction ----
    def get_daily_activity_statistics(self, db, user_id, start_date, end_date):
        return client.get_wellness(self._api_key(db, user_id), self._d(start_date), self._d(end_date))

    def normalize_daily_activity(self, raw_stats, user_id):
        return raw_stats

    def get_sleep_data(self, db, user_id, start_time, end_time):
        rows = client.get_wellness(self._api_key(db, user_id), self._d(start_time), self._d(end_time))
        return [r for r in rows if r.get("id") and (r.get("sleepSecs") or 0) > 0]

    def normalize_sleep(self, raw_sleep, user_id):
        return self._normalize_sleep_row(raw_sleep, user_id)

    def get_recovery_data(self, db, user_id, start_time, end_time):
        return []

    def normalize_recovery(self, raw_recovery, user_id):
        return raw_recovery

    def get_activity_samples(self, db, user_id, start_time, end_time):
        return []

    def normalize_activity_samples(self, raw_samples, user_id):
        return {}
