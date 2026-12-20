"""Cleaning, validating and matching page URLs."""
from __future__ import annotations

import re
from urllib.parse import urlsplit, urlunsplit

_HOST = re.compile(r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$|^xn--[a-z0-9.-]+$")


class InvalidURL(ValueError):
    pass


def clean_url(raw: str) -> str:
    """A tidy absolute https/http URL, or InvalidURL with a short reason a person can act on."""
    u = (raw or "").strip().strip("\"'<>").strip()
    if not u:
        raise InvalidURL("Empty line")
    if re.search(r"\s", u):
        raise InvalidURL("Contains spaces")
    if u.startswith("//"):
        u = "https:" + u
    elif not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", u):
        u = "https://" + u
    try:
        p = urlsplit(u)
    except ValueError as e:
        raise InvalidURL("Not a valid URL") from e
    if p.scheme.lower() not in ("http", "https"):
        raise InvalidURL(f"Only http and https pages can be checked, not {p.scheme}:")
    host = (p.hostname or "").lower().rstrip(".")
    if not host or not _HOST.match(host):
        raise InvalidURL("No valid domain name")
    if p.username or p.password:
        raise InvalidURL("Contains a login")
    netloc = host + (f":{p.port}" if p.port and p.port not in (80, 443) else "")
    return urlunsplit((p.scheme.lower(), netloc, p.path or "/", p.query, ""))


def match_key(url: str) -> str:
    """Compare two URLs for 'is this the same page': ignores protocol, www., a trailing slash and the fragment."""
    try:
        p = urlsplit(url.strip() if "://" in url else "https://" + url.strip())
    except ValueError:
        return url.strip().lower()
    host = (p.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = (p.path or "/").rstrip("/") or "/"
    return host + path + (("?" + p.query) if p.query else "")


def labs_target(url: str) -> str:
    """Labs treats a target as a single page only when it starts with https:// (or www.)."""
    if url.startswith("http://"):
        url = "https://" + url[len("http://"):]
    return url


def host_of(url: str) -> str:
    h = (urlsplit(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def prepare(lines: list[str], max_urls: int) -> tuple[list[dict], int]:
    """Clean and de-duplicate input lines. Returns (entries, duplicates_removed).

    Each entry is {"input", "url"} for a usable URL or {"input", "error"} for one that isn't. Blank lines are dropped.
    Raises ValueError if more than `max_urls` usable URLs remain.
    """
    out: list[dict] = []
    seen: set[str] = set()
    dupes = 0
    for raw in lines:
        if not (raw or "").strip():
            continue
        try:
            url = clean_url(raw)
        except InvalidURL as e:
            out.append({"input": raw.strip(), "error": str(e)})
            continue
        k = match_key(url)
        if k in seen:
            dupes += 1
            continue
        seen.add(k)
        out.append({"input": raw.strip(), "url": url})
    n = sum(1 for e in out if "url" in e)
    if n > max_urls:
        raise ValueError(f"{n} URLs is more than the {max_urls} per batch limit. Split the list into smaller batches.")
    return out, dupes
