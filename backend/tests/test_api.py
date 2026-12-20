import time

from fastapi.testclient import TestClient

from app.main import create_app

from .conftest import make_settings

URLS = [f"https://example.com/guides/topic-{i}/" for i in range(12)]


def wait(client, bid, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        b = client.get(f"/api/batches/{bid}").json()
        if b["status"] != "running":
            return b
        time.sleep(0.05)
    raise AssertionError("batch did not finish")


def test_health_and_markets(client):
    h = client.get("/api/health").json()
    assert h["mock"] is True and h["max_urls"] == 500
    m = client.get("/api/markets").json()
    au = next(x for x in m if x["iso"] == "AU")
    assert au["location_code"] == 2036 and au["languages"][0]["code"] == "en"


def test_estimate_endpoint(client):
    e = client.post("/api/estimate", json={"urls": 6, "live": True}).json()
    assert e["labs_lookups"] == 6 and e["live_checks"] == 6 and e["total_usd"] > e["labs_usd"]


def test_batch_run_with_live(client):
    body = {"urls": URLS + ["bad url", URLS[0].replace("https://", "http://www.")], "location_code": 2036,
            "language_code": "en", "rule": "volume", "live": True}
    r = client.post("/api/batches", json=body)
    assert r.status_code == 200, r.text
    b = wait(client, r.json()["id"])
    assert b["status"] == "done"
    assert b["progress"]["dupes"] == 1 and b["progress"]["invalid"] == 1
    assert b["progress"]["labs_done"] == 12
    statuses = {row["status"] for row in b["rows"]}
    assert "invalid" in statuses and "ok" in statuses
    ok = [row for row in b["rows"] if row["status"] == "ok"]
    for row in ok:
        assert row["top"] == row["keywords"][0]
        assert row["ranked_count"] >= len(row["keywords"]) > 0
        assert len(row["keywords"]) <= 10
        vols = [k["volume"] for k in row["keywords"]]
        assert vols == sorted(vols, reverse=True)
        assert row["live"]["status"] in ("ok", "not_found")
        if row["live"]["status"] == "ok":
            assert row["live"]["change"] == row["top"]["position"] - row["live"]["rank"]
    for row in b["rows"]:
        if row["status"] == "no_keywords":
            assert row["live"]["status"] == "skipped"
    assert b["cost"] > 0
    # saved: list, reopen, full keyword list, long CSV
    lst = client.get("/api/batches").json()
    assert lst[0]["id"] == b["id"] and lst[0]["ok_count"] == len(ok)
    i = ok[0]["i"]
    kws = client.get(f"/api/batches/{b['id']}/urls/{i}/keywords").json()
    assert len(kws) >= len(ok[0]["keywords"])
    csv = client.get(f"/api/batches/{b['id']}/keywords.csv")
    assert csv.status_code == 200 and "is_top_keyword" in csv.text


def test_rule_position(client):
    r = client.post("/api/batches", json={"urls": URLS[:4], "location_code": 2036, "language_code": "en",
                                          "rule": "position"})
    b = wait(client, r.json()["id"])
    for row in b["rows"]:
        if row["status"] == "ok":
            assert row["top"]["position"] == min(k["position"] for k in row["keywords"])
            assert row["live"] is None


def test_errors_per_url(client):
    r = client.post("/api/batches", json={"urls": ["https://example.com/error-test/", URLS[1]],
                                          "location_code": 2036, "language_code": "en"})
    b = wait(client, r.json()["id"])
    assert b["rows"][0]["status"] == "error" and "40501" in b["rows"][0]["error"]
    assert b["rows"][1]["status"] in ("ok", "no_keywords")
    assert b["status"] == "done"


def test_rejects_bad_input(client):
    assert client.post("/api/batches", json={"urls": ["nope nope"], "location_code": 2036,
                                             "language_code": "en"}).status_code == 422
    assert client.post("/api/batches", json={"urls": URLS, "location_code": 1, "language_code": "en"}).status_code == 422
    many = [f"https://example.com/{i}" for i in range(501)]
    r = client.post("/api/batches", json={"urls": many, "location_code": 2036, "language_code": "en"})
    assert r.status_code == 422 and "500" in r.json()["detail"]


def test_spend_cap_blocks_start(tmp_path):
    s = make_settings(tmp_path, daily_spend_cap_usd=0.05)
    with TestClient(create_app(s)) as c:
        r = c.post("/api/batches", json={"urls": URLS, "location_code": 2036, "language_code": "en", "live": True})
        assert r.status_code == 402 and "limit" in r.json()["detail"].lower()


def test_cancel_and_patch_delete(tmp_path):
    s = make_settings(tmp_path, mock_delay_s=0.05, labs_concurrency=1)
    with TestClient(create_app(s)) as c:
        bid = c.post("/api/batches", json={"urls": URLS, "location_code": 2036, "language_code": "en"}).json()["id"]
        assert c.post(f"/api/batches/{bid}/cancel").status_code == 200
        b = wait(c, bid)
        assert b["status"] == "cancelled"
        assert any(row["status"] == "skipped" for row in b["rows"])
        assert b["resumable"]["labs"] > 0
        # Resume runs only the skipped URLs, in the same entry; finished ones keep their result
        done_before = {row["i"]: row["top"] for row in b["rows"] if row["status"] == "ok"}
        r = c.post(f"/api/batches/{bid}/resume")
        assert r.status_code == 200, r.text
        b2 = wait(c, bid)
        assert b2["status"] == "done" and b2["runs"] == 2
        assert all(row["status"] in ("ok", "no_keywords") for row in b2["rows"])
        assert all(b2["rows"][i]["top"] == top for i, top in done_before.items())
        assert b2["resumable"] == {"labs": 0, "live": 0, "estimate_usd": 0}
        assert c.post(f"/api/batches/{bid}/resume").status_code == 409
        assert c.patch(f"/api/batches/{bid}", json={"label": "Demo pages", "pinned": True}).status_code == 200
        assert c.get(f"/api/batches/{bid}").json()["label"] == "Demo pages"
        assert c.delete(f"/api/batches/{bid}").status_code == 200
        assert c.get(f"/api/batches/{bid}").status_code == 404


def test_settings_save_test_clear(client):
    st = client.get("/api/settings").json()
    assert st == {"login": "", "password_set": False, "source": "none", "mock": True}
    assert client.put("/api/settings", json={"login": "me@example.com"}).status_code == 400  # password needed first time
    st = client.put("/api/settings", json={"login": "me@example.com", "password": "secret123"}).json()
    assert st["source"] == "app" and st["password_set"] and st["login"] == "me@example.com"
    assert "secret123" not in client.get("/api/settings").text
    assert client.get("/api/health").json()["credentials_set"] is True
    # keep the saved password when the box is left empty
    assert client.put("/api/settings", json={"login": "me2@example.com"}).json()["login"] == "me2@example.com"
    t = client.post("/api/settings/test", json={}).json()
    assert t["ok"] and t["balance_usd"] == 48.2
    assert client.delete("/api/settings").json()["source"] == "none"


def test_saved_login_is_used_and_env_is_fallback(tmp_path):
    import httpx

    from app.config import Settings
    from app.creds import CredentialStore
    from app.dataforseo import DataForSEOClient
    from app.db import Database

    seen = []

    def handler(req: httpx.Request):
        seen.append(req.headers.get("authorization"))
        return httpx.Response(200, json={"status_code": 20000, "cost": 0, "tasks": [
            {"status_code": 20000, "result": [{"login": "x", "money": {"balance": 1}}]}]})

    s = Settings(_env_file=None, dataforseo_mock=False, dataforseo_login="env@x.com", dataforseo_password="envpw",
                 database_path=str(tmp_path / "c.db"))
    db = Database(s.database_path)
    creds = CredentialStore(s, db)
    c = DataForSEOClient(s, db, get_auth=creds.auth, http=httpx.AsyncClient(
        base_url="https://api.test/v3", transport=httpx.MockTransport(handler)))
    import asyncio
    asyncio.run(c.call("appendix/user_data", None, method="GET", ttl_days=0))
    creds.save("app@x.com", "apppw")
    asyncio.run(c.call("appendix/user_data", None, method="GET", ttl_days=0))
    assert creds.status()["source"] == "app"
    assert seen[0] == httpx.BasicAuth("env@x.com", "envpw")._auth_header
    assert seen[1] == httpx.BasicAuth("app@x.com", "apppw")._auth_header


def test_no_login_blocks_batch(tmp_path):
    s = make_settings(tmp_path, dataforseo_mock=False)
    with TestClient(create_app(s)) as c:
        r = c.post("/api/batches", json={"urls": URLS[:2], "location_code": 2036, "language_code": "en"})
        assert r.status_code == 400 and "Settings" in r.json()["detail"]
        m = c.get("/api/markets")
        assert m.status_code == 400 and "Settings" in m.json()["detail"]


def test_500_urls_with_live_and_incremental_polling(tmp_path):
    s = make_settings(tmp_path, mock_delay_s=0.001)
    urls = [f"https://example.com/section-{i // 50}/page-{i}/" for i in range(500)]
    with TestClient(create_app(s)) as c:
        b = c.post("/api/batches", json={"urls": urls, "location_code": 2036, "language_code": "en", "live": True}).json()
        assert len(b["rows"]) == 500
        version, rows = b["version"], {r["i"]: r for r in b["rows"]}
        end = time.time() + 60
        while time.time() < end:
            p = c.get(f"/api/batches/{b['id']}", params={"since": version}).json()
            if p["partial"]:
                assert all(r["v"] > version for r in p["rows"])
                rows.update({r["i"]: r for r in p["rows"]})
                version = p["version"]
            if p["status"] != "running":
                break
            time.sleep(0.05)
        final = c.get(f"/api/batches/{b['id']}").json()
        assert final["status"] == "done" and final["progress"]["labs_done"] == 500
        assert final["progress"]["live_done"] == final["progress"]["live_total"] > 0
        # rows merged from the incremental polls match the final state
        p = c.get(f"/api/batches/{b['id']}", params={"since": version}).json()
        rows.update({r["i"]: r for r in p.get("rows", []) if p.get("partial")})
        assert {i: r["status"] for i, r in rows.items()} == {r["i"]: r["status"] for r in final["rows"]}


def test_interrupted_run_keeps_progress_and_resumes(tmp_path):
    from app import batch as batch_mod
    from app.db import Database

    batch_mod.CHECKPOINT_S = 0.05
    s = make_settings(tmp_path, mock_delay_s=0.05, labs_concurrency=1)
    with TestClient(create_app(s)) as c:
        bid = c.post("/api/batches", json={"urls": URLS, "location_code": 2036, "language_code": "en"}).json()["id"]
        time.sleep(0.4)
        db = c.app.state.db
        saved = db.batch_result(bid)
        assert saved and db.batch_row(bid)["status"] == "running"
        assert any(r["status"] != "pending" for r in saved["rows"])
        c.post(f"/api/batches/{bid}/cancel")
        wait(c, bid)
    # Simulate the app being stopped mid-run: mark it running again, reopen the database.
    db = Database(s.database_path)
    db.update_batch(bid, status="running")
    db2 = Database(s.database_path)
    assert db2.batch_row(bid)["status"] == "interrupted"
    with TestClient(create_app(s)) as c:
        b = c.get(f"/api/batches/{bid}").json()
        assert b["status"] == "interrupted" and "Resume" in b["stop_reason"]
        assert c.post(f"/api/batches/{bid}/resume").status_code == 200
        b = wait(c, bid)
        assert b["status"] == "done" and b["resumable"]["labs"] == 0
    batch_mod.CHECKPOINT_S = 4.0


def test_spend_limit_in_settings(tmp_path):
    s = make_settings(tmp_path, daily_spend_cap_usd=0.05)
    with TestClient(create_app(s)) as c:
        assert c.get("/api/health").json()["daily_cap_usd"] == 0.05
        body = {"urls": URLS, "location_code": 2036, "language_code": "en"}
        r = c.post("/api/batches", json=body)
        assert r.status_code == 402 and "Settings" in r.json()["detail"]
        assert c.put("/api/settings/cap", json={"daily_cap_usd": 25}).json()["daily_cap_usd"] == 25
        assert c.get("/api/health").json()["daily_cap_usd"] == 25
        assert c.post("/api/batches", json=body).status_code == 200
        assert c.put("/api/settings/cap", json={"daily_cap_usd": -1}).status_code == 422


def test_limit_from_env_is_explained(tmp_path):
    s = make_settings(tmp_path, max_urls_per_batch=200)
    with TestClient(create_app(s)) as c:
        h = c.get("/api/health").json()
        assert h["max_urls"] == 200 and h["max_urls_from_env"] is True
        r = c.post("/api/batches", json={"urls": [f"https://example.com/{i}" for i in range(201)],
                                         "location_code": 2036, "language_code": "en"})
        assert r.status_code == 422 and "MAX_URLS_PER_BATCH" in r.json()["detail"]


def test_default_limit_not_from_env(client):
    assert client.get("/api/health").json()["max_urls_from_env"] is False
