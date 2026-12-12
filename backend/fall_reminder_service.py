"""Lập lịch nhắc email, kiểm tra trạng thái sự cố và xử lý gửi lại khi lỗi SMTP."""

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from models import Account, AccountDevice, AlertNotification, FallEvent
from fall_email_models import FallEmailDelivery
from incident_models import FallIncidentResolution
from fall_reminder_models import FallEmailReminder
from fall_reminder_sender import send_reminder_email

load_dotenv(Path(__file__).resolve().parent / ".env")
MAX_ATTEMPTS = 5


def utc_now() -> datetime:
    """Trả về thời điểm UTC có thông tin múi giờ."""
    return datetime.now(timezone.utc)


def enabled() -> bool:
    """Chỉ bật nhắc email khi có cấu hình rõ ràng."""
    return os.getenv("FALL_REMINDER_ENABLED", "false").lower() == "true"


def schedule_seconds() -> tuple[int, ...]:
    """Đọc tối đa ba mốc nhắc; chế độ giây chỉ được dùng khi phát triển."""
    if os.getenv("FALL_REMINDER_SECONDS"):
        if os.getenv("APP_ENV", "development").lower() not in ("development", "test"):
            raise ValueError("FALL_REMINDER_SECONDS chỉ được dùng trong development/test")
        raw = os.environ["FALL_REMINDER_SECONDS"]
        multiplier = 1
    else:
        raw = os.getenv("FALL_REMINDER_MINUTES", "2,5,10")
        multiplier = 60
    try:
        values = tuple(int(x.strip()) * multiplier for x in raw.split(","))
        max_count = int(os.getenv("FALL_REMINDER_MAX_COUNT", "3"))
    except ValueError as exc:
        raise ValueError("Lịch nhắc phải là các số nguyên hợp lệ") from exc
    if not (1 <= max_count <= 3) or not (1 <= len(values) <= 3):
        raise ValueError("Cho phép từ 1 đến 3 mốc nhắc")
    if len(set(values)) != len(values) or list(values) != sorted(values):
        raise ValueError("Các mốc nhắc phải tăng dần và không trùng")
    if any(x < 10 or x > 86400 for x in values):
        raise ValueError("Mỗi mốc phải trong khoảng từ 10 giây đến 24 giờ")
    if multiplier == 60 and any(x < 60 for x in values):
        raise ValueError("Lịch nhắc phút phải từ 1 phút trở lên")
    return values[:max_count]


def enqueue_reminders(db: Session, notices: list[AlertNotification], created_at: datetime) -> int:
    """Thêm lịch nhắc cùng giao dịch tạo FallEvent, không nhân đôi khi gọi lại."""
    if not enabled():
        return 0
    schedule = schedule_seconds()
    ids = [n.notification_id for n in notices]
    if not ids:
        return 0
    existing = set(db.execute(
        select(FallEmailReminder.notification_id, FallEmailReminder.stage)
        .where(FallEmailReminder.notification_id.in_(ids))
    ).all())
    existing.update(
        (item.notification_id, item.stage)
        for item in db.new if isinstance(item, FallEmailReminder)
    )
    created = 0
    for notice in notices:
        for stage, delay in enumerate(schedule, 1):
            key = (notice.notification_id, stage)
            if key in existing:
                continue
            due = created_at + timedelta(seconds=delay)
            db.add(FallEmailReminder(
                notification_id=notice.notification_id,
                stage=stage,
                status="pending",
                attempts=0,
                created_at=created_at,
                scheduled_at=due,
                next_attempt_at=due,
            ))
            existing.add(key)
            created += 1
    return created


def claim_one(db: Session) -> int | None:
    """Đặt khóa một email nhắc đến hạn; không gửi dồn các mốc bị bỏ lỡ."""
    now = utc_now()
    due = or_(
        and_(FallEmailReminder.status == "pending", FallEmailReminder.next_attempt_at <= now),
        and_(FallEmailReminder.status == "sending", FallEmailReminder.locked_until <= now),
    )
    query = (select(FallEmailReminder).where(due)
             .order_by(FallEmailReminder.stage.desc(), FallEmailReminder.next_attempt_at,
                       FallEmailReminder.reminder_id).limit(1))
    if db.get_bind().dialect.name == "postgresql":
        query = query.with_for_update(of=FallEmailReminder, skip_locked=True)
    job = db.scalar(query)
    if job is None:
        return None
    # Nếu server ngừng lâu, chỉ gửi mốc lớn nhất đang đến hạn cho caregiver này.
    db.execute(update(FallEmailReminder)
        .where(FallEmailReminder.notification_id == job.notification_id,
               FallEmailReminder.stage < job.stage,
               FallEmailReminder.status == "pending",
               FallEmailReminder.scheduled_at <= now)
        .values(status="skipped", skip_reason="superseded"))
    job.status = "sending"
    job.attempts += 1
    job.locked_until = now + timedelta(minutes=2)
    db.commit()
    return job.reminder_id


def _get_send_context(db: Session, reminder_id: int):
    """Đọc tình trạng email gốc, quyền caregiver và xử lý sự cố ngay trước gửi."""
    row = db.execute(
        select(
            Account.email, Account.email_verified_at,
            FallEvent.device_id, FallEvent.event_time, FallEvent.confidence,
            FallEvent.model_version, FallEmailReminder.stage,
            FallEmailDelivery.status.label("original_status"),
            FallIncidentResolution.status.label("incident_status"),
        )
        .select_from(FallEmailReminder)
        .join(AlertNotification, AlertNotification.notification_id == FallEmailReminder.notification_id)
        .join(FallEvent, FallEvent.event_id == AlertNotification.fall_event_id)
        .join(Account, Account.account_id == AlertNotification.account_id)
        .join(AccountDevice, and_(
            AccountDevice.account_id == AlertNotification.account_id,
            AccountDevice.device_id == FallEvent.device_id,
        ))
        .join(FallEmailDelivery, FallEmailDelivery.notification_id == FallEmailReminder.notification_id)
        .outerjoin(FallIncidentResolution, FallIncidentResolution.fall_event_id == FallEvent.event_id)
        .where(FallEmailReminder.reminder_id == reminder_id)
    ).first()
    if row is None:
        return "skipped", None, "no_access"
    if row.email_verified_at is None:
        return "skipped", None, "unverified"
    if row.incident_status in ("acknowledged", "resolved"):
        return "skipped", None, "acknowledged"
    if row.original_status == "skipped":
        return "skipped", None, "original_skipped"
    if row.original_status in ("pending", "sending"):
        return "defer", None, "waiting_original"
    return "send", (row.email, {
        "stage": row.stage,
        "device_id": row.device_id,
        "event_time": row.event_time,
        "confidence": row.confidence,
        "model_version": row.model_version,
    }), None


def _finish(db: Session, reminder_id: int, outcome: str, reason: str | None = None) -> None:
    """Lưu kết quả gửi; chỉ lưu loại lỗi, tuyệt đối không lưu mật khẩu SMTP."""
    job = db.get(FallEmailReminder, reminder_id)
    if job is None or job.status != "sending":
        return
    job.locked_until = None
    if outcome == "sent":
        job.status = "sent"
        job.sent_at = utc_now()
        job.last_error_type = None
    elif outcome == "skipped":
        job.status = "skipped"
        job.skip_reason = reason
    elif outcome == "defer":
        job.attempts = max(0, job.attempts - 1)
        job.status = "pending"
        job.next_attempt_at = utc_now() + timedelta(seconds=30)
    else:
        job.last_error_type = (reason or "UnknownSMTPError")[:80]
        if job.attempts >= MAX_ATTEMPTS:
            job.status = "failed"
        else:
            job.status = "pending"
            job.next_attempt_at = utc_now() + timedelta(seconds=min(30 * 2 ** (job.attempts - 1), 1800))
    db.commit()


def process_one(session_factory, send=send_reminder_email) -> str | None:
    """Xử lý một email nhắc, tách transaction DB khỏi thao tác SMTP."""
    if not enabled():
        return None
    with session_factory() as db:
        reminder_id = claim_one(db)
    if reminder_id is None:
        return None
    with session_factory() as db:
        result, payload, reason = _get_send_context(db, reminder_id)
    if result != "send":
        with session_factory() as db:
            _finish(db, reminder_id, result, reason)
        return result
    try:
        address, event = payload
        send(address, event)
    except Exception as exc:
        with session_factory() as db:
            _finish(db, reminder_id, "error", type(exc).__name__)
        return "error"
    with session_factory() as db:
        _finish(db, reminder_id, "sent")
    return "sent"
