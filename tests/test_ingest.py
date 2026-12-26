"""Real input path: preview, rejected-row reasons, duplicates, corrections, provenance, revert, limits."""
from conftest import register
from titan import synth


def imp(client, h, ws, dataset, content, filename="f.csv", commit=True):
    r = client.post(f"/api/workspaces/{ws}/imports/preview", json={"dataset": dataset, "filename": filename, "content": content}, headers=h)
    if r.status_code != 200 or not commit:
        return r
    return client.post(f"/api/workspaces/{ws}/imports/{r.json()['id']}/commit", headers=h)


def load_all(client, h, ws, data=None):
    data = data or synth.generate(synth.Scenario())
    for name in synth.ORDER:
        r = imp(client, h, ws, name, synth.to_csv(data[name]), f"{name}.csv")
        assert r.status_code == 200 and r.json()["stats"]["rejected"] == 0, (name, r.text)
    return data


def test_fresh_workspace_is_empty_then_csv_import_reaches_the_same_result_as_the_demo(client):
    h, ws = register(client, "planner@example.com")
    ov = client.get(f"/api/workspaces/{ws}/overview", headers=h).json()
    assert ov["empty"] is True and ov["imports"] == 0, "a customer workspace is never seeded"
    assert client.post(f"/api/workspaces/{ws}/demo/reset", json={}, headers=h).status_code == 403
    load_all(client, h, ws)
    ov = client.get(f"/api/workspaces/{ws}/overview?series=false", headers=h).json()
    assert ov["empty"] is False and ov["kpi"]["result"]["oee"]["pct"] == "79.17"
    assert [s["feasible"] for s in ov["plan"]["slots"]] == [True, True]
    temp = next(s for s in ov["telemetry"]["sensors"] if s["key"] == "PRESS-TEMP")
    assert temp["unit"] == "degC" and temp["fixed_limit"] == 85.0, "Fahrenheit input is stored in the canonical unit"


def test_preview_explains_every_rejected_row_and_keeps_the_original(client):
    h, ws = register(client, "p2@example.com")
    data = synth.generate(synth.Scenario())
    for name in ("equipment", "sensors"):
        imp(client, h, ws, name, synth.to_csv(data[name]))
    content = ("sensor_key,ts,value,unit\n"
               "PRESS-VIB,2026-12-14T09:00:00,2.9,mm/s\n"       # ok
               "PRESS-VIB,2026-12-14T09:00:00,2.9,mm/s\n"       # duplicate of line 1
               "PRESS-VIB,2026-12-14T09:00:00,3.4,mm/s\n"       # conflict with line 1
               "NOPE-VIB,2026-12-14T09:01:00,2.9,mm/s\n"        # unknown sensor
               "PRESS-VIB,2026-12-14T09:02:00,abc,mm/s\n"       # not a number
               "PRESS-VIB,2026-12-14T09:03:00,nan,mm/s\n"       # not finite
               "PRESS-VIB,2026-12-14T09:04:00+05:30,2.9,mm/s\n"  # offset not allowed
               "PRESS-VIB,,2.9,mm/s\n"                           # missing ts
               "PRESS-VIB,2026-12-14T09:05:00,2.9,degC\n"        # wrong unit for the quantity
               "PRESS-VIB,2026-12-14T09:06:00,0.1,in/s\n")       # ok, converted
    r = imp(client, h, ws, "readings", content, commit=False)
    b = r.json()
    assert b["stats"] == {"rows": 10, "accepted": 2, "rejected": 7, "duplicate": 1, "corrected": 0}
    rows = {x["line"]: x for x in client.get(f"/api/workspaces/{ws}/imports/{b['id']}", headers=h).json()["rows"]}
    assert rows[2]["status"] == "duplicate" and rows[3]["reason"].startswith("conflicts with line 1")
    assert "unknown sensor" in rows[4]["reason"] and "not a number" in rows[5]["reason"] and "finite" in rows[6]["reason"]
    assert "UTC offset" in rows[7]["reason"] and "missing required field 'ts'" in rows[8]["reason"] and "not valid for" in rows[9]["reason"]
    # correct a rejected row; the row as received is kept beside the correction
    fix = client.patch(f"/api/workspaces/{ws}/imports/{b['id']}/rows/{rows[5]['id']}", json={"values": {"value": "3.1"}}, headers=h).json()
    assert fix["status"] == "accepted" and fix["stats"]["accepted"] == 3 and fix["stats"]["corrected"] == 1
    client.post(f"/api/workspaces/{ws}/imports/{b['id']}/commit", headers=h)
    after = {x["line"]: x for x in client.get(f"/api/workspaces/{ws}/imports/{b['id']}", headers=h).json()["rows"]}
    assert after[5]["raw"]["value"] == "abc" and after[5]["corrected"]["value"] == "3.1"
    assert client.get(f"/api/workspaces/{ws}/imports/{b['id']}/original", headers=h).content == content.encode()
    assert client.get(f"/api/workspaces/{ws}/stats", headers=h).json()["readings"] == 3
    # committed batches are corrected by revert -> correct -> reprocess, never in place
    assert client.patch(f"/api/workspaces/{ws}/imports/{b['id']}/rows/{rows[6]['id']}", json={"values": {"value": "3"}}, headers=h).status_code == 409


def test_revert_and_reprocess_are_reversible_and_reimport_is_all_duplicates(client):
    h, ws = register(client, "p3@example.com")
    data = load_all(client, h, ws)
    base = client.get(f"/api/workspaces/{ws}/overview?series=false", headers=h).json()
    batches = {b["dataset"]: b for b in client.get(f"/api/workspaces/{ws}/imports", headers=h).json()}
    r = client.post(f"/api/workspaces/{ws}/imports/{batches['quality_counts']['id']}/revert", headers=h).json()
    assert r["status"] == "reverted"
    gone = client.get(f"/api/workspaces/{ws}/overview?series=false", headers=h).json()
    assert gone["kpi"]["result"]["status"] == "missing" and "quality counts" in gone["kpi"]["result"]["reasons"][0]
    assert gone["input_hash"] != base["input_hash"]
    client.post(f"/api/workspaces/{ws}/imports/{batches['quality_counts']['id']}/reprocess", headers=h)
    back = client.get(f"/api/workspaces/{ws}/overview?series=false", headers=h).json()
    assert back["kpi"]["result"]["oee"]["pct"] == "79.17" and back["input_hash"] == base["input_hash"]
    again = imp(client, h, ws, "readings", synth.to_csv(data["readings"])).json()
    assert again["stats"]["accepted"] == 0 and again["stats"]["duplicate"] == len(data["readings"])
    conflict = imp(client, h, ws, "shifts", "key,line_key,start,end\nS-2026-12-14,L1,2026-12-14T06:00:00,2026-12-14T14:00:00\n", commit=False).json()
    assert conflict["stats"]["rejected"] == 1


def test_file_limits_and_malformed_files(client, monkeypatch):
    h, ws = register(client, "p4@example.com")
    from titan import config

    monkeypatch.setattr(config.get_settings(), "max_rows", 5)
    monkeypatch.setattr(config.get_settings(), "max_upload_bytes", 2000)
    big = "key,name,kind\n" + "\n".join(f"E{i},n,plant" for i in range(8))
    assert "more than 5 rows" in imp(client, h, ws, "equipment", big).json()["detail"]
    assert "byte limit" in imp(client, h, ws, "equipment", "key,name,kind\n" + "x" * 3000).json()["detail"]
    assert client.post(f"/api/workspaces/{ws}/imports/preview", content=b"x" * 8000, headers={**h, "Content-Type": "application/json"}).status_code == 413
    assert imp(client, h, ws, "equipment", '{"not": "a list"}', "x.json").status_code == 422
    assert imp(client, h, ws, "equipment", "[" * 500, "x.json").status_code == 422
    assert imp(client, h, ws, "nope", "a,b\n1,2").status_code == 422
    assert imp(client, h, ws, "equipment", "key,name,kind\n").status_code == 422
    long_field = imp(client, h, ws, "equipment", "key,name,kind\nP1," + "n" * 600 + ",plant\n", commit=False).json()
    assert long_field["stats"]["rejected"] == 1


def test_hostile_text_is_stored_as_text_and_neutralised_in_exports(client):
    h, ws = register(client, "p5@example.com")
    data = synth.generate(synth.Scenario())
    data["equipment"][3]["name"] = '<img src=x onerror=alert(1)>Press'
    data["parts"][0]["name"] = "=HYPERLINK(\"http://evil.example\",\"x\")"
    data["technicians"][0]["name"] = "@SUM(1+1)"
    data["equipment"].append({"key": "../../etc", "name": "x", "kind": "machine", "parent_key": "L1"})
    for name in synth.ORDER:
        imp(client, h, ws, name, synth.to_csv(data[name]))
    eq = [b for b in client.get(f"/api/workspaces/{ws}/imports", headers=h).json() if b["dataset"] == "equipment"][0]
    assert eq["stats"]["rejected"] == 1, "a path-like key is not an identifier"
    run = client.post(f"/api/workspaces/{ws}/runs", json={}, headers=h).json()
    res = client.get(f"/api/workspaces/{ws}/runs/{run['id']}", headers=h).json()
    did = res["result"]["draft_id"]
    csv_text = client.get(f"/api/workspaces/{ws}/drafts/{did}/export?format=csv", headers=h).text
    assert "'@SUM(1+1)" in csv_text and "\n@SUM" not in csv_text and ",@SUM" not in csv_text
    html = client.get(f"/api/workspaces/{ws}/drafts/{did}/export?format=html", headers=h).text
    assert "<img" not in html and "&lt;img src=x onerror=alert(1)&gt;Press" in html
    from titan.exports import safe_cell

    assert [safe_cell(x) for x in ("=1+1", "+1", "-1", "@a", "ok", None, "a\x00b")] == ["'=1+1", "'+1", "'-1", "'@a", "ok", "", "ab"]
