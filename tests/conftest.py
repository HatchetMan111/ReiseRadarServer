import os
import tempfile

# WICHTIG: Env vor dem Import von app.main setzen (Store wird beim Import geöffnet)
os.environ["DEALRADAR_DATA_DIR"] = tempfile.mkdtemp(prefix="dealradar-test-")
os.environ["DEALRADAR_AUTO_SCAN"] = "0"
os.environ["DEALRADAR_DEMO_MODE"] = "1"
os.environ["DEALRADAR_PROVIDERS"] = "demo"
os.environ.pop("DEALRADAR_API_TOKEN", None)

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c
