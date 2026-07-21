"""One-off backfill: populate the 10 new race/load columns on existing workout_details
rows for intervals.icu workouts (added 2026-07-21, training-effectiveness-predictor
Phase 1 step 0). Targeted UPDATE by record_id -- never inserts, never duplicates.
Idempotent: safe to re-run."""
import os
from uuid import uuid4
from sqlalchemy import text
from app.database import engine
from app.services.providers.intervals_icu import client
from app.services.providers.intervals_icu.workouts import IntervalsIcuWorkouts

DRY_RUN = os.environ.get("DRY_RUN", "1") != "0"
print("DRY_RUN =", DRY_RUN, "(set DRY_RUN=0 to actually commit)")

with engine.connect() as c:
    key = c.execute(text("select access_token from user_connection "
                         "where provider ilike :p and access_token is not null limit 1"),
                    {"p": "%interval%"}).first()[0]

# 1) one bulk fetch of the full history
acts = client.get_activities(key, "2019-01-01", "2026-12-31")
by_id = {str(a["id"]): a for a in acts if a.get("id") is not None}
print("activities fetched from API:", len(acts))

# 2) existing intervals.icu workout rows needing backfill
with engine.connect() as c:
    rows = c.execute(text(
        "select er.id as record_id, er.external_id "
        "from event_record er "
        "where er.category='workout' and er.source_name='intervals.icu' "
        "and er.external_id is not null")).all()
print("existing intervals.icu workout rows:", len(rows))

w = object.__new__(IntervalsIcuWorkouts)
dummy_user = uuid4()

updated, no_match, errors = 0, 0, 0
UPDATE_SQL = text("""
    update workout_details set
        is_race = :is_race, sub_type = :sub_type, pace = :pace, gap = :gap,
        trimp = :trimp, hr_load = :hr_load, power_load = :power_load,
        pace_load = :pace_load, hr_load_type = :hr_load_type, strava_id = :strava_id
    where record_id = :record_id
""")

conn = engine.connect()
txn = conn.begin()
for r in rows:
    raw = by_id.get(r.external_id)
    if raw is None:
        no_match += 1
        continue
    try:
        _, detail = w._normalize_workout(raw, dummy_user)
        conn.execute(UPDATE_SQL, {
            "record_id": r.record_id,
            "is_race": detail.is_race, "sub_type": detail.sub_type,
            "pace": detail.pace, "gap": detail.gap, "trimp": detail.trimp,
            "hr_load": detail.hr_load, "power_load": detail.power_load,
            "pace_load": detail.pace_load, "hr_load_type": detail.hr_load_type,
            "strava_id": detail.strava_id,
        })
        updated += 1
    except Exception as e:
        errors += 1
        print("  error on", r.external_id, ":", repr(e))

# also check counts WITHIN this same transaction (sees our uncommitted UPDATEs)
in_txn_races = conn.execute(text(
    "select count(*) from event_record er join workout_details wd on wd.record_id=er.id "
    "where er.source_name='intervals.icu' and er.category='workout' and wd.is_race = true")).scalar()
in_txn_hrload = conn.execute(text(
    "select count(*) from event_record er join workout_details wd on wd.record_id=er.id "
    "where er.source_name='intervals.icu' and er.category='workout' and wd.hr_load is not null")).scalar()
print(f"[within txn, pre-commit] flagged_races={in_txn_races} with_hr_load={in_txn_hrload}")

if DRY_RUN:
    txn.rollback()
    print("DRY RUN: rolled back, nothing written.")
else:
    txn.commit()
    print("COMMITTED.")
conn.close()

print(f"updated={updated} no_match_in_api={no_match} errors={errors}")

# 3) verify (post-commit reality, from a fresh connection)
with engine.connect() as c:
    total = c.execute(text(
        "select count(*) from event_record er join workout_details wd on wd.record_id=er.id "
        "where er.source_name='intervals.icu' and er.category='workout'")).scalar()
    with_hrload = c.execute(text(
        "select count(*) from event_record er join workout_details wd on wd.record_id=er.id "
        "where er.source_name='intervals.icu' and er.category='workout' and wd.hr_load is not null")).scalar()
    races = c.execute(text(
        "select count(*) from event_record er join workout_details wd on wd.record_id=er.id "
        "where er.source_name='intervals.icu' and er.category='workout' and wd.is_race = true")).scalar()
print(f"post-backfill: total_workouts={total} with_hr_load={with_hrload} flagged_races={races}")
