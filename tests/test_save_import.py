"""Import regressions. Real saves stay local; opt in with SCOUTSHEET_TEST_SAVE."""
import csv
import os
from pathlib import Path

import fmsave
import pytest
from fastapi.testclient import TestClient


def test_calendar_read_skips_missing_stadium_layout_only():
    from app import read_calendar_data

    def missing_stadiums():
        raise fmsave.ReaderCheckError("no stadium table found")

    def invalid_calendar():
        raise fmsave.ReaderCheckError("invalid fixtures")

    with pytest.warns(UserWarning, match="missing_stadiums"):
        assert read_calendar_data(missing_stadiums) == []
    with pytest.raises(fmsave.ReaderCheckError, match="invalid fixtures"):
        read_calendar_data(invalid_calendar)


@pytest.mark.parametrize("league_csv", [None, "club_uid,league_id,db_id\n", "club_uid,league_id,db_id\n999,1,29\n"])
def test_load_without_matching_leagues(tmp_path, monkeypatch, league_csv):
    import app
    monkeypatch.setenv("SCOUTSHEET_DATA_DIR", str(tmp_path))
    # One synthetic player, including the numeric export columns used by scoring.
    columns = fmsave.export.column_names(fmsave.Player)
    row = dict.fromkeys(columns, 10)
    row.update(uid=1, name="Test Player", age=25, club_uid=100, club_name="Test Club",
               natural_positions="STC", contract_start="2026-07-01", contract_end="2029-06-30",
               contract_squad_status="regular_starter")
    with (tmp_path / "all_world_players.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=columns)
        writer.writeheader()
        writer.writerow(row)
    if league_csv is not None:
        (tmp_path / "club_league.csv").write_text(league_csv)

    app.load(tmp_path)

    assert app.con().execute("SELECT uid, name, league_key, league FROM players").fetchall() == [
        (1, "Test Player", None, None)]
    assert "deal_score_full" in app.COLS


def test_real_save_import(tmp_path, monkeypatch):
    save = os.environ.get("SCOUTSHEET_TEST_SAVE")
    if not save:
        pytest.skip("set SCOUTSHEET_TEST_SAVE to a local FM save (never committed)")
    import app
    monkeypatch.setenv("SCOUTSHEET_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(app, "STATUS", "empty")

    result = app.ingest(Path(save))

    assert app.STATUS == "ready"
    assert result["rows"] > 0
    client = TestClient(app.app, base_url="http://127.0.0.1:8000")
    response = client.post("/api/players", json={"end": 10})
    assert response.status_code == 200
    assert response.json()["rows"]
    assert client.get("/api/meta").status_code == 200
    assert app.loaded_save() == Path(save).name
