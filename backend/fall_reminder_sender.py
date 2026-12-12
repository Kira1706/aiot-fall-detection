"""Gửi email nhắc sự cố bằng SMTP đã cấu hình cho FallGuard."""

import os
import smtplib
import ssl
from datetime import timedelta, timezone
from email.message import EmailMessage
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")
VN_TZ = timezone(timedelta(hours=7))


def send_reminder_email(recipient: str, event: dict) -> None:
    """Gửi thư nhắc có cấp độ; không ghi token, email hoặc mật khẩu vào log."""
    if os.getenv("ACCOUNT_MAIL_MODE", "").lower() != "smtp":
        raise RuntimeError("ReminderRequiresSMTP")

    url = os.getenv("PUBLIC_DASHBOARD_URL", "http://localhost:8000/dashboard")
    if not (
        url.startswith("https://")
        or url.startswith("http://localhost:")
        or url.startswith("http://127.0.0.1:")
    ):
        raise RuntimeError("InvalidDashboardURL")

    stage = int(event["stage"])
    device_id = str(event["device_id"])
    occurred = event["event_time"]
    if occurred.tzinfo is None:
        occurred = occurred.replace(tzinfo=timezone.utc)
    when = occurred.astimezone(VN_TZ).strftime("%H:%M %d/%m/%Y")
    confidence = event.get("confidence")
    confidence_text = f"{float(confidence) * 100:.1f}%" if confidence is not None else "Không rõ"
    demo = event.get("model_version") == "demo_admin"
    prefix = "[DEMO] " if demo else ""
    escalation = stage == 3

    message = EmailMessage()
    message["From"] = os.environ["SMTP_FROM"]
    message["To"] = recipient
    message["Subject"] = (
        f"{prefix}[FallGuard] "
        + ("KHẨN - CHƯA CÓ NGƯỜI TIẾP NHẬN" if escalation else f"Nhắc lần {stage}")
        + f" - {device_id}"
    )
    message.set_content(
        f"{prefix}FallGuard tiếp tục ghi nhận sự cố té ngã CHƯA được caregiver tiếp nhận.\n\n"
        f"Thiết bị: {device_id}\n"
        f"Thời điểm phát hiện (giờ Việt Nam): {when}\n"
        f"Độ tin cậy AI: {confidence_text}\n"
        f"Đây là email NHẮC LẦN {stage} (tối đa 3 lần).\n\n"
        "Vui lòng kiểm tra trực tiếp tình trạng người thân càng sớm càng tốt.\n"
        "Mở FallGuard và chọn 'Đã tiếp nhận' để dừng các email nhắc tiếp theo:\n"
        f"{url}\n\n"
        "Chỉ tắt chuông hoặc xem email không được tính là đã tiếp nhận.\n"
        "Email không bảo đảm người nhận đã đọc hay người thân đã an toàn.\n"
    )

    host = os.environ["SMTP_HOST"]
    port = int(os.getenv("SMTP_PORT", "587"))
    username = os.environ["SMTP_USER"]
    password = os.environ["SMTP_PASSWORD"]
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=15, context=ssl.create_default_context()) as smtp:
            smtp.login(username, password)
            smtp.send_message(message)
    else:
        with smtplib.SMTP(host, port, timeout=15) as smtp:
            smtp.ehlo()
            smtp.starttls(context=ssl.create_default_context())
            smtp.ehlo()
            smtp.login(username, password)
            smtp.send_message(message)
