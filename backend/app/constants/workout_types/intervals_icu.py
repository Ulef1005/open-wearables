"""intervals.icu activity `type` values mapped to unified WorkoutType.

intervals.icu inherits Strava-style PascalCase activity types (it ingests from
Strava/Garmin). Grounded against 159 real activities on the owner's account
(17 distinct type values; ~24 activities carry type=None -> OTHER so they still land).
"""

from app.schemas.enums import WorkoutType

TYPE_TO_UNIFIED: dict[str, WorkoutType] = {
    # Running
    "Run": WorkoutType.RUNNING,
    "TrailRun": WorkoutType.TRAIL_RUNNING,
    "VirtualRun": WorkoutType.RUNNING,
    # Cycling
    "Ride": WorkoutType.CYCLING,
    "VirtualRide": WorkoutType.INDOOR_CYCLING,
    "MountainBikeRide": WorkoutType.MOUNTAIN_BIKING,
    "EMountainBikeRide": WorkoutType.E_BIKING,
    # Swimming
    "Swim": WorkoutType.SWIMMING,
    "OpenWaterSwim": WorkoutType.OPEN_WATER_SWIMMING,
    # Walking & Hiking
    "Walk": WorkoutType.WALKING,
    "Hike": WorkoutType.HIKING,
    # Winter Sports
    "AlpineSki": WorkoutType.ALPINE_SKIING,
    # Water Sports
    "StandUpPaddling": WorkoutType.STAND_UP_PADDLEBOARDING,
    # Racket Sports
    "Tennis": WorkoutType.TENNIS,
    # Gym & Fitness
    "WeightTraining": WorkoutType.STRENGTH_TRAINING,
    "Workout": WorkoutType.GENERIC,
    "Pilates": WorkoutType.PILATES,
    "Yoga": WorkoutType.YOGA,
    # Outdoor
    "RockClimbing": WorkoutType.ROCK_CLIMBING,
    # Explicit catch-alls
    "Other": WorkoutType.OTHER,
}


def get_unified_workout_type(activity_type: str | None) -> WorkoutType:
    """Convert an intervals.icu activity `type` to a unified WorkoutType.

    Unknown or missing types fall back to WorkoutType.OTHER so the activity
    is still stored (never silently dropped on an unmapped type).
    """
    if not activity_type:
        return WorkoutType.OTHER
    return TYPE_TO_UNIFIED.get(activity_type, WorkoutType.OTHER)
