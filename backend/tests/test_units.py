import pytest

from app import mock
from app.batch import estimate
from app.config import Settings
from app.ranking import find_live_rank, parse_ranked, rank_keywords
from app.urls import InvalidURL, clean_url, labs_target, match_key, prepare


@pytest.mark.parametrize("raw,want", [
    ("example.com/a/", "https://example.com/a/"),
    ("  https://Example.COM/Path?x=1#frag ", "https://example.com/Path?x=1"),
    ("http://www.example.com", "http://www.example.com/"),
    ('"https://example.com.au/blog/post"', "https://example.com.au/blog/post"),
])
def test_clean_url(raw, want):
    assert clean_url(raw) == want


@pytest.mark.parametrize("raw", ["not a url", "ftp://example.com/x", "https://localhost/", "https:///nohost",
                                 "javascript:alert(1)", "https://user:pw@example.com/"])
def test_clean_url_rejects(raw):
    with pytest.raises(InvalidURL):
        clean_url(raw)


def test_match_key_ignores_protocol_www_and_slash():
    assert match_key("http://www.example.com/a/") == match_key("https://example.com/a")
    assert match_key("https://example.com/a?x=1") != match_key("https://example.com/a")


def test_labs_target_forces_https():
    assert labs_target("http://example.com/a") == "https://example.com/a"


def test_prepare_dedupes_and_flags_invalid():
    entries, dupes = prepare(["example.com/a", "https://www.example.com/a/", "", "bad url", "example.com/b"], 10)
    assert dupes == 1
    assert [e.get("url") for e in entries] == ["https://example.com/a", None, "https://example.com/b"]
    assert entries[1]["error"] == "Contains spaces"


def test_prepare_limit():
    with pytest.raises(ValueError):
        prepare([f"example.com/{i}" for i in range(4)], 3)


def _item(kw, pos, vol, etv):
    return {"keyword_data": {"keyword": kw, "keyword_info": {"search_volume": vol},
                             "serp_info": {"serp_item_types": ["organic", "video"]}},
            "ranked_serp_element": {"serp_item": {"rank_group": pos, "etv": etv, "url": "https://e.com/a"},
                                    "last_updated_time": "2026-12-03 10:00:00 +00:00"}}


def test_parse_and_rules():
    res = [{"total_count": 57, "items": [_item("a", 9, 500, 5), _item("b", 2, 500, 40), _item("c", 1, 90, 20),
                                         _item("B", 5, 500, 10), _item("d", 30, 1000, 1)]}]
    p = parse_ranked(res)
    assert p["total_count"] == 57 and p["snapshot"] == "2026-12-03"
    assert len(p["keywords"]) == 4  # "B" merged into "b", best position kept
    assert p["keywords"][1]["features"] == ["video"]
    kws = p["keywords"]
    assert rank_keywords(kws, "volume")[0]["keyword"] == "d"
    assert [k["keyword"] for k in rank_keywords(kws, "volume")[:3]] == ["d", "b", "a"]  # tie on 500 -> better position
    assert rank_keywords(kws, "position")[0]["keyword"] == "c"
    assert rank_keywords(kws, "traffic")[0]["keyword"] == "b"


def test_parse_empty():
    assert parse_ranked([{"total_count": 0, "items": None}]) == {"keywords": [], "total_count": 0, "snapshot": None}
    assert parse_ranked([]) == {"keywords": [], "total_count": 0, "snapshot": None}


def test_find_live_rank():
    items = [{"type": "paid", "rank_group": 1, "url": "https://e.com/a"},
             {"type": "organic", "rank_group": 1, "url": "https://x.com/"},
             {"type": "organic", "rank_group": 2, "url": "https://www.e.com/other"},
             {"type": "organic", "rank_group": 3, "url": "http://e.com/a/"}]
    assert find_live_rank([{"items": items}], "https://e.com/a")["rank"] == 3
    miss = find_live_rank([{"items": items}], "https://e.com/zzz")
    assert miss["rank"] is None and miss["other_rank"] == 2 and miss["other_url"].endswith("/other")


def test_estimate():
    s = Settings(_env_file=None, ranked_keywords_limit=200, price_labs_per_task=0.01, price_labs_per_item=0.0001,
                 price_serp_live_per_page=0.002, serp_depth=100)
    e = estimate(s, 10, True)
    assert e["labs_each_usd"] == 0.03 and e["live_each_usd"] == 0.02 and e["total_usd"] == 0.5
    assert estimate(s, 10, False)["live_usd"] == 0


def test_mock_shapes_parse():
    r = mock.respond("dataforseo_labs/google/ranked_keywords/live",
                     [{"target": "https://example.com/payroll-software/", "limit": 50, "location_code": 2036}])
    p = parse_ranked(r["tasks"][0]["result"])
    assert p["keywords"] or p["total_count"] == 0
