"""MCP tool for the personalized training-state view (training-effectiveness-predictor).

Reads training_predictor.daily_metrics -- the daily engine's output on rasp
(CTL/ATL/Form in both the raw-Banister sum form and the standard TrainingPeaks
PMC form, ACWR, HRV baseline, and Efficiency Factor). That schema is NOT part of
the open-wearables domain API, so unlike the other MCP tools this one reads the
Postgres table directly via `docker exec ow-db psql` -- the same pattern the
rasp-infra health/engine scripts already use, and the MCP process (nanobot,
User=ulef, docker group) can run it. Read-only.

This is a DESCRIPTIVE view: it reports and explains the current fitness/fatigue
state and recent trend. It is NOT a forecast -- the predictive Banister fit did
not validate (see the project's Phase 2). Never present these numbers as a
prediction of a future race result.
"""
import asyncio
import logging
import subprocess

from fastmcp import FastMCP

logger = logging.getLogger(__name__)

training_state_router = FastMCP(name="Training State Tools")

_FIELDS = ["metric_date", "ctl_std", "atl_std", "tsb", "ctl", "atl", "form",
           "acwr", "ef", "ef_baseline", "hrv", "hrv_baseline", "hrv_z"]


def _query_rows(days: int) -> list[dict]:
    """Latest `days`+2 daily rows, newest first. Blocking (run in a thread)."""
    sql = (
        f"select {', '.join(_FIELDS)} from training_predictor.daily_metrics "
        f"order by metric_date desc limit {int(days) + 2}"
    )
    out = subprocess.run(
        ["docker", "exec", "ow-db", "psql", "-U", "open-wearables",
         "-d", "open-wearables", "-tAF", "|", "-c", sql],
        capture_output=True, text=True, check=True, timeout=20).stdout
    rows = []
    for line in out.splitlines():
        if not line.strip():
            continue
        vals = line.split("|")
        row = {}
        for k, v in zip(_FIELDS, vals):
            v = v.strip()
            if v == "":
                row[k] = None
            elif k == "metric_date":
                row[k] = v
            else:
                row[k] = float(v)
        rows.append(row)
    return rows


def _num(v, nd=1):
    return None if v is None else round(v, nd)


@training_state_router.tool
async def get_training_state(days: int = 28, user_id: str | None = None) -> dict:
    """
    Get the current training-state snapshot and recent trend for the (single) user.

    DESCRIPTIVE, not predictive: reports and explains where the athlete's
    fitness/fatigue stands right now and how it's trending. Do NOT present these
    as a forecast of a future race result (the predictive model was not validated).

    Use this for questions like: "am I fresh or carrying fatigue?", "how's my
    fitness / efficiency trending?", "should I be recovered for the weekend?".

    Args:
        days: Trend look-back window in days (default 28). The response compares
              today's values to this many days ago.
        user_id: Ignored (single-user store) -- accepted for interface consistency.

    Returns:
        as_of: the latest date with data.
        freshness: {tsb, label} -- TSB on the STANDARD PMC scale (matches
            intervals.icu; higher = fresher, negative = carrying fatigue).
        fitness: {ctl, atl} -- standard PMC chronic/acute training load.
        efficiency: {ef_current, ef_prior, trend_pct, direction} -- Efficiency
            Factor (grade-adjusted speed / HR on aerobic runs); higher = fitter.
        acwr: acute:chronic workload ratio (injury-risk flag, ~0.8-1.3 typical).
        hrv: {latest, baseline, z} -- rMSSD vs 30-day baseline.
        trend: {ctl_change, ctl_direction} over the window.
        raw_sum_form: {ctl, atl, form} -- the raw Banister SUM scale (~42x the
            standard; its "form" is not a freshness signal). Use the `freshness`
            and `fitness` fields above for interpretation, not these.

    Notes for LLMs:
        - Lead with freshness (tsb) and the efficiency trend -- those are the
          human-meaningful signals. CTL is fitness level, TSB is freshness.
        - TSB scale here is smaller than a TrainingPeaks TSS-based TSB because
          the load metric is HRSS; read the sign and the trend, not the absolute
          magnitude against generic +25/-30 rules of thumb.
        - Keep it descriptive/explanatory; never phrase as a race prediction.
    """
    try:
        rows = await asyncio.to_thread(_query_rows, days)
        if not rows:
            return {"error": "no training-state data available", "as_of": None}

        cur = rows[0]
        prior = rows[min(len(rows) - 1, days)]  # ~`days` ago (rows are daily, newest-first)

        tsb = cur["tsb"]
        if tsb is None:
            label = "unknown"
        elif tsb > 5:
            label = "fresh"
        elif tsb >= -5:
            label = "balanced"
        elif tsb >= -15:
            label = "carrying fatigue"
        else:
            label = "heavy fatigue / building"

        ef_cur = cur["ef_baseline"]
        ef_prior = prior["ef_baseline"]
        trend_pct = direction = None
        if ef_cur is not None and ef_prior:
            trend_pct = round((ef_cur - ef_prior) / ef_prior * 100, 1)
            direction = "up" if trend_pct > 1 else "down" if trend_pct < -1 else "flat"

        ctl_change = None
        ctl_dir = None
        if cur["ctl_std"] is not None and prior["ctl_std"] is not None:
            ctl_change = round(cur["ctl_std"] - prior["ctl_std"], 1)
            ctl_dir = "rising" if ctl_change > 0.5 else "falling" if ctl_change < -0.5 else "flat"

        return {
            "as_of": cur["metric_date"],
            "freshness": {"tsb": _num(tsb), "label": label,
                          "note": "standard PMC scale (matches intervals.icu); higher = fresher"},
            "fitness": {"ctl": _num(cur["ctl_std"]), "atl": _num(cur["atl_std"]),
                        "note": "standard PMC chronic/acute load"},
            "efficiency": {"ef_current": _num(ef_cur, 2), "ef_prior": _num(ef_prior, 2),
                           "trend_pct": trend_pct, "direction": direction,
                           "note": "aerobic Efficiency Factor (grade-adj speed / HR); higher = fitter"},
            "acwr": _num(cur["acwr"], 2),
            "hrv": {"latest": _num(cur["hrv"]), "baseline": _num(cur["hrv_baseline"]),
                    "z": _num(cur["hrv_z"], 2)},
            "trend": {"window_days": days, "ctl_change": ctl_change, "ctl_direction": ctl_dir,
                      "compared_to": prior["metric_date"]},
            "raw_sum_form": {"ctl": _num(cur["ctl"]), "atl": _num(cur["atl"]), "form": _num(cur["form"]),
                             "note": "raw Banister SUM scale (~42x standard); NOT a freshness signal -- "
                                     "use freshness/fitness fields above"},
        }
    except subprocess.TimeoutExpired:
        logger.error("get_training_state: DB query timed out")
        return {"error": "training-state query timed out", "as_of": None}
    except Exception as e:
        logger.exception(f"get_training_state failed: {e}")
        return {"error": f"failed to read training state: {e}", "as_of": None}
