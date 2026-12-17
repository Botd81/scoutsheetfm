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


def test_fixture_clubs_use_latest_season_first_teams():
    from types import SimpleNamespace as F
    from app import fixture_clubs

    def fx(comp, year, home, away, slots=(0, 0)):
        return F(competition_id=comp, season_start_year=year, home_club_uid=home, away_club_uid=away,
                 home_team_slot=slots[0], away_team_slot=slots[1])

    fixtures = [fx(7, 2027, 1, 9),            # last season: club 9 was relegated since
                fx(7, 2028, 1, 2), fx(7, 2028, 3, 4, (0, 1)),  # club 4's reserve side does not place club 4
                fx(8, 2028, 5, None), fx(9, 2028, 6, 7)]
    assert fixture_clubs(fixtures, skip={9}) == {7: {1, 2, 3}, 8: {5}}


@pytest.mark.parametrize("league_csv",[None, "club_uid,league_id,db_id\n", "club_uid,league_id,db_id\n999,1,29\n"])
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


@pytest.mark.parametrize("game_date, expected", [(None, "2026-07-01"), ("2030-07-04", "2030-07-04")])
def test_load_uses_save_date_or_contract_proxy(tmp_path, monkeypatch, game_date, expected):
    import json
    import app
    monkeypatch.setenv("SCOUTSHEET_DATA_DIR", str(tmp_path))
    columns = fmsave.export.column_names(fmsave.Player)
    row = dict.fromkeys(columns, 10)
    row.update(uid=1, name="Test Player", age=25, club_uid=100, club_name="Test Club",
               natural_positions="STC", contract_start="2026-07-01", contract_end="2029-06-30",
               contract_squad_status="regular_starter")
    with (tmp_path / "all_world_players.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=columns)
        writer.writeheader()
        writer.writerow(row)
    # A save without a readable in-game date stores null, never the string "None".
    (tmp_path / "club.json").write_text(json.dumps({"club_uid": 100, "club_name": "Test Club", "game_date": game_date}))

    app.load(tmp_path)

    assert str(app.GAME_DATE) == expected


def test_moneyball_blend_deals_need_output(tmp_path, monkeypatch):
    import app
    monkeypatch.setenv("SCOUTSHEET_DATA_DIR", str(tmp_path))
    columns = fmsave.export.column_names(fmsave.Player)
    with (tmp_path / "all_world_players.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=columns)
        writer.writeheader()
        for uid in (1, 2):
            row = dict.fromkeys(columns, 10)
            row.update(uid=uid, name=f"Player {uid}", age=25, club_uid=100, club_name="Test Club", natural_positions="STC",
                       contract_start="2026-07-01", contract_end="2029-06-30", contract_squad_status="regular_starter")
            writer.writerow(row)
    app.load(tmp_path)
    app.con().execute("ALTER TABLE players ADD COLUMN stat_score DOUBLE")  # no season stats in this export
    monkeypatch.setattr(app, "COLS", app.COLS | {"stat_score"})
    app.con().execute("""UPDATE players SET deal_score_moneyball = 90, fair_fee_moneyball = 5000000, transfer_value = 500000,
                         stat_score = CASE uid WHEN 1 THEN 20 ELSE 60 END""")
    monkeypatch.setattr(app, "STATUS", "ready")
    client = TestClient(app.app, base_url="http://127.0.0.1:8000")

    rows = client.post("/api/players", json={"mode": "moneyball", "preset": "deals_blend", "end": 10}).json()["rows"]

    assert [r["name"] for r in rows] == ["Player 2"]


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
    assert client.post("/api/staff", json={"role": "scout"}).json()["rows"]
    if app.CLUB:  # the manager's club sits in a league, even when its league table leaves it out (FM27 27.2.1)
        assert client.get("/api/meta").json()["recruitment_context"]["league_reputation"] is not None
    assert app.loaded_save() == Path(save).name
