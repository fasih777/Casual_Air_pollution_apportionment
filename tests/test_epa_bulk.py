import io
import json
import zipfile

import pandas as pd

from backend import epa_bulk


def _zip(path, df):
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(path.stem + ".csv", buf.getvalue())


def _make(tmp, years):
    sites = [("06", "019", "0011", "California", "Fresno"), ("04", "013", "9997", "Arizona", "Phoenix"),
             ("06", "037", "1103", "California", "Los Angeles"), ("48", "201", "1039", "Texas", "Houston")]
    for y in years:
        days = pd.date_range(f"{y}-01-01", f"{y}-12-31", freq="3D").strftime("%Y-%m-%d")
        rows = []
        for st, co, sn, state, city in sites:
            for d in days:
                rows.append({"State Code": st, "County Code": co, "Site Num": sn, "Parameter Code": "88306",
                             "Parameter Name": "Total Nitrate PM2.5 LC", "POC": "5", "Sample Duration": "24 HOUR",
                             "Date Local": d, "Units of Measure": "ug/m3", "Arithmetic Mean": "1.2",
                             "Method Code": "812", "Event Type": "None", "Local Site Name": city + " site",
                             "State Name": state, "City Name": city, "Latitude": "36.7", "Longitude": "-119.7"})
        _zip(tmp / f"daily_SPEC_{y}.zip", pd.DataFrame(rows))
        hours = pd.date_range(f"{y}-01-01", f"{y}-12-31 23:00", freq="h")
        for code in epa_bulk.HOURLY:
            rows = []
            for i, (st, co, sn, _, _) in enumerate(sites):
                h = hours if i != 3 else hours[: len(hours) // 3]          # Houston: poor coverage
                rows.append(pd.DataFrame({"State Code": st, "County Code": co, "Site Num": sn,
                                          "Date Local": h.strftime("%Y-%m-%d"), "Time Local": h.strftime("%H:%M"),
                                          "Sample Measurement": "10.0", "POC": "1"}))
            _zip(tmp / f"hourly_{code}_{y}.zip", pd.concat(rows))


def test_job_selects_complete_sites_one_per_state(tmp_path, monkeypatch):
    raw, out = tmp_path / "raw", tmp_path / "out"
    raw.mkdir()
    monkeypatch.setattr(epa_bulk, "RAW", raw)
    monkeypatch.setattr(epa_bulk, "OUT", out)
    monkeypatch.setattr(epa_bulk, "YEARS", [2018, 2019])
    monkeypatch.setattr(epa_bulk, "MIN_YEARS_WITH_SPEC", 2)
    _make(raw, [2018, 2019])
    epa_bulk._run(delete_zips=True)
    assert epa_bulk._state["phase"] == "done", epa_bulk._state
    sel = json.loads((out / "selection.json").read_text())
    assert len(sel["chosen"]) == 2                              # one California site, Arizona; Houston too sparse
    assert "48-201-1039" not in sel["chosen"]
    assert {"06-019-0011", "04-013-9997"} == set(sel["chosen"]) or "06-037-1103" in sel["chosen"]
    h = pd.read_csv(out / f"{sel['chosen'][0]}_hourly.csv", index_col=0)
    assert set(h.columns) == set(epa_bulk.HOURLY.values()) and len(h) == 2 * 8760
    assert not list(raw.glob("*.zip"))
