"""garminconnect 24/7 handler — slices 1-4: daily scalars + sleep -> timeseries + EventRecord.

Per day in the sync window we pull get_stats(day) for the daily wellness/activity scalars.
Body composition (get_body_composition, one range call) yields one sample per weigh-in date.
VO2max (get_training_status) and fitness age (get_fitnessage_data) are pulled once for the
window end and recorded at their own dates. Slice 4 (2026-07-12): get_sleep_data(day) ->
sleep EventRecord + SleepDetails (duration, deep/light/rem/awake minutes, raw sleepLevels
stage segments) + a garmin_sleep_score timeseries sample (dailySleepDTO.sleepScores.overall.value).
Recovery/activity-sample handlers remain stubbed — no concrete use case yet.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from app.config import settings
from app.constants.sleep import SleepStageType
from app.database import DbSession
from app.repositories.data_point_series_repository import WriteCounts
from app.schemas.enums import ProviderName, SeriesType
from app.schemas.enums.aggregation_method import daily_total_flag
from app.schemas.model_crud.activities import (
    EventRecordCreate,
    EventRecordDetailCreate,
    SleepStage,
    TimeSeriesSampleCreate,
)
from app.services.event_record_service import event_record_service
from app.services.providers.garminconnect import coverage
from app.services.providers.garminconnect.client import GarminClient
from app.services.providers.templates.base_247_data import Base247DataTemplate
from app.services.timeseries_service import timeseries_service
from app.utils.dates import offset_to_iso


class GarminconnectData247(Base247DataTemplate):
    """Garmin Connect daily scalars -> daily-total timeseries samples."""

    def __init__(self, provider_name: str, api_base_url: str, oauth: Any = None):
        super().__init__(provider_name, api_base_url, oauth)
        self.client = GarminClient()

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _day_strs(start_time: datetime, end_time: datetime) -> list[str]:
        d0, d1 = start_time.date(), end_time.date()
        out, d = [], d0
        while d <= d1:
            out.append(d.isoformat())
            d += timedelta(days=1)
        return out

    @staticmethod
    def _midnight_utc(day: str) -> datetime | None:
        try:
            return datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except (ValueError, TypeError):
            return None

    def _sample(
        self, user_id: UUID, recorded_at: datetime, st: SeriesType, val: Any,
        is_daily: bool = True,
    ) -> TimeSeriesSampleCreate:
        # is_daily_total is meaningful only for SUM series (True=daily rollup, False=intraday
        # summable sample); AVG/MAX series get None. daily_total_flag() centralises this so a
        # daily total is never summed with its own intraday samples.
        return TimeSeriesSampleCreate(
            id=uuid4(),
            user_id=user_id,
            source=self.provider_name,
            recorded_at=recorded_at,
            value=Decimal(str(val)),
            series_type=st,
            is_daily_total=daily_total_flag(st, is_daily),
        )

    @staticmethod
    def _ms_to_dt(ms: Any) -> datetime | None:
        try:
            return datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc)
        except (ValueError, TypeError, OSError):
            return None

    @staticmethod
    def _iso_to_dt(s: Any) -> datetime | None:
        try:
            return datetime.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
        except (ValueError, TypeError):
            return None

    _SLEEP_STAGE_MAP = {
        0.0: SleepStageType.DEEP,
        1.0: SleepStageType.LIGHT,
        2.0: SleepStageType.REM,
        3.0: SleepStageType.AWAKE,
    }  # empirically verified against dailySleepDTO deep/light/rem/awakeSleepSeconds, 2026-07-12

    def _load_and_save_sleep(
        self, db: DbSession, user_id: UUID, g: Any, day: str, samples: list,
    ) -> bool:
        """Fetch one day's sleep, save as an EventRecord + SleepDetails, and append the
        native Garmin sleep score (if present) to the samples list. Returns True if a sleep
        record was saved."""
        try:
            raw = g.get_sleep_data(day)
        except Exception:
            self.logger.exception("garminconnect: get_sleep_data failed for %s", day)
            return False
        dto = (raw or {}).get("dailySleepDTO") or {}
        start_ms, end_ms = dto.get("sleepStartTimestampGMT"), dto.get("sleepEndTimestampGMT")
        start_local_ms = dto.get("sleepStartTimestampLocal")
        if not start_ms or not end_ms:
            return False
        start_dt, end_dt = self._ms_to_dt(start_ms), self._ms_to_dt(end_ms)
        if start_dt is None or end_dt is None:
            return False
        zone_offset = (
            offset_to_iso(int((start_local_ms - start_ms) / 1000)) if start_local_ms else None
        )

        stages: list[SleepStage] = []
        for seg in raw.get("sleepLevels") or []:
            stage_type = self._SLEEP_STAGE_MAP.get(seg.get("activityLevel"))
            seg_start, seg_end = self._iso_to_dt(seg.get("startGMT")), self._iso_to_dt(seg.get("endGMT"))
            if stage_type is not None and seg_start is not None and seg_end is not None:
                stages.append(SleepStage(stage=stage_type, start_time=seg_start, end_time=seg_end))

        def _min(secs: Any) -> int | None:
            return round(secs / 60) if isinstance(secs, (int, float)) else None

        sleep_id = uuid4()
        record = EventRecordCreate(
            id=sleep_id,
            category="sleep",
            type="sleep_session",
            source_name="garminconnect",
            provider=ProviderName.GARMINCONNECT,
            external_id=f"garmin-sleep-{day}",
            duration_seconds=int(dto.get("sleepTimeSeconds") or 0),
            start_datetime=start_dt,
            end_datetime=end_dt,
            zone_offset=zone_offset,
            user_id=user_id,
        )
        detail = EventRecordDetailCreate(
            record_id=sleep_id,
            sleep_total_duration_minutes=_min(dto.get("sleepTimeSeconds")),
            sleep_time_in_bed_minutes=round((end_ms - start_ms) / 60000),
            sleep_deep_minutes=_min(dto.get("deepSleepSeconds")),
            sleep_rem_minutes=_min(dto.get("remSleepSeconds")),
            sleep_light_minutes=_min(dto.get("lightSleepSeconds")),
            sleep_awake_minutes=_min(dto.get("awakeSleepSeconds")),
            is_nap=bool(dto.get("napTimeSeconds")) and not dto.get("sleepTimeSeconds"),
            sleep_stages=stages or None,
        )
        try:
            event_record_service.create_or_merge_sleep(
                db, user_id, record, detail, settings.sleep_end_gap_minutes,
            )
        except Exception:
            self.logger.exception("garminconnect: failed to save sleep record for %s", day)
            return False

        score = ((dto.get("sleepScores") or {}).get("overall") or {}).get("value")
        if score is not None:
            samples.append(self._sample(user_id, start_dt, coverage.SLEEP_SCORE_SERIES, score))
        return True

    def _append_intraday(self, g: Any, user_id: UUID, day: str, samples: list) -> None:
        """Append intraday sample streams (is_daily_total=False) for one recent day."""
        def isample(recorded_at, st, val):
            if recorded_at is not None and val is not None:
                samples.append(self._sample(user_id, recorded_at, st, val, is_daily=False))

        # intraday heart rate -> [[ts_ms, bpm]]
        try:
            for row in (g.get_heart_rates(day) or {}).get("heartRateValues") or []:
                if len(row) >= 2:
                    isample(self._ms_to_dt(row[0]), coverage.INTRADAY_HR_SERIES, row[1])
        except Exception:
            self.logger.exception("garminconnect: intraday HR failed for %s", day)

        # all-day stress + body battery (same payload)
        try:
            st = g.get_stress_data(day) or {}
            for row in st.get("stressValuesArray") or []:
                # -1/-2 are Garmin no-data / motion markers; only keep real readings
                if len(row) >= 2 and row[1] is not None and row[1] >= 0:
                    isample(self._ms_to_dt(row[0]), coverage.INTRADAY_STRESS_SERIES, row[1])
            for row in st.get("bodyBatteryValuesArray") or []:
                # [ts, status, level, version]; keep only MEASURED samples
                if len(row) >= 3 and row[1] == "MEASURED":
                    isample(self._ms_to_dt(row[0]), coverage.INTRADAY_BB_SERIES, row[2])
        except Exception:
            self.logger.exception("garminconnect: intraday stress/body-battery failed for %s", day)

        # intraday steps (15-min buckets, ISO-GMT timestamps). steps also keeps its daily
        # total at 00:00:00Z (SUM series) — drop the one bucket that lands on that instant
        # so the intraday sample doesn't collide with / overwrite the authoritative total.
        midnight = self._midnight_utc(day)
        try:
            for bucket in g.get_steps_data(day) or []:
                dt = self._iso_to_dt(bucket.get("startGMT"))
                if dt is not None and dt != midnight:
                    isample(dt, coverage.INTRADAY_STEPS_SERIES, bucket.get("steps"))
        except Exception:
            self.logger.exception("garminconnect: intraday steps failed for %s", day)

        # intraday SpO2 (spO2SingleValues -> [[ts_ms, pct]] when the device recorded any)
        try:
            for row in (g.get_spo2_data(day) or {}).get("spO2SingleValues") or []:
                if isinstance(row, (list, tuple)) and len(row) >= 2:
                    isample(self._ms_to_dt(row[0]), coverage.INTRADAY_SPO2_SERIES, row[1])
        except Exception:
            self.logger.exception("garminconnect: intraday SpO2 failed for %s", day)

    # ------------------------------------------------------------------ the persisting entrypoint
    def load_and_save_all(
        self,
        db: DbSession,
        user_id: UUID,
        start_time: datetime,
        end_time: datetime,
        is_first_sync: bool = False,
    ) -> dict[str, Any]:
        g = self.client.session()
        samples: list[TimeSeriesSampleCreate] = []
        sleep_saved = 0
        today = datetime.now(timezone.utc).date()

        # --- per-day daily wellness/activity scalars (get_stats) ---
        for day in self._day_strs(start_time, end_time):
            ts = self._midnight_utc(day)
            if ts is None:
                continue
            try:
                age_days = (today - datetime.strptime(day, "%Y-%m-%d").date()).days
            except ValueError:
                continue
            intraday_day = age_days <= coverage.INTRADAY_MAX_AGE_DAYS
            try:
                stats = g.get_stats(day)
            except Exception:
                self.logger.exception("garminconnect: get_stats failed for %s", day)
                continue
            if not isinstance(stats, dict):
                continue
            for field, st in coverage.DAILY_STATS.items():
                # On intraday days, skip the daily scalar for series that also get an
                # intraday stream (collision on the unique key + AVG pollution otherwise).
                if intraday_day and field in coverage.OVERLAP_DAILY_FIELDS:
                    continue
                v = stats.get(field)
                if v is not None:
                    samples.append(self._sample(user_id, ts, st, v))

            # training readiness (score / recovery time / acute load)
            try:
                tr = g.get_training_readiness(day)
                r0 = tr[0] if isinstance(tr, list) and tr else {}
                for field, st in coverage.READINESS.items():
                    v = r0.get(field)
                    if v is not None:
                        samples.append(self._sample(user_id, ts, st, v))
            except Exception:
                self.logger.exception("garminconnect: get_training_readiness failed for %s", day)

            # intensity minutes (daily moderate / vigorous)
            try:
                im = g.get_intensity_minutes_data(day)
                if isinstance(im, dict):
                    for field, st in coverage.INTENSITY_MINUTES.items():
                        v = im.get(field)
                        if v is not None:
                            samples.append(self._sample(user_id, ts, st, v))
            except Exception:
                self.logger.exception("garminconnect: get_intensity_minutes_data failed for %s", day)

            # HRV last-night average (-> existing rMSSD type)
            try:
                summary = (g.get_hrv_data(day) or {}).get("hrvSummary") or {}
                ln = summary.get("lastNightAvg")
                if ln is not None:
                    samples.append(self._sample(user_id, ts, coverage.HRV_LASTNIGHT_SERIES, ln))
            except Exception:
                self.logger.exception("garminconnect: get_hrv_data failed for %s", day)

            # sleep — EventRecord + SleepDetails (stages, native score)
            if self._load_and_save_sleep(db, user_id, g, day, samples):
                sleep_saved += 1

            # intraday streams — only for recent days (older backfill days stay daily-only)
            if intraday_day:
                self._append_intraday(g, user_id, day, samples)

        # --- body composition (one range call -> one sample per weigh-in) ---
        try:
            bc = g.get_body_composition(
                start_time.date().isoformat(), end_time.date().isoformat()
            )
            for entry in (bc or {}).get("dateWeightList", []):
                ts = self._midnight_utc(entry.get("calendarDate"))
                if ts is None:
                    continue
                for field, (st, scale) in coverage.BODY_COMPOSITION.items():
                    v = entry.get(field)
                    if v is not None:
                        samples.append(self._sample(user_id, ts, st, float(v) * scale))
        except Exception:
            self.logger.exception("garminconnect: get_body_composition failed")

        # --- VO2max (recorded at its own most-recent date) ---
        try:
            generic = (
                (g.get_training_status(end_time.date().isoformat()) or {})
                .get("mostRecentVO2Max", {})
                or {}
            ).get("generic") or {}
            vo2, vday = generic.get("vo2MaxPreciseValue"), self._midnight_utc(generic.get("calendarDate"))
            if vo2 is not None and vday is not None:
                samples.append(self._sample(user_id, vday, coverage.VO2MAX_SERIES, vo2))
        except Exception:
            self.logger.exception("garminconnect: get_training_status (VO2max) failed")

        # --- endurance score (once; recorded at its own date) ---
        try:
            esd = (g.get_endurance_score(
                start_time.date().isoformat(), end_time.date().isoformat()
            ) or {}).get("enduranceScoreDTO") or {}
            val, eday = esd.get("overallScore"), self._midnight_utc(esd.get("calendarDate"))
            if val is not None and eday is not None:
                samples.append(self._sample(user_id, eday, coverage.ENDURANCE_SERIES, val))
        except Exception:
            self.logger.exception("garminconnect: get_endurance_score failed")

        # --- hill score (once; latest entry by calendarDate) ---
        try:
            hlist = (g.get_hill_score(
                start_time.date().isoformat(), end_time.date().isoformat()
            ) or {}).get("hillScoreDTOList") or []
            if hlist:
                latest = max(hlist, key=lambda h: h.get("calendarDate") or "")
                val, hday = latest.get("overallScore"), self._midnight_utc(latest.get("calendarDate"))
                if val is not None and hday is not None:
                    samples.append(self._sample(user_id, hday, coverage.HILL_SERIES, val))
        except Exception:
            self.logger.exception("garminconnect: get_hill_score failed")

        # --- fitness age (recorded at the window end date) ---
        try:
            fa = (g.get_fitnessage_data(end_time.date().isoformat()) or {}).get("fitnessAge")
            fday = self._midnight_utc(end_time.date().isoformat())
            if fa is not None and fday is not None:
                samples.append(self._sample(user_id, fday, coverage.FITNESS_AGE_SERIES, fa))
        except Exception:
            self.logger.exception("garminconnect: get_fitnessage_data failed")

        counts = WriteCounts(0, 0)
        if samples:
            counts = timeseries_service.bulk_create_samples(db, samples)
        db.commit()
        return {"garmin_daily_timeseries": counts, "sleep_sessions": sleep_saved}

    # ------------------------------------------------------------------ abstract-method satisfaction
    def get_daily_activity_statistics(self, db, user_id, start_date, end_date):
        return []

    def normalize_daily_activity(self, raw_stats, user_id):
        return raw_stats

    def get_sleep_data(self, db, user_id, start_time, end_time):
        return []

    def normalize_sleep(self, raw_sleep, user_id):
        return None

    def get_recovery_data(self, db, user_id, start_time, end_time):
        return []

    def normalize_recovery(self, raw_recovery, user_id):
        return raw_recovery

    def get_activity_samples(self, db, user_id, start_time, end_time):
        return []

    def normalize_activity_samples(self, raw_samples, user_id):
        return {}
