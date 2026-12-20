"""Thin async DataForSEO v3 client with SQLite caching, spend logging and a daily cap.

Same client as the other Search Lab apps. `ttl_days=0` skips the cache (used for live SERP checks)."""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable

import httpx

from .config import Settings
from .db import Database, cache_key
from . import mock

log = logging.getLogger(__name__)


class DataForSEOError(Exception):
    def __init__(self, message: str, status: int = 502, task_code: int | None = None):
        super().__init__(message)
        self.status = status
        self.task_code = task_code

    @property
    def fatal(self) -> bool:
        """Errors that will hit every other URL too (bad credentials, no money, spend cap)."""
        return self.status in (401, 402) or self.task_code in (40100, 40200, 40201, 40210, 40211)


class SpendCapExceeded(DataForSEOError):
    def __init__(self, message: str):
        super().__init__(message, status=402)


Auth = tuple[str, str]


class DataForSEOClient:
    """`get_auth` returns the (login, password) to use, so a change on the Settings page applies at once."""

    def __init__(self, settings: Settings, db: Database, get_auth: Callable[[], Auth] | None = None,
                 http: httpx.AsyncClient | None = None):
        self.s = settings
        self.db = db
        self.mock = settings.dataforseo_mock
        self.get_auth = get_auth or (lambda: (settings.dataforseo_login, settings.dataforseo_password))
        self._http = http or httpx.AsyncClient(
            base_url=settings.dataforseo_base_url,
            timeout=httpx.Timeout(120.0, connect=15.0),
            headers={"Content-Type": "application/json"},
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    def check_budget(self, estimate: float) -> None:
        spent = self.db.spend_today()
        cap = self.cap()
        if cap > 0 and spent + estimate > cap:
            raise SpendCapExceeded(
                f"That would pass your daily spending limit: spent ${spent:.2f} today, this is estimated at up to "
                f"${estimate:.2f}, the limit is ${cap:.2f}. Raise the limit in Settings, or wait until tomorrow (UTC)."
            )

    def cap(self) -> float:
        """Daily spend cap in USD (0 = none): the one saved in Settings, else DAILY_SPEND_CAP_USD."""
        saved = self.db.meta_get("daily_cap_usd")
        try:
            return float(saved) if saved is not None else self.s.daily_spend_cap_usd
        except ValueError:
            return self.s.daily_spend_cap_usd

    async def _request(self, method: str, endpoint: str, body: Any | None, auth: Auth) -> dict:
        if self.mock:
            if self.s.mock_delay_s > 0:  # so the progress view can be seen working
                await asyncio.sleep(self.s.mock_delay_s * (3 if endpoint.startswith("serp/") else 1))
            return mock.respond(endpoint, body)
        if not (auth[0] and auth[1]):
            raise DataForSEOError("No DataForSEO login saved yet. Add your API login and password in Settings "
                                  "(gear icon on the left).", 400, task_code=40100)
        last_exc: Exception | None = None
        for attempt in range(4):
            try:
                if method == "GET":
                    r = await self._http.get(f"/{endpoint}", auth=auth)
                else:
                    r = await self._http.post(f"/{endpoint}", json=body, auth=auth)
                if r.status_code in (429, 500, 502, 503, 504):
                    raise httpx.HTTPStatusError("retryable", request=r.request, response=r)
                if r.status_code == 401:
                    raise DataForSEOError("DataForSEO rejected the login (401). Check the API login and API password in Settings.", 401)
                if r.status_code >= 400:
                    try:  # DataForSEO usually explains the problem in its normal JSON envelope
                        data = r.json()
                        if isinstance(data, dict) and data.get("status_code"):
                            return data
                    except ValueError:
                        pass
                    raise DataForSEOError(f"DataForSEO HTTP {r.status_code}", r.status_code if r.status_code in (402,) else 502)
                return r.json()
            except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                last_exc = exc
                await asyncio.sleep(1.5 * (2**attempt))
        raise DataForSEOError(f"DataForSEO request failed after retries: {last_exc}")

    async def call(
        self,
        endpoint: str,
        task: dict | None = None,
        *,
        method: str = "POST",
        estimate: float = 0.0,
        ttl_days: int | None = None,
        refresh: bool = False,
        auth: Auth | None = None,
    ) -> dict:
        """Call an endpoint with a single task. Returns {"result": [...], "cost", "cached", "fetched_at"}.

        `result` is tasks[0].result (a list). Raises DataForSEOError on any API-level error.
        """
        body = [task] if task is not None else None
        key = cache_key(endpoint, body)
        ttl = self.s.cache_ttl_days if ttl_days is None else ttl_days
        if not refresh and ttl > 0:
            hit = self.db.cache_get(key, ttl)
            if hit:
                return {**hit["response"], "cost": 0.0, "cached": True, "fetched_at": hit["fetched_at"]}

        if estimate > 0:
            self.check_budget(estimate)

        data = await self._request(method, endpoint, body, auth or self.get_auth())
        cost = float(data.get("cost") or 0)
        self.db.log_call(endpoint, cost)

        if data.get("status_code") != 20000:
            raise DataForSEOError(f"DataForSEO error {data.get('status_code')}: {data.get('status_message')}",
                                  task_code=data.get("status_code"))
        tasks = data.get("tasks") or []
        if not tasks:
            raise DataForSEOError("DataForSEO returned no tasks")
        t = tasks[0]
        if t.get("status_code") != 20000:
            raise DataForSEOError(f"DataForSEO task error {t.get('status_code')}: {t.get('status_message')}", 400,
                                  task_code=t.get("status_code"))

        payload = {"result": t.get("result") or []}
        fetched_at = self.db.cache_put(key, endpoint, body, payload, cost) if ttl > 0 else self.db.now_iso()
        return {**payload, "cost": cost, "cached": False, "fetched_at": fetched_at}
