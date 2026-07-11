"""garminconnect provider (python-garminconnect).

Distinct from the upstream native ``garmin`` provider (Garmin Wellness API, partner-only).
This provider reads an individual's Garmin Connect account via the unofficial
python-garminconnect library, resuming from a pre-seeded on-disk token store so the
429-prone mobile-login endpoint is never touched on scheduled syncs.
"""
