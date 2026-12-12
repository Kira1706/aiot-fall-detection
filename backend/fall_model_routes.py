"""Phân phối mô hình Random Forest v1 cho Edge trong môi trường demo LAN."""
import hashlib
import json
from pathlib import Path
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response

router = APIRouter(prefix="/api/models/fall", tags=["Fall Random Forest"])
ROOT = Path(__file__).resolve().parent / "model_artifacts"
MODEL = ROOT / "fall_rf_v1.bin"
MANIFEST = ROOT / "fall_rf_v1.manifest.json"


def verify_artifacts():
    """Kiểm tra cặp file trước khi phân phối; không chạy inference."""
    try:
        raw = MANIFEST.read_bytes()
        meta = json.loads(raw)
        if (meta['format'] != 'FALLRF-v1' or meta['version'] != 1
                or meta['model_filename'] != MODEL.name
                or MODEL.stat().st_size != meta['model_bytes']):
            raise ValueError('Metadata không khớp')
        digest = hashlib.sha256()
        with MODEL.open('rb') as stream:
            for chunk in iter(lambda: stream.read(65536), b''):
                digest.update(chunk)
        if digest.hexdigest() != meta['model_sha256']:
            raise ValueError('SHA-256 không khớp')
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(503, 'Gói mô hình chưa sẵn sàng hoặc không hợp lệ.') from exc
    return raw, meta


@router.get('/latest')
def latest():
    """Trả nguyên nội dung JSON của manifest v1."""
    raw, _ = verify_artifacts()
    return Response(content=raw, media_type='application/json', headers={'Cache-Control': 'no-store'})


@router.get('/v1/download')
def download():
    """Trả file nhị phân để ESP32 tự lưu và kiểm tra checksum."""
    _, meta = verify_artifacts()
    return FileResponse(MODEL, media_type='application/octet-stream', filename=MODEL.name,
                        headers={'Cache-Control': 'no-store', 'X-Model-SHA256': meta['model_sha256']})
