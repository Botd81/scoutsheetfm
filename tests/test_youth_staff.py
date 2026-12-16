"""Youth index, staff search and the realism settings they share with the player search."""
import csv

import fmsave
import pytest
from fastapi.testclient import TestClient


def write_players(path, players):
    columns = fmsave.export.column_names(fmsave.Player)
    with (path / "all_world_players.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=columns)
        writer.writeheader()
        for p in players:
            row = dict.fromkeys(columns, 10)
            row.update({"name": f"Player {p['uid']}", "age": 25, "club_uid": 100, "club_name": "Test Club", "club_reputation": 4000,
                        "natural_positions": "STC", "contract_start": "2026-07-01", "contract_end": "2029-06-30",
                        "contract_squad_status": "regular_starter", "reputation_current": 3000, **p})
            writer.writerow(row)


def write_stats(path, name, rows):
    columns = fmsave.export.column_names(fmsave.PlayerSeasonStats)
    with (path / name).open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=columns)
        writer.writeheader()
        for r in rows:
            row = dict.fromkeys(columns, 0)
            row.update({"club_uid": 100, "team_slot": 1, "rated_appearances": 10, "average_rating": 6.8, **r})
            writer.writerow(row)


@pytest.fixture
def client(tmp_path, monkeypatch):
    import app
    monkeypatch.setenv("SCOUTSHEET_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(app, "STATUS", "ready")
    return TestClient(app.app, base_url="http://127.0.0.1:8000")


def test_recruitment_limits_weigh_the_managers_reputation():
    from app import STAFF_WEIGHTS, recruitment_limits

    assert recruitment_limits(4000, 3000)["reference"] == 3750  # without him: 75% club, 25% league as before
    assert recruitment_limits(4000, 3000, 8000)["reference"] == 4600
    assert recruitment_limits(4000, 3000, 8000, STAFF_WEIGHTS)["reference"] == 5450
    assert recruitment_limits(None, None, 6000) == {"reference": 6000, "realistic": 7000, "ambitious": 8500}
    assert recruitment_limits(None, None) is None


def test_player_search_hides_players_out_of_reach(tmp_path, client):
    import app
    write_players(tmp_path, [{"uid": 1, "reputation_current": 4000}, {"uid": 2, "reputation_current": 7000},
                             {"uid": 3, "reputation_current": 5000, "club_uid": None, "team_id": None}])
    app.load(tmp_path)
    body = {"end": 10, "club_reputation": 4000, "league_reputation": 3000, "sort": [{"colId": "uid", "sort": "asc"}]}

    names = lambda **kw: sorted(r["name"] for r in client.post("/api/players", json={**body, **kw}).json()["rows"])

    assert names() == ["Player 1", "Player 2", "Player 3"]  # off by default
    assert names(realism="realistic") == ["Player 1", "Player 3"]  # limit 4750, a free agent gets 500 more
    assert names(realism="realistic", manager_reputation=9000) == ["Player 1", "Player 3"]
    assert names(realism="ambitious", manager_reputation=9000) == ["Player 1", "Player 2", "Player 3"]
    assert client.post("/api/players", json={**body, "realism": "dreamy"}).status_code == 422


def test_search_realism_judges_youngsters_by_their_club(tmp_path, client):
    import app
    write_players(tmp_path, [{"uid": 1, "age": 18, "reputation_current": 500, "club_reputation": 9000},
                             {"uid": 2, "age": 18, "reputation_current": 500, "club_reputation": 5500},
                             {"uid": 3, "age": 26, "reputation_current": 4000, "club_reputation": 9000}])
    app.load(tmp_path)

    rows = client.post("/api/players", json={"end": 10, "realism": "realistic", "club_reputation": 4000,
                                             "league_reputation": 3000}).json()["rows"]

    assert sorted(r["name"] for r in rows) == ["Player 2", "Player 3"]  # limit 4750: 9000 - 1000 is out, 5500 - 1000 in


def test_youth_index_ranks_youth_team_output_and_needs_minutes(tmp_path):
    import app
    write_players(tmp_path, [{"uid": u, "age": 17} for u in (1, 2, 3)] + [{"uid": 4, "age": 26}])
    write_stats(tmp_path, "season_stats.csv", [{"player_uid": 4, "minutes": 2000, "team_slot": 0, "kind": "overall"}])
    write_stats(tmp_path, "youth_stats.csv", [
        {"player_uid": 1, "minutes": 900, "goals": 9, "expected_goals": 7, "shots_on_target": 20, "average_rating": 7.6},
        {"player_uid": 2, "minutes": 900, "goals": 2, "expected_goals": 2, "shots_on_target": 6, "average_rating": 6.6},
        {"player_uid": 3, "minutes": 300, "goals": 5, "expected_goals": 4, "shots_on_target": 9, "average_rating": 7.9},
        {"player_uid": 4, "minutes": 900, "goals": 9, "expected_goals": 7, "shots_on_target": 20, "average_rating": 7.6},
    ])
    app.load(tmp_path)

    rows = dict(app.con().execute("SELECT uid, youth_score FROM players").fetchall())
    assert rows[1] > rows[2]
    assert rows[3] is None  # under YOUTH_MIN minutes
    assert rows[4] is None  # too old: his reserve games are no youth output
    assert app.con().execute("SELECT y_minutes, y_goals FROM players WHERE uid = 1").fetchone() == (900, 9)


def write_staff(path, staff):
    import app
    cols = ["uid", "name", "age", "nation_id", "club_uid", "club_name", "job", "wage", "contract_end", "free_agent",
            "ability_current", "ability_potential"] + [f"attributes_{a}" for a in app.STAFF_ATTRS]
    with (path / "staff.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=cols)
        writer.writeheader()
        for s in staff:
            row = dict.fromkeys(cols, 25)  # 1-100 like the save: 25 shows as 5/20
            row.update({"age": 45, "nation_id": None, "job": "COACH", "wage": 1000, "contract_end": "2028-06-30",
                        "free_agent": False, "ability_current": 100, "ability_potential": 120, **s})
            writer.writerow(row)


def test_staff_search_scores_jobs_and_follows_reputation(tmp_path, client):
    import app
    write_players(tmp_path, [{"uid": 1}, {"uid": 2, "club_uid": 200, "club_name": "Big Club", "club_reputation": 9000}])
    write_staff(tmp_path, [
        {"uid": 10, "name": "Big coach", "club_uid": 200, "club_name": "Big Club", "attributes_goalkeeping": 100},
        {"uid": 11, "name": "Near coach", "club_uid": 100, "club_name": "Test Club", "attributes_goalkeeping": 80},
        {"uid": 12, "name": "Free coach", "club_uid": None, "club_name": None, "job": None, "wage": None,
         "contract_end": None, "free_agent": True, "attributes_goalkeeping": 60},
    ])
    app.load(tmp_path)
    body = {"role": "goalkeeping_coach", "club_reputation": 4000, "league_reputation": 3000}

    r = client.post("/api/staff", json=body).json()
    assert [x["name"] for x in r["rows"]] == ["Big coach", "Near coach", "Free coach"]
    assert r["rows"][0]["key_attributes"]["goalkeeping"] == 20
    assert r["rows"][0]["realism_level"] == "out_of_reach"
    assert r["rows"][2]["reputation_estimated"] is True
    assert "ability_current" in r["rows"][0]

    r = client.post("/api/staff", json={**body, "realism": "realistic", "mode": "fair"}).json()
    assert "Big coach" not in [x["name"] for x in r["rows"]]
    assert "ability_current" not in r["rows"][0]  # FM never shows staff CA: Full mode only
    assert client.post("/api/staff", json={**body, "free_only": True}).json()["total"] == 1
    assert client.post("/api/staff", json={**body, "role": "kit_man"}).status_code == 422
