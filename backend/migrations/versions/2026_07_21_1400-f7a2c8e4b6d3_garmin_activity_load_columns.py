"""garmin_activity_load_columns

Add per-activity Garmin EPOC-based load fields to workout_details, for the
training-effectiveness-predictor project's independent load cross-check:
garmin_training_load (activityTrainingLoad), aerobic_training_effect,
anaerobic_training_effect.

Revision ID: f7a2c8e4b6d3
Revises: e3f5a9c7b2d1

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f7a2c8e4b6d3"
down_revision: Union[str, None] = "e3f5a9c7b2d1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("workout_details", sa.Column("garmin_training_load", sa.Numeric(precision=10, scale=3), nullable=True))
    op.add_column("workout_details", sa.Column("aerobic_training_effect", sa.Numeric(precision=5, scale=2), nullable=True))
    op.add_column("workout_details", sa.Column("anaerobic_training_effect", sa.Numeric(precision=5, scale=2), nullable=True))


def downgrade() -> None:
    op.drop_column("workout_details", "anaerobic_training_effect")
    op.drop_column("workout_details", "aerobic_training_effect")
    op.drop_column("workout_details", "garmin_training_load")
