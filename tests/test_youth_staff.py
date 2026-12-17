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
    assert names(realism="realistic") == ["Player 1"]  # limit 4750: no extra room for the free agent at 5000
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


def write_leagues(path, rows):
    with (path / "club_league.csv").open("w", newline="") as out:
        out.write("club_uid,league_id,db_id,competition_id\n" + "".join(f"{c},{lg},{lg},{lg}\n" for c, lg in rows))


def test_moneyball_judges_a_league_that_has_barely_started_by_last_season(tmp_path):
    import app
    write_players(tmp_path, [{"uid": 1, "club_uid": 100}, {"uid": 2, "club_uid": 200}, {"uid": 3, "club_uid": 200}])
    write_leagues(tmp_path, [(100, 1), (200, 2)])
    # league 1 is three games into its new season, league 2 already ten
    write_stats(tmp_path, "season_stats.csv", [{"player_uid": 1, "club_uid": 100, "team_slot": 0, "starts": 3, "minutes": 270},
                                               {"player_uid": 2, "club_uid": 200, "team_slot": 0, "starts": 10, "minutes": 900}])
    columns = fmsave.export.column_names(fmsave.PlayerSeasonHistory)
    with (tmp_path / "history_stats.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=columns)
        writer.writeheader()
        for uid, club in ((1, 100), (3, 200)):
            writer.writerow({**dict.fromkeys(columns, 0), "player_uid": uid, "club_uid": club, "season_year": 2029,
                             "starts": 30, "minutes": 2700, "goals": 12, "rated_appearances": 30, "average_rating": 7.1})
    app.load(tmp_path)

    rows = {r[0]: r[1:] for r in app.con().execute("SELECT uid, s_season, s_minutes FROM players").fetchall()}

    assert rows[1] == (2029, 2700)  # league 1 has barely started: his last full season
    assert rows[2] == (None, 900)  # league 2 is under way: this season, even with history
    assert rows[3] == (None, None)  # a squad player without games in a running league stays without numbers


def test_league_tiers_follow_promotion_and_relegation():
    from app import league_keys

    rows = [(1, 22, "Germany", "Men", 7000), (2, 23, "Germany", "Men", 5800), (3, 31, "Germany", "Men", 4900),
            (4, 41, "Germany", "Men", 3900), (5, 42, "Germany", "Men", 3700), (6, 51, "Germany", "Men", 3800),
            (7, 61, "Germany", "Men", 2000)]  # 6: a fifth tier stronger than one fourth; 7: no club ever moved
    links = [(1, 2), (2, 3), (3, 4), (3, 5), (4, 6)]

    names = {i: n for i, (k, n) in league_keys(rows, links, {4: "Aue", 5: "Meppen"}).items()}

    assert names[3] == "Germany - Tier 3"
    assert names[4] == "Germany - Tier 4 (Aue)" and names[5] == "Germany - Tier 4 (Meppen)"
    assert names[6] == "Germany - Tier 5"
    assert names[7] == "Germany - Tier 6"  # unlinked and weaker than every linked league: one below
    assert league_keys(rows)[6][1] == "Germany - Tier 5"  # without movements: strength rank as before


def test_free_agents_get_a_fair_wage(tmp_path):
    import app
    employed = [{"uid": i, "reputation_current": 1000 + 20 * i, "contract_wage": 100 + 5 * i, "transfer_value": 10000 + 500 * i}
                for i in range(1, 260)]
    write_players(tmp_path, employed + [{"uid": 999, "reputation_current": 3000, "club_uid": None, "team_id": None,
                                         "contract_wage": None, "contract_squad_status": None}])
    app.load(tmp_path)

    wage = app.con().execute("SELECT fair_wage_fair FROM players WHERE uid = 999").fetchone()[0]

    assert wage and 300 < wage < 1000  # priced like the employed players of his reputation (wage 450 at 3000)


def test_realism_offsets_follow_the_saves_signings(monkeypatch):
    import numpy as np
    import app

    gaps = np.arange(-200, 1000, 6.0)  # 200 signings at clubs of reputation 2000, evenly from -200 to +994
    monkeypatch.setattr(app, "SIGNINGS", np.column_stack([np.full(len(gaps), 2000.0), gaps]))
    realistic, ambitious = app.signing_offsets(2100)
    assert abs(realistic - 300) < 5  # 75th percentile - median
    assert ambitious == 500  # 90th - median is about 480: floored at 500
    assert app.signing_offsets(5000) == (1000, 2500)  # nobody signed near 5000: the fixed offsets


def test_free_agent_asks_his_last_clubs_typical_wage(tmp_path):
    import app
    pro = [{"uid": i, "club_uid": 300, "club_name": "Pro Club", "contract_wage": 600 + i, "contract_kind": "full_time"} for i in range(1, 10)]
    part = [{"uid": i, "club_uid": 400, "club_name": "Part Club", "contract_wage": 100 + i, "contract_kind": "unknown"} for i in range(11, 20)]
    free = [{"uid": u, "club_uid": None, "team_id": None, "contract_wage": None, "contract_squad_status": None} for u in (51, 52, 53)]
    write_players(tmp_path, pro + part + free)
    columns = fmsave.export.column_names(fmsave.PlayerSeasonHistory)
    with (tmp_path / "history_stats.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=columns)
        writer.writeheader()
        for uid, club in ((51, 300), (52, 400)):  # 53: no history
            writer.writerow({**dict.fromkeys(columns, 0), "player_uid": uid, "club_uid": club, "season_year": 2029, "minutes": 2000})
    app.load(tmp_path)

    rows = {r[0]: r[1:] for r in app.con().execute(
        "SELECT uid, contract_wage, wage_estimated, last_club, full_time_club FROM players WHERE uid > 50").fetchall()}

    assert rows[51] == (605, True, "Pro Club", True)  # median wage of his last club; it is professional
    assert rows[52] == (115, True, "Part Club", False)
    assert rows[53] == (None, False, None, None)  # nothing known: no estimate
