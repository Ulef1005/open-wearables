"""Coverage declaration for the garminconnect provider (single source of truth).

Slice 1 = daily scalars that map onto SeriesTypes that ALREADY exist in the OW seed table,
so this slice needs zero series-type seeding (lowest corruption risk). New garmin_* series
types (training readiness, ACWR, endurance/hill, intensity minutes) arrive in slice 2.
"""

from app.schemas.enums import SeriesType

# get_stats(day) field -> SeriesType. All daily totals. Values are taken as-is (no scaling).
DAILY_STATS: dict[str, SeriesType] = {
    "restingHeartRate": SeriesType.resting_heart_rate,     # bpm
    "totalSteps": SeriesType.steps,                        # count
    "activeKilocalories": SeriesType.energy,               # kcal (active)
    "bmrKilocalories": SeriesType.basal_energy,            # kcal (basal)
    "floorsAscended": SeriesType.flights_climbed,          # count
    "averageStressLevel": SeriesType.garmin_stress_level,  # 0-100 score
    "averageSpo2": SeriesType.oxygen_saturation,           # percent
    "avgWakingRespirationValue": SeriesType.respiratory_rate,  # brpm
    "bodyBatteryAtWakeTime": SeriesType.garmin_body_battery,   # 0-100 (wake-time snapshot)
}

# AVG get_stats daily fields whose SeriesType ALSO receives an intraday stream (slice 3).
# On intraday days we skip these daily scalars: they are AVERAGES, so (a) storing them as a
# sample would pollute the intraday-based average, and (b) a daily value at 00:00:00Z would
# collide on the unique key (data_source, series_type, recorded_at) with the midnight intraday
# sample. The intraday stream is the better source; the daily average is derivable from it.
# Older (pre-intraday) days keep the daily average as their only source.
#
# NOTE: totalSteps is deliberately NOT here. steps is a SUM series: its intraday buckets do
# NOT sum back to Garmin's authoritative daily total (device-side reconciliation), so we keep
# the daily total (is_daily_total=True) alongside intraday (False) — that is exactly what the
# flag is for (prefer-daily aggregation sums the total and ignores intraday). The one midnight
# intraday bucket that would collide with the daily total is dropped in the handler instead.
OVERLAP_DAILY_FIELDS: frozenset[str] = frozenset(
    {"averageStressLevel", "averageSpo2", "bodyBatteryAtWakeTime"}
)

# Body composition (get_body_composition) field -> (SeriesType, scale).
# Garmin reports weight + tissue masses in GRAMS; OW weight/muscle series are kg -> scale 1/1000.
BODY_COMPOSITION: dict[str, tuple[SeriesType, float]] = {
    "weight": (SeriesType.weight, 0.001),                  # g -> kg
    "bodyFat": (SeriesType.body_fat_percentage, 1.0),      # percent
    "bmi": (SeriesType.body_mass_index, 1.0),              # kg/m^2
    "muscleMass": (SeriesType.skeletal_muscle_mass, 0.001),  # g -> kg
}

# --- slice 2: derived model metrics (new garmin_* SeriesTypes, ids 224+) ---

# get_training_readiness(day)[0] field -> SeriesType (daily).
READINESS: dict[str, SeriesType] = {
    "score": SeriesType.garmin_training_readiness,   # 0-100
    "recoveryTime": SeriesType.garmin_recovery_time,  # minutes remaining (Garmin caps at 5760 = 96h)
    "acuteLoad": SeriesType.garmin_acute_load,        # 7-day acute load
}

# get_intensity_minutes_data(day) field -> SeriesType (daily).
INTENSITY_MINUTES: dict[str, SeriesType] = {
    "moderateMinutes": SeriesType.garmin_intensity_minutes_moderate,
    "vigorousMinutes": SeriesType.garmin_intensity_minutes_vigorous,
}

# get_hrv_data(day).hrvSummary.lastNightAvg (ms) -> existing rMSSD type (no new seed).
HRV_LASTNIGHT_SERIES = SeriesType.heart_rate_variability_rmssd

# Standalone scalars pulled once per sync (recorded at their own dates).
#   VO2max        <- get_training_status().mostRecentVO2Max.generic.vo2MaxPreciseValue (ml/kg/min)
#   Fitness age   <- get_fitnessage_data().fitnessAge                                  (years)
#   Endurance     <- get_endurance_score().enduranceScoreDTO.overallScore              (score)
#   Hill          <- get_hill_score().hillScoreDTOList[latest].overallScore            (score)
VO2MAX_SERIES = SeriesType.vo2_max
FITNESS_AGE_SERIES = SeriesType.garmin_fitness_age
ENDURANCE_SERIES = SeriesType.garmin_endurance_score
HILL_SERIES = SeriesType.garmin_hill_score

# get_sleep_data(day).dailySleepDTO.sleepScores.overall.value -- Garmin native sleep score (0-100).
SLEEP_SCORE_SERIES = SeriesType.garmin_sleep_score

# --- workouts (2026-07-21): get_activities_by_date -> EventRecord (category=workout) ---
# Standard metrics + Garmin's own per-activity EPOC-based load (activityTrainingLoad,
# aerobic/anaerobicTrainingEffect) -- an independent cross-check against intervals.icu's
# hr_load/power_load/pace_load. See training-effectiveness-predictor Phase 1 step 0.
WORKOUT_FIELDS: frozenset[str] = frozenset({
    "heart_rate_avg",
    "heart_rate_max",
    "distance",
    "average_speed",
    "max_speed",
    "total_elevation_gain",
    "energy_burned",
    "average_cadence",
    "moving_time_seconds",
    "name",
    "garmin_training_load",
    "aerobic_training_effect",
    "anaerobic_training_effect",
})

# --- slice 3: intraday sample streams (is_daily_total=False, at real timestamps) ---
# Only fetched for days within this age (older backfill days stay daily-only so the
# 7-yr history doesn't explode into millions of intraday rows).
INTRADAY_MAX_AGE_DAYS = 400
INTRADAY_HR_SERIES = SeriesType.heart_rate                 # get_heart_rates -> [[ts_ms, bpm]]
INTRADAY_STRESS_SERIES = SeriesType.garmin_stress_level    # stressValuesArray (skip <0 markers)
INTRADAY_BB_SERIES = SeriesType.garmin_body_battery        # bodyBatteryValuesArray[2] (MEASURED only)
INTRADAY_STEPS_SERIES = SeriesType.steps                   # get_steps_data 15-min buckets
INTRADAY_SPO2_SERIES = SeriesType.oxygen_saturation        # spO2SingleValues (when present)

TIMESERIES: frozenset[SeriesType] = frozenset(
    {
        *DAILY_STATS.values(),
        *(st for st, _ in BODY_COMPOSITION.values()),
        *READINESS.values(),
        *INTENSITY_MINUTES.values(),
        HRV_LASTNIGHT_SERIES,
        VO2MAX_SERIES,
        FITNESS_AGE_SERIES,
        ENDURANCE_SERIES,
        HILL_SERIES,
        SLEEP_SCORE_SERIES,
        INTRADAY_HR_SERIES,  # the rest of the intraday types already appear above
    }
)
