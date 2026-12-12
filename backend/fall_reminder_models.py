"""Bảng lưu lịch nhắc cảnh báo cho từng caregiver và từng lần nhắc."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class FallEmailReminder(Base):
    """Một công việc nhắc email riêng, không phải retry của email đầu tiên."""

    __tablename__ = "fall_email_reminders"
    __table_args__ = (
        UniqueConstraint("notification_id", "stage", name="uq_fall_reminder_notification_stage"),
        CheckConstraint("stage BETWEEN 1 AND 3", name="ck_fall_reminder_stage"),
        CheckConstraint(
            "status IN ('pending', 'sending', 'sent', 'skipped', 'failed')",
            name="ck_fall_reminder_status",
        ),
        Index("ix_fall_reminder_due", "status", "next_attempt_at"),
    )

    reminder_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    notification_id: Mapped[int] = mapped_column(
        ForeignKey("alert_notifications.notification_id", ondelete="CASCADE"), nullable=False
    )
    stage: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_type: Mapped[str | None] = mapped_column(String(80))
    skip_reason: Mapped[str | None] = mapped_column(String(40))
