"""Worker chung xử lý email ban đầu và email nhắc, chỉ cần một tiến trình."""

import argparse
import os
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

from database import SessionLocal  # noqa: E402
from fall_email_service import enabled as original_enabled, process_one as send_original  # noqa: E402
from fall_reminder_service import enabled as reminder_enabled, process_one as send_reminder  # noqa: E402


def run() -> None:
    """Ưu tiên gửi email gốc, sau đó gửi nhắc đến hạn; lỗi không làm dừng worker."""
    parser = argparse.ArgumentParser(description="FallGuard worker gửi email và nhắc tiếp nhận")
    parser.add_argument("--once", action="store_true", help="Xử lý tối đa một email mỗi loại")
    parser.add_argument("--drain", action="store_true", help="Xử lý hết công việc hiện đã đến hạn rồi thoát")
    args = parser.parse_args()
    if not original_enabled():
        raise SystemExit("Cần FALL_EMAIL_ENABLED=true")
    if os.getenv("ACCOUNT_MAIL_MODE", "").lower() != "smtp":
        raise SystemExit("Cần ACCOUNT_MAIL_MODE=smtp")
    print("FallGuard worker email + nhắc đã khởi động. Không hiển thị thông tin bí mật.")
    while True:
        done = False
        for label, func in (("email", send_original), ("reminder", send_reminder)):
            if label == "reminder" and not reminder_enabled():
                continue
            try:
                result = func(SessionLocal)
            except Exception as exc:
                print(f"Lỗi worker {label}: {type(exc).__name__}")
                result = None
            if result is not None:
                print(f"Kết quả {label}: {result}")
                done = True
        if args.once or (args.drain and not done):
            break
        if not done:
            time.sleep(3)


if __name__ == "__main__":
    run()
