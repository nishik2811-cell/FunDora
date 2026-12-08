"""Agent actions, internal follow-up, model metadata and batch membership."""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("agent_actions", sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("run_id", sa.String(100), nullable=False),
        sa.Column("screening_id", sa.String(32), sa.ForeignKey("screenings.id"), nullable=False),
        sa.Column("actor_user_id", sa.String(32), sa.ForeignKey("users.id")),
        sa.Column("node", sa.String(80), nullable=False), sa.Column("status", sa.String(20), nullable=False),
        sa.Column("input_ref", sa.String(100), nullable=False), sa.Column("output_summary", sa.JSON(), nullable=False),
        sa.Column("model_version", sa.String(200)), sa.Column("preprocess_version", sa.String(100)),
        sa.Column("rule_version", sa.String(100)), sa.Column("error_code", sa.String(80)),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False), sa.Column("duration_ms", sa.Integer()))
    op.create_index("ix_agent_actions_screening_id", "agent_actions", ["screening_id"])
    op.create_index("ix_agent_actions_run_id", "agent_actions", ["run_id"])
    op.create_table("follow_ups", sa.Column("screening_id", sa.String(32), sa.ForeignKey("screenings.id"), primary_key=True),
        sa.Column("review_revision", sa.Integer(), nullable=False), sa.Column("status", sa.String(30), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("model_versions", sa.Column("version", sa.String(200), primary_key=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False), sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("batches", sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("owner_id", sa.String(32), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("batch_items", sa.Column("batch_id", sa.String(32), sa.ForeignKey("batches.id"), primary_key=True),
        sa.Column("index", sa.Integer(), primary_key=True),
        sa.Column("screening_id", sa.String(32), sa.ForeignKey("screenings.id"), nullable=False, unique=True))


def downgrade():
    for table in ("batch_items", "batches", "model_versions", "follow_ups", "agent_actions"):
        op.drop_table(table)
