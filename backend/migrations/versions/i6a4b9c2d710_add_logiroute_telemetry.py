"""Add standalone LogiRoute vehicle telemetry.

Revision ID: i6a4b9c2d710
Revises: h5f2c8a7d630
"""

from alembic import op
import sqlalchemy as sa

revision = "i6a4b9c2d710"
down_revision = "h5f2c8a7d630"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "route_telemetry",
        sa.Column("telemetry_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("appt_id", sa.String(50), sa.ForeignKey("appointments.appt_id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("load_id", sa.String(50), nullable=False, unique=True),
        sa.Column("latitude", sa.Numeric(9, 6), nullable=False),
        sa.Column("longitude", sa.Numeric(9, 6), nullable=False),
        sa.Column("speed_mph", sa.Integer(), nullable=False),
        sa.Column("distance_remaining_miles", sa.Numeric(8, 1), nullable=False),
        sa.Column("traffic_delay_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("weather_delay_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("route_status", sa.String(30), nullable=False),
        sa.Column("current_location", sa.String(150), nullable=False),
        sa.Column("next_waypoint", sa.String(150), nullable=False),
        sa.Column("live_eta", sa.DateTime(), nullable=False),
        sa.Column("last_ping", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("eta_confidence", sa.Numeric(5, 2), nullable=False, server_default="90"),
        sa.Column("signal_source", sa.String(40), nullable=False, server_default="GPS + traffic + weather"),
    )
    op.create_index("ix_route_telemetry_status", "route_telemetry", ["route_status"])
    op.create_index("ix_route_telemetry_live_eta", "route_telemetry", ["live_eta"])


def downgrade() -> None:
    op.drop_index("ix_route_telemetry_live_eta", table_name="route_telemetry")
    op.drop_index("ix_route_telemetry_status", table_name="route_telemetry")
    op.drop_table("route_telemetry")
