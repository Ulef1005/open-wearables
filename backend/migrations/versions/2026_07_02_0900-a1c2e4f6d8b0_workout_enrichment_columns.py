"""workout_enrichment_columns

Add intervals.icu enrichment fields to workout_details:
name, description (free text — the R1 illness/injury/race label source),
perceived_exertion (RPE), feel (Garmin 1-5), average_weather_temp, icu_training_load.

Revision ID: a1c2e4f6d8b0
Revises: 9f0940493a9b

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a1c2e4f6d8b0"
down_revision: Union[str, None] = "9f0940493a9b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("workout_details", sa.Column("name", sa.String(length=255), nullable=True))
    op.add_column("workout_details", sa.Column("description", sa.Text(), nullable=True))
    op.add_column("workout_details", sa.Column("perceived_exertion", sa.Numeric(precision=5, scale=2), nullable=True))
    op.add_column("workout_details", sa.Column("feel", sa.Integer(), nullable=True))
    op.add_column("workout_details", sa.Column("average_weather_temp", sa.Numeric(precision=5, scale=2), nullable=True))
    op.add_column("workout_details", sa.Column("icu_training_load", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("workout_details", "icu_training_load")
    op.drop_column("workout_details", "average_weather_temp")
    op.drop_column("workout_details", "feel")
    op.drop_column("workout_details", "perceived_exertion")
    op.drop_column("workout_details", "description")
    op.drop_column("workout_details", "name")
