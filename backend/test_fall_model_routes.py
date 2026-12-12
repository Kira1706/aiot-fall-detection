"""Kiểm thử router độc lập, không truy cập PostgreSQL thật."""
import hashlib
from unittest.mock import patch
from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient
import fall_model_routes as routes

app = FastAPI()
app.include_router(routes.router)
client = TestClient(app)
r = client.get('/api/models/fall/latest')
assert r.status_code == 200 and r.content == routes.MANIFEST.read_bytes()
meta = r.json()
r = client.get('/api/models/fall/v1/download')
assert r.status_code == 200 and r.headers['content-type'] == 'application/octet-stream'
assert len(r.content) == meta['model_bytes']
assert hashlib.sha256(r.content).hexdigest() == meta['model_sha256']
with patch.object(routes, 'MODEL', Path('missing-model.bin')):
    assert client.get('/api/models/fall/latest').status_code == 503
    assert client.get('/api/models/fall/v1/download').status_code == 503
print('FALL RF DISTRIBUTION TEST: PASS')
