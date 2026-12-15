import os
import tempfile

# WICHTIG: Env vor dem Import von app.main setzen (Store wird beim Import geöffnet)
os.environ["REISERADAR_DATA_DIR"] = tempfile.mkdtemp(prefix="reiseradar-test-")
os.environ["REISERADAR_AUTO_SCAN"] = "0"
os.environ["REISERADAR_DEMO_MODE"] = "1"
os.environ["REISERADAR_PROVIDERS"] = "demo"
os.environ.pop("REISERADAR_API_TOKEN", None)

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c
