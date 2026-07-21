"""workout_race_and_load_columns

Add intervals.icu race + per-activity load-metric fields to workout_details, for
the training-effectiveness-predictor project (Phase 1 step 0):
is_race, sub_type (race ground truth); pace, gap, trimp, hr_load, power_load,
pace_load, hr_load_type (per-activity load cross-check); strava_id (provenance).

Revision ID: e3f5a9c7b2d1
Revises: a1c2e4f6d8b0

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e3f5a9c7b2d1"
down_revision: Union[str, None] = "a1c2e4f6d8b0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("workout_details", sa.Column("is_race", sa.Boolean(), nullable=True))
    op.add_column("workout_details", sa.Column("sub_type", sa.String(length=32), nullable=True))
    op.add_column("workout_details", sa.Column("pace", sa.Numeric(precision=5, scale=2), nullable=True))
    op.add_column("workout_details", sa.Column("gap", sa.Numeric(precision=5, scale=2), nullable=True))
    op.add_column("workout_details", sa.Column("trimp", sa.Numeric(precision=10, scale=3), nullable=True))
    op.add_column("workout_details", sa.Column("hr_load", sa.Integer(), nullable=True))
    op.add_column("workout_details", sa.Column("power_load", sa.Integer(), nullable=True))
    op.add_column("workout_details", sa.Column("pace_load", sa.Integer(), nullable=True))
    op.add_column("workout_details", sa.Column("hr_load_type", sa.String(length=32), nullable=True))
    op.add_column("workout_details", sa.Column("strava_id", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("workout_details", "strava_id")
    op.drop_column("workout_details", "hr_load_type")
    op.drop_column("workout_details", "pace_load")
    op.drop_column("workout_details", "power_load")
    op.drop_column("workout_details", "hr_load")
    op.drop_column("workout_details", "trimp")
    op.drop_column("workout_details", "gap")
    op.drop_column("workout_details", "pace")
    op.drop_column("workout_details", "sub_type")
    op.drop_column("workout_details", "is_race")
