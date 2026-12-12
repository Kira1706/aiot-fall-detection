"""Schema v11: lưu lịch nhắc email sau FallEvent, không thay bảng v10."""

from alembic import op
import sqlalchemy as sa

revision = "0011_fall_email_reminders"
down_revision = "0010_fall_email_outbox"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Tạo hàng đợi nhắc mới; không tự lên lịch cho FallEvent quá khứ."""
    op.create_table(
        "fall_email_reminders",
        sa.Column("reminder_id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("notification_id", sa.Integer(), sa.ForeignKey("alert_notifications.notification_id", ondelete="CASCADE"), nullable=False),
        sa.Column("stage", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_type", sa.String(80), nullable=True),
        sa.Column("skip_reason", sa.String(40), nullable=True),
        sa.UniqueConstraint("notification_id", "stage", name="uq_fall_reminder_notification_stage"),
        sa.CheckConstraint("stage BETWEEN 1 AND 3", name="ck_fall_reminder_stage"),
        sa.CheckConstraint("status IN ('pending', 'sending', 'sent', 'skipped', 'failed')", name="ck_fall_reminder_status"),
    )
    op.create_index("ix_fall_reminder_due", "fall_email_reminders", ["status", "next_attempt_at"])


def downgrade() -> None:
    """Không cho xóa lịch sử nhắc email bằng downgrade tự động."""
    raise RuntimeError("Không hạ v11 tự động vì sẽ xóa lịch sử nhắc email.")
