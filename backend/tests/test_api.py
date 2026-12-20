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
    assert h["mock"] is True and h["max_urls"] == 200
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
        assert len(row["keywords"]) <= 20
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
    many = [f"https://example.com/{i}" for i in range(201)]
    r = client.post("/api/batches", json={"urls": many, "location_code": 2036, "language_code": "en"})
    assert r.status_code == 422 and "200" in r.json()["detail"]


def test_spend_cap_blocks_start(tmp_path):
    s = make_settings(tmp_path, daily_spend_cap_usd=0.05)
    with TestClient(create_app(s)) as c:
        r = c.post("/api/batches", json={"urls": URLS, "location_code": 2036, "language_code": "en", "live": True})
        assert r.status_code == 402 and "cap" in r.json()["detail"].lower()


def test_cancel_and_patch_delete(tmp_path):
    s = make_settings(tmp_path, mock_delay_s=0.05, labs_concurrency=1)
    with TestClient(create_app(s)) as c:
        bid = c.post("/api/batches", json={"urls": URLS, "location_code": 2036, "language_code": "en"}).json()["id"]
        assert c.post(f"/api/batches/{bid}/cancel").status_code == 200
        b = wait(c, bid)
        assert b["status"] == "cancelled"
        assert any(row["status"] == "skipped" for row in b["rows"])
        assert c.patch(f"/api/batches/{bid}", json={"label": "Demo pages", "pinned": True}).status_code == 200
        assert c.get(f"/api/batches/{bid}").json()["label"] == "Demo pages"
        assert c.delete(f"/api/batches/{bid}").status_code == 200
        assert c.get(f"/api/batches/{bid}").status_code == 404
