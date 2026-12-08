"""Track workflow progress independently of completed image inference."""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("screenings", sa.Column("workflow_status", sa.String(30), nullable=False, server_default="queued"))
    op.create_index("ix_screenings_workflow_status", "screenings", ["workflow_status"])
    # Existing terminal records must not be re-inferred by a schema migration.
    op.execute("UPDATE screenings SET workflow_status = CASE WHEN review_status = 'reviewed' THEN 'completed' ELSE 'awaiting_review' END WHERE status NOT IN ('queued', 'processing')")


def downgrade():
    op.drop_index("ix_screenings_workflow_status", table_name="screenings")
    op.drop_column("screenings", "workflow_status")
