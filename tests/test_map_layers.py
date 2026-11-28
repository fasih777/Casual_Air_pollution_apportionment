from backend import map_layers


class FakeRes:
    def __init__(self, body=None, text=""):
        self._body, self.text = body, text

    def raise_for_status(self):
        pass

    def json(self):
        return self._body


class FakeSession:
    def __init__(self, res):
        self.res, self.calls = res, []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        return self.res


def test_grid_covers_box():
    cells = map_layers.grid(10, 70, 30, 90, cols=4, rows=2)
    assert len(cells) == 8
    assert all(10 < la < 30 and 70 < lo < 90 for la, lo in cells)


def test_grid_wraps_antimeridian():
    cells = map_layers.grid(0, 170, 10, -170, cols=4, rows=1)
    assert all(-180 <= lo <= 180 for _, lo in cells)


def test_wind_grid_parses_rows():
    rows = [{"current": {"time": "2026-11-18T10:00", "wind_speed_10m": 3.24, "wind_direction_10m": 271}}] * 48
    out = map_layers.wind_grid(10, 70, 30, 90, session=FakeSession(FakeRes(rows)))
    assert out["available"] and len(out["points"]) == 48
    assert out["points"][0]["speed_ms"] == 3.2 and out["points"][0]["from_deg"] == 271
    assert out["observed_at"].endswith("Z")


def test_fires_parse_and_sort():
    csv = "latitude,longitude,frp,acq_date,acq_time,confidence\n30.1,75.2,4.5,2026-11-18,0815,n\n30.2,75.3,22,2026-11-18,0815,h\n"
    out = map_layers.fires("k", 28, 74, 32, 77, session=FakeSession(FakeRes(text=csv)))
    assert out["count"] == 2 and out["points"][0]["frp_mw"] == 22
    assert out["points"][0]["observed_at"] == "2026-11-18T08:15:00Z"
