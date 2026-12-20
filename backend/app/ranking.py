"""Turning DataForSEO answers into per-URL rows: the keywords a page ranks for, the top one, and its live rank."""
from __future__ import annotations

from .urls import match_key

RULES = ("volume", "position", "traffic")
RULE_LABEL = {"volume": "highest volume", "position": "best position", "traffic": "most est. traffic"}


def _get(d, *path):
    for k in path:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def parse_ranked(result: list) -> dict:
    """Flatten a Ranked Keywords answer: {"keywords": [...], "total_count": int, "snapshot": "YYYY-MM-DD" | None}.

    One row per keyword (if a keyword shows up twice, the better position is kept).
    """
    rows: dict[str, dict] = {}
    total = 0
    snapshot: str | None = None
    for res in result or []:
        res = res or {}
        total = max(total, int(res.get("total_count") or 0))
        for it in res.get("items") or []:
            kd = it.get("keyword_data") or {}
            kw = (kd.get("keyword") or "").strip()
            if not kw:
                continue
            rse = it.get("ranked_serp_element") or {}
            si = rse.get("serp_item") or {}
            pos = _num(si.get("rank_group")) or _num(si.get("rank_absolute"))
            features = _get(kd, "serp_info", "serp_item_types") or rse.get("serp_item_types") or []
            row = {
                "keyword": kw,
                "position": int(pos) if pos else None,
                "volume": _num(_get(kd, "keyword_info", "search_volume")),
                "traffic": round(si["etv"], 1) if _num(si.get("etv")) is not None else None,
                "cpc": _num(_get(kd, "keyword_info", "cpc")),
                "intent": _get(kd, "search_intent_info", "main_intent"),
                "url": si.get("url"),
                "features": [f for f in features if isinstance(f, str) and f != "organic"][:6],
            }
            upd = rse.get("last_updated_time") or _get(kd, "serp_info", "last_updated_time") \
                or _get(kd, "keyword_info", "last_updated_time")
            if isinstance(upd, str) and upd[:10] > (snapshot or ""):
                snapshot = upd[:10]
            k = kw.lower()
            old = rows.get(k)
            if old is None or (row["position"] or 999) < (old["position"] or 999):
                rows[k] = row
    kws = list(rows.values())
    return {"keywords": kws, "total_count": max(total, len(kws)), "snapshot": snapshot}


def sort_key(rule: str):
    """Sort keywords so the first one is the top keyword for `rule`. Ties fall back to the other measures."""
    def pos(r):
        return r["position"] or 10_000

    def vol(r):
        return -(r["volume"] or 0)

    def trf(r):
        return -(r["traffic"] or 0)

    if rule == "position":
        return lambda r: (pos(r), vol(r), r["keyword"])
    if rule == "traffic":
        return lambda r: (trf(r), pos(r), vol(r), r["keyword"])
    return lambda r: (vol(r), pos(r), r["keyword"])


def rank_keywords(keywords: list[dict], rule: str) -> list[dict]:
    return sorted(keywords, key=sort_key(rule))


def find_live_rank(result: list, url: str) -> dict:
    """Where `url` sits in a live organic SERP answer.

    {"rank": int | None, "other_url": str | None, "other_rank": int | None, "checked_depth": int}
    `other_*` is the best-placed different page from the same site, when the page itself isn't found.
    """
    want = match_key(url)
    host = want.split("/", 1)[0]
    best_other: tuple[int, str] | None = None
    depth = 0
    for res in result or []:
        for it in (res or {}).get("items") or []:
            if it.get("type") != "organic":
                continue
            rank = _num(it.get("rank_group"))
            if rank is None:
                continue
            depth = max(depth, int(rank))
            u = it.get("url") or ""
            k = match_key(u)
            if k == want:
                return {"rank": int(rank), "other_url": None, "other_rank": None, "checked_depth": depth}
            if k.split("/", 1)[0] == host and (best_other is None or rank < best_other[0]):
                best_other = (int(rank), u)
    return {"rank": None, "other_url": best_other[1] if best_other else None,
            "other_rank": best_other[0] if best_other else None, "checked_depth": depth}
