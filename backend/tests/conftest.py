import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def make_settings(tmp_path, **kw) -> Settings:
    base = dict(dataforseo_mock=True, mock_delay_s=0, database_path=str(tmp_path / "t.db"), daily_spend_cap_usd=0,
                dataforseo_login="", dataforseo_password="")
    base.update(kw)
    return Settings(_env_file=None, **base)


@pytest.fixture
def settings(tmp_path):
    return make_settings(tmp_path)


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as c:
        yield c
