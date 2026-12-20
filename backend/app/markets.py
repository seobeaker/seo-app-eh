"""Markets (countries) and languages that DataForSEO Labs covers for Google. Fetched once (free) and kept for 30 days."""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from .dataforseo import DataForSEOClient
from .db import Database, utcnow

EP_LABS_LOCATIONS = "dataforseo_labs/locations_and_languages"
TTL_DAYS = 30


class Markets:
    def __init__(self, db: Database, client: DataForSEOClient):
        self.db = db
        self.client = client

    async def list(self, force: bool = False) -> list[dict]:
        raw = self.db.meta_get("labs_markets")
        ts = self.db.meta_get("labs_markets_fetched_at")
        fresh = raw and ts and utcnow() - datetime.fromisoformat(ts) < timedelta(days=TTL_DAYS)
        if fresh and not force:
            return json.loads(raw)
        res = await self.client.call(EP_LABS_LOCATIONS, method="GET", ttl_days=0)
        out = []
        for loc in res["result"] or []:
            langs = [
                {"code": lang["language_code"], "name": lang["language_name"]}
                for lang in loc.get("available_languages") or []
                if "google" in (lang.get("available_sources") or ["google"]) and lang.get("language_code")
            ]
            if not langs or loc.get("location_type") not in (None, "Country"):
                continue
            out.append({"location_code": loc["location_code"], "name": loc["location_name"],
                        "iso": loc.get("country_iso_code") or "", "languages": langs})
        out.sort(key=lambda m: m["name"])
        if out:
            self.db.meta_set("labs_markets", json.dumps(out))
            self.db.meta_set("labs_markets_fetched_at", utcnow().isoformat())
        return out

    async def find(self, location_code: int, language_code: str) -> tuple[dict, dict] | None:
        for m in await self.list():
            if m["location_code"] == location_code:
                for lang in m["languages"]:
                    if lang["code"] == language_code:
                        return m, lang
        return None
