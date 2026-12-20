"""DataForSEO login entered on the Settings page. Same approach as the other Search Lab apps.

Stored only in the local SQLite file under ./data (git ignores it). The password is never sent back to the browser.
A login saved here wins over DATAFORSEO_LOGIN / DATAFORSEO_PASSWORD in .env, which stay as an optional fallback.
"""
from __future__ import annotations

from pydantic import BaseModel, Field

from .config import Settings
from .dataforseo import DataForSEOClient, DataForSEOError
from .db import Database

EP_USER = "appendix/user_data"


class CredentialStore:
    LOGIN, PASSWORD = "dfs_login", "dfs_password"

    def __init__(self, settings: Settings, db: Database):
        self.s, self.db = settings, db

    def auth(self) -> tuple[str, str]:
        login, pw = self.db.meta_get(self.LOGIN), self.db.meta_get(self.PASSWORD)
        if login and pw:
            return login, pw
        return self.s.dataforseo_login, self.s.dataforseo_password

    def status(self) -> dict:
        saved = bool(self.db.meta_get(self.LOGIN) and self.db.meta_get(self.PASSWORD))
        env = bool(self.s.dataforseo_login and self.s.dataforseo_password)
        return {"login": self.auth()[0] or "", "password_set": saved or env,
                "source": "app" if saved else "env" if env else "none", "mock": self.s.dataforseo_mock}

    def save(self, login: str, password: str | None) -> None:
        self.db.meta_set(self.LOGIN, login.strip())
        if password:
            self.db.meta_set(self.PASSWORD, password)

    def clear(self) -> None:
        self.db.meta_delete(self.LOGIN)
        self.db.meta_delete(self.PASSWORD)


class CredentialsIn(BaseModel):
    login: str = Field(min_length=3, max_length=200)
    # Empty = keep the saved password (the page never receives it back).
    password: str = Field(default="", max_length=200)


class TestIn(BaseModel):
    login: str = Field(default="", max_length=200)
    password: str = Field(default="", max_length=200)


async def test_connection(client: DataForSEOClient, creds: CredentialStore, body: TestIn) -> dict:
    """Free call (user data) with the typed login, or the saved one when the boxes are empty."""
    saved_login, saved_pw = creds.auth()
    login = body.login.strip() or saved_login
    password = body.password or (saved_pw if login == saved_login else "")
    if not client.mock and not (login and password):
        raise DataForSEOError("Enter your API login and API password first.", 400)
    res = await client.call(EP_USER, None, method="GET", ttl_days=0, auth=(login, password))
    info = (res["result"] or [{}])[0] or {}
    money = info.get("money") or {}
    return {"ok": True, "login": info.get("login") or login, "balance_usd": money.get("balance"), "mock": client.mock}
