"""Initial users, sessions, screenings and immutable review history."""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def id_column():
    return sa.Column("id", sa.String(32), primary_key=True)


def upgrade():
    op.create_table("users", id_column(), sa.Column("username", sa.String(100), nullable=False, unique=True),
                    sa.Column("name", sa.String(100), nullable=False), sa.Column("password_hash", sa.Text(), nullable=False),
                    sa.Column("role", sa.String(20), nullable=False), sa.Column("active", sa.Boolean(), nullable=False))
    op.create_table("sessions", sa.Column("token_hash", sa.String(64), primary_key=True),
                    sa.Column("user_id", sa.String(32), sa.ForeignKey("users.id"), nullable=False),
                    sa.Column("csrf_hash", sa.String(64), nullable=False), sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("patients", id_column(), sa.Column("owner_id", sa.String(32), sa.ForeignKey("users.id"), nullable=False),
                    sa.Column("reference", sa.String(100), nullable=False), sa.UniqueConstraint("owner_id", "reference"))
    op.create_table("screenings", id_column(), sa.Column("owner_id", sa.String(32), sa.ForeignKey("users.id"), nullable=False),
                    sa.Column("patient_id", sa.String(32), sa.ForeignKey("patients.id")),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.Column("status", sa.String(30), nullable=False),
                    sa.Column("revision", sa.Integer(), nullable=False), sa.Column("consent_recorded", sa.Boolean(), nullable=False),
                    sa.Column("review_status", sa.String(20), nullable=False), sa.Column("referral", sa.JSON()),
                    sa.Column("referral_status", sa.String(20), nullable=False))
    op.create_table("images", id_column(), sa.Column("screening_id", sa.String(32), sa.ForeignKey("screenings.id"), nullable=False),
                    sa.Column("eye", sa.String(10), nullable=False), sa.Column("eye_slot", sa.String(10)),
                    sa.Column("status", sa.String(20), nullable=False), sa.Column("error", sa.JSON()),
                    sa.Column("has_cam", sa.Boolean(), nullable=False), sa.UniqueConstraint("screening_id", "eye_slot"))
    op.create_table("predictions", sa.Column("image_id", sa.String(32), sa.ForeignKey("images.id"), primary_key=True),
                    sa.Column("model_version", sa.String(200), nullable=False), sa.Column("analysis", sa.JSON(), nullable=False),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("reviews", id_column(), sa.Column("screening_id", sa.String(32), sa.ForeignKey("screenings.id"), nullable=False),
                    sa.Column("revision", sa.Integer(), nullable=False), sa.Column("reviewer_id", sa.String(32), sa.ForeignKey("users.id"), nullable=False),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.Column("eye_results", sa.JSON(), nullable=False),
                    sa.Column("referral_status", sa.String(20), nullable=False), sa.Column("comment", sa.Text(), nullable=False),
                    sa.UniqueConstraint("screening_id", "revision"))
    op.create_table("audit_events", id_column(), sa.Column("actor_id", sa.String(32), sa.ForeignKey("users.id")),
                    sa.Column("screening_id", sa.String(32), sa.ForeignKey("screenings.id")),
                    sa.Column("action", sa.String(50), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    for table, columns in {"screenings": ["owner_id", "created_at", "status"], "images": ["screening_id"], "reviews": ["screening_id"]}.items():
        for column in columns:
            op.create_index(f"ix_{table}_{column}", table, [column])


def downgrade():
    for table in ("audit_events", "reviews", "predictions", "images", "screenings", "patients", "sessions", "users"):
        op.drop_table(table)
