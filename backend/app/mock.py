"""Offline mock of the DataForSEO endpoints this app uses (DATAFORSEO_MOCK=true).

Same envelope and item shapes as the real API, with deterministic made-up numbers, so the UI and the parsing code
can be tried without credentials or cost. About one URL in six comes back with no keywords, and a URL whose path
contains "error-test" returns a task error, so those states can be seen too.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date
from urllib.parse import urlsplit

MARKETS = [
    (2036, "Australia", "AU", [("en", "English")]),
    (2124, "Canada", "CA", [("en", "English"), ("fr", "French")]),
    (2356, "India", "IN", [("en", "English"), ("hi", "Hindi")]),
    (2554, "New Zealand", "NZ", [("en", "English")]),
    (2702, "Singapore", "SG", [("en", "English"), ("zh_CN", "Chinese (Simplified)")]),
    (2826, "United Kingdom", "GB", [("en", "English")]),
    (2840, "United States", "US", [("en", "English"), ("es", "Spanish")]),
]
MODS = ["software", "app", "best", "free", "online", "template", "examples", "pricing", "reviews", "guide",
        "how to", "australia", "for small business", "tool", "demo", "vs", "checklist", "near me"]
FEATURES = ["people_also_ask", "video", "featured_snippet", "images", "ai_overview", "related_searches",
            "local_pack", "top_stories"]
STOP = {"the", "and", "for", "a", "of", "to", "in", "www", "com", "au", "html", "php", "blog", "en", "us"}


def _h(s: str) -> int:
    return int(hashlib.md5(s.encode()).hexdigest(), 16)


def _ok(result: list, cost: float) -> dict:
    return {"version": "0.1.mock", "status_code": 20000, "status_message": "Ok.", "cost": cost, "tasks_count": 1,
            "tasks_error": 0, "tasks": [{"status_code": 20000, "status_message": "Ok.", "cost": cost,
                                         "result_count": len(result), "result": result}]}


def _task_error(code: int, msg: str) -> dict:
    return {"version": "0.1.mock", "status_code": 20000, "status_message": "Ok.", "cost": 0, "tasks_count": 1,
            "tasks_error": 1, "tasks": [{"status_code": code, "status_message": msg, "cost": 0, "result": None}]}


def _words(url: str) -> tuple[str, list[str]]:
    p = urlsplit(url)
    brand = (p.hostname or "site").removeprefix("www.").split(".")[0].replace("-", " ")
    words = [w for w in re.split(r"[^a-z0-9]+", p.path.lower()) if w and w not in STOP and not w.isdigit()]
    return brand, words or ["home"]


def _keywords(url: str) -> list[str]:
    brand, words = _words(url)
    core = " ".join(words[-3:])
    head = " ".join(words[-2:]) if len(words) > 1 else words[0]
    kws = [core, f"{brand} {head}", head, f"{head} software", f"best {head}", f"{head} template",
           f"what is {head}", f"{brand} {core} review", f"{head} examples", f"free {head}"]
    seed = _h(url)
    for i in range(seed % 20):
        kws.append(f"{head} {MODS[(seed >> i) % len(MODS)]}" if i % 2 else f"{MODS[(seed >> (i + 3)) % len(MODS)]} {core}")
    out, seen = [], set()
    for k in kws:
        k = re.sub(r"\s+", " ", k).strip()
        if k and k not in seen:
            seen.add(k)
            out.append(k)
    return out


def _ranked(target: str, limit: int) -> list[dict]:
    if _h(target + "none") % 6 == 0:
        return []
    month = date.today().replace(day=1).isoformat()
    items = []
    for kw in _keywords(target):
        h = _h(kw + target)
        vol = [10, 20, 30, 50, 70, 90, 110, 140, 170, 210, 260, 320, 390, 480, 590, 720, 880, 1000, 1300,
               1600, 1900, 2400, 2900, 3600, 4400, 5400, 6600, 8100, 9900, 12100][h % 30]
        pos = 1 + (h >> 8) % 60
        ctr = {1: .28, 2: .15, 3: .1, 4: .07, 5: .05, 6: .04, 7: .03, 8: .025, 9: .02, 10: .018}.get(pos, .005 if pos < 21 else .001)
        feats = ["organic"] + [FEATURES[(h >> (12 + j)) % len(FEATURES)] for j in range((h >> 20) % 3)]
        items.append({
            "se_type": "google",
            "keyword_data": {
                "keyword": kw,
                "keyword_info": {"search_volume": vol, "cpc": round(((h >> 4) % 900) / 100, 2),
                                 "last_updated_time": f"{month} 08:00:00 +00:00"},
                "serp_info": {"serp_item_types": sorted(set(feats)), "last_updated_time": f"{month} 08:00:00 +00:00"},
                "search_intent_info": {"main_intent": ["informational", "commercial", "transactional"][h % 3]},
            },
            "ranked_serp_element": {
                "serp_item": {"type": "organic", "rank_group": pos, "rank_absolute": pos + (h % 3),
                              "url": target, "etv": round(vol * ctr, 1)},
                "last_updated_time": f"{month} 08:00:00 +00:00",
            },
        })
    items.sort(key=lambda it: -it["keyword_data"]["keyword_info"]["search_volume"])
    return items[:limit]


def _serp(keyword: str, location_code: int, depth: int, url_hint: str | None) -> list[dict]:
    """A fake top-`depth` SERP. The page we expect usually shows up near its Labs position."""
    items = []
    for rank in range(1, depth + 1):
        items.append({"type": "organic", "rank_group": rank, "rank_absolute": rank + 1,
                      "url": f"https://example{(_h(keyword) + rank) % 997}.com/{rank}", "domain": "example.com"})
    return [{"keyword": keyword, "location_code": location_code, "items_count": len(items), "items": items,
             "check_url": "https://www.google.com/search?q=" + keyword.replace(" ", "+")}]


# The ranked-keywords mock remembers which page ranks for which keyword, so the SERP mock can place it.
_PAGE_FOR_KEYWORD: dict[tuple[str, int], tuple[str, int]] = {}


def respond(endpoint: str, body: list | None) -> dict:
    t = (body or [{}])[0] or {}
    if endpoint == "appendix/user_data":
        return _ok([{"login": "sample@example.com", "money": {"balance": 48.2}}], 0)
    if endpoint == "dataforseo_labs/locations_and_languages":
        return _ok([{"location_code": c, "location_name": n, "country_iso_code": iso, "location_type": "Country",
                     "available_languages": [{"available_sources": ["google", "bing"], "language_name": ln,
                                              "language_code": lc, "keywords": 1_000_000, "serps": 100_000}
                                             for lc, ln in langs]} for c, n, iso, langs in MARKETS], 0)
    if endpoint == "dataforseo_labs/google/ranked_keywords/live":
        target = t.get("target", "")
        if "error-test" in target:
            return _task_error(40501, "Invalid Field: 'target'.")
        items = _ranked(target, int(t.get("limit") or 100))
        for it in items:
            kw = it["keyword_data"]["keyword"]
            _PAGE_FOR_KEYWORD[(kw, t.get("location_code"))] = (target, it["ranked_serp_element"]["serp_item"]["rank_group"])
        total = len(items) + (_h(target) % 5) * (len(items) > 0) * 7
        return _ok([{"target": target, "location_code": t.get("location_code"), "language_code": t.get("language_code"),
                     "total_count": total, "items_count": len(items), "items": items}],
                   round(0.01 + 0.0001 * len(items), 5))
    if endpoint == "serp/google/organic/live/advanced":
        kw, loc, depth = t.get("keyword", ""), t.get("location_code"), int(t.get("depth") or 100)
        result = _serp(kw, loc, depth, None)
        page = _PAGE_FOR_KEYWORD.get((kw, loc))
        if page:
            url, labs_pos = page
            h = _h(kw + "live")
            if h % 9 != 0:  # one in nine has dropped out of the top `depth`
                live = max(1, min(depth, labs_pos + [0, 0, 0, 1, -1, 2, -2, -3, 4, 6][h % 10]))
                result[0]["items"][live - 1]["url"] = url
        return _ok(result, round(0.002 * max(1, depth // 10), 4))
    raise ValueError(f"mock: no sample for {endpoint}")
