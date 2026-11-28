"""Instant place search."""

import time

from fastapi.testclient import TestClient

from backend import places


def labels(q, **kw):
    return [r["label"] for r in places.search(q, **kw)]


def test_prefix_ranks_big_city_first():
    assert labels("hyd")[0] == "Hyderabad"
    assert labels("mum")[0] == "Mumbai"
    assert labels("del")[0] == "Delhi"


def test_old_names_and_accents():
    assert labels("bangalore")[0] == "Bengaluru"
    assert labels("gurgaon")[0] == "Gurugram"
    assert labels("calcutta")[0] == "Kolkata"
    assert labels("ghaziabad")[0] == "Ghaziabad"


def test_one_typo_is_tolerated():
    assert "Hyderabad" in labels("hyderbad")
    assert "Visakhapatnam" in labels("visakapatnam")


def test_context_has_state_and_country():
    top = places.search("kochi")[0]
    assert top["label"] == "Kochi" and top["context"] == "Kerala, India"


def test_two_word_query_filters_by_state():
    assert labels("aurangabad bihar")[0] == "Aurangabad" and places.search("aurangabad bihar")[0]["context"].startswith("Bihar")


def test_stations_are_searchable_with_live_aqi():
    st = [{"station": "Somajiguda, Hyderabad - TSPCB", "city": "Hyderabad", "state": "Telangana",
           "latitude": 17.417, "longitude": 78.457, "india_aqi": 68}]
    r = places.search("somaj", stations=st)[0]
    assert r["label"] == "Somajiguda" and r["kind"] == "station" and r["india_aqi"] == 68


def test_search_is_fast():
    places.search("warmup")
    t = time.perf_counter()
    for q in ("h", "hy", "hyd", "hyde", "hyder"):
        places.search(q)
    assert (time.perf_counter() - t) / 5 < 0.05  # under 50 ms per keystroke


def test_endpoint():
    import backend.api as api

    body = TestClient(api.app).get("/api/v1/places?q=pune").json()
    assert body["results"][0]["label"] == "Pune"


def test_complete_flag_asks_for_more_on_localities():
    import backend.api as api

    c = TestClient(api.app)
    assert c.get("/api/v1/places?q=hyd").json()["complete"] is True
    assert c.get("/api/v1/places?q=gachibowli").json()["complete"] is False


def test_photon_results_are_tidied(monkeypatch):
    from src.ingestion import photon_geocoder

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"features": [{"properties": {"name": "Gachibowli", "state": "Telangana", "country": "India"},
                                  "geometry": {"coordinates": [78.35196, 17.44362]}}]}

    monkeypatch.setattr(photon_geocoder.requests, "get", lambda *a, **k: R())
    out = photon_geocoder.search("gachibowli", near=(17.38, 78.48))
    assert out == [{"label": "Gachibowli", "context": "Telangana, India", "latitude": 17.4436, "longitude": 78.352, "kind": "locality", "match": 0}]
