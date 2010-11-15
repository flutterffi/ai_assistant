"""pytest 全局夹具：使用独立的临时数据库，避免污染开发数据。"""
import os
import tempfile

import pytest

# 在导入应用之前设置测试数据库路径
_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp_db.close()
os.environ["DB_PATH"] = _tmp_db.name

from fastapi.testclient import TestClient  # noqa: E402

from app.db import init_db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def setup_db():
    init_db()
    yield
    os.unlink(_tmp_db.name)


@pytest.fixture()
def client():
    return TestClient(app)
