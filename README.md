<img width="1512" height="947" alt="ScoutSheet player grid in Full mode" src="https://github.com/user-attachments/assets/9aa959e8-2fcd-4b89-bc43-49831716bef2" />

# ⚽ ScoutSheet

This fork fixes FM27 save imports by updating `fmsave` to 0.18.6 (including the
27.2.0 and 27.2.1 stadium layout fixes), accepting exports without matching leagues, and
handling price models with no estimates. Download links below point to upstream
releases; build this fork using the developer instructions below.

**Sign the stats. Not the name.** A free scouting tool for Football Manager 26.

ScoutSheet pulls every player out of your own FM26 save and puts them in one place. Scout them in the app, Moneyball style if you like, or export the data and dig in with your own tools. Find the players who are better than their price.

Free and open source. Runs on your computer, works offline, and never writes to your save.

Usage stats are opt-in: the app asks once at first launch, and you can turn them off in Settings → Privacy. Only daily counts of features used and errors are shared, never your save, players or clubs ([details](https://scoutsheet.fm/privacy)).

🌐 **[scoutsheet.fm](https://scoutsheet.fm)**

---

## Three ways to scout

One click switches modes. Same save, same players, different eyes.

- **Full:** the whole truth. Current and potential ability, hidden attributes, personality, and a written scouting report on every player.
- **Fair play:** find them yourself. Only what your scouts would tell you in the game: no potential, no hidden attributes.
- **Moneyball:** only results count. Attributes switched off; players are judged on what they do in matches, next to what they cost.

## What you get

This fork adds **Transfer realism** to My Club → Filters, next to budget, wage,
and age. Choose Off (the default), Realistic, or Ambitious. Club reputation comes
from the save; league reputation is estimated from the mean reputation of clubs
in your current league, with one vote per club. Both values can be overridden on
a 0–10 scale, remembered for the club, and reset with **Use save values**.

This is a configurable heuristic, not FM's player-interest calculation. The
reference is 75% club and 25% league reputation; with only one available value it
uses that value. Your own reputation as a manager is not in the save: enter it
(0–10) and the player reference becomes 60% club, 20% league, 20% manager.
How far above the reference a player may sit comes from your save: the reference
is about the median of what clubs of that reputation signed over the last year,
Realistic allows up to their 75th percentile and Ambitious up to their 90th (with
too few signings to measure, +1.0 and +2.5). Free agents get no extra room: they
turn small clubs down for higher ambitions like everyone else. Staff keep the
fixed +1.0 and +2.5, as the save holds no hiring record. Current player reputation is used first, with
world/home reputation as fallbacks. Missing player or reference values leave
candidates visible with an Unknown label. Existing budget, wage, age, search
criteria, and sporting rankings still apply. On My Club the player's current club
reputation is not a hard restriction, so prospects at big clubs can qualify.

The same setting drives **Reachable** in the Scout and Deal Finder bar. There a
player aged 21 or under counts at least at his owning club's reputation minus 1.0:
a youngster has no reputation of his own yet, and his club decides.

- **Youth index:** U19, U23 and reserve games (600+ minutes) scored like the
  Moneyball performance index, against same-age players at the same position,
  plus the level of the club. Lists: Youth performers, Ready to break through.
- **Staff:** coaches, scouts, analysts and medical staff ranked for one job by the
  attributes FM shows for it, with your best at that job for comparison. Staff
  have no reputation in the save: employed staff count at their club's, free
  agents at an estimate. The manager weighs 40% for staff (club 45%, league 15%).
  fmsave 0.18.6 cannot read adaptability, authority, working with youngsters and
  negotiating from FM27 saves yet; they are left out.

- **Your weak spots:** ScoutSheet rates every position in your team and shows the weakest first. Click one for the players who would make it better, with what they cost.
- **Player profile:** where he plays, what he's good at, how he compares with players in his position, and in Moneyball, how well his season stats fit each role. Stats, price, contract and similar players are one tab away.
- **Bargains:** every player gets a fair price, worked out from similar players (same kind of profile, age, level and contract) in your own save. Then you see who sells for far less than he's worth. In Moneyball, a player needs 900 minutes before he gets one. While his league's new season has barely started (no player with four league games yet), Moneyball uses his last season with 400+ league minutes instead; the profile names that season.
- **Your data, anywhere:** export any list, with every column, to a CSV file for Excel, Google Sheets or your own tools.
- **Offers:** check a bid against the player's fair price before you accept or send it.
- **Men and women:** every player in the save, with a switch between them.

---

## 🚀 Download and first launch

Get the latest version from **[Releases](https://github.com/absalom12/scoutsheetfm/releases/latest)**: `ScoutSheet-windows.zip`, `ScoutSheet-mac.zip` (Apple Silicon, M1 or later) or `ScoutSheet-mac-intel.zip` (Intel Macs). Ready in about three minutes.

- **Windows:** unzip the folder first (don't run it from inside the zip), then double-click `ScoutSheet.exe`. If Windows says it protected your PC, click **More info**, then **Run anyway**. That's the only time you'll see it.
- **Mac:** unzip, drag ScoutSheet to Applications, then double-click it.

The app opens in its own window. Pick your save: reading it takes about a minute. When a new version is out, one click installs it and restarts the app.

### 🛡️ Is it safe to open?

- **Mac:** yes, and nothing to do. The app is signed and notarised by Apple, so it opens like any other app.
- **Windows:** yes, but SmartScreen asks you to confirm once. Microsoft's signing costs a yearly fee, which a free project doesn't pay.

Your save is only read, never written, and never leaves your computer. The one online request: at launch, the app asks GitHub whether a newer version exists (nothing about you or your save is sent; you can turn the check off in Settings). The code is public, so anyone can check it.

---

## 🛠️ For developers

Built on `fmsave` (read-only save parsing), **FastAPI + DuckDB** for queries and **AG Grid** for the single-page frontend.

```bash
git clone https://github.com/Botd81/scoutsheetfm.git
cd scoutsheetfm

# Python 3.12
python3.12 -m venv venv
venv/bin/pip install -r requirements.txt -r requirements-dev.txt

venv/bin/python launcher.py     # or: venv/bin/uvicorn app:app --port 8000
venv/bin/pytest
venv/bin/python build.py        # standalone app (PyInstaller)
```

Releases are built by GitHub Actions on a `v*` tag.

To check a real save locally, run
`SCOUTSHEET_TEST_SAVE="/path/to/career.fm" venv/bin/python -m pytest tests/test_save_import.py -q`.
The test uses temporary app data, only reads the save, and never uploads it.
Without that variable the real-save test is skipped; synthetic import regressions
still run. Do not commit save files or extracted data.

# 📁 Application Storage

Generated databases and cached parse outputs live in:

macOS: ~/Library/Application Support/ScoutSheet/

Windows: %APPDATA%\ScoutSheet\

(The app used to be called FM26 Scout: its old `FM26 Scout` folder is moved there on first launch, so you don't have to load your save again.)

(Note: Set the SCOUTSHEET_DATA_DIR environment variable to override this storage path.)

On macOS this fork looks for FM27 saves in `~/Spiele/FM 27/games` first, when
that folder exists. Otherwise it uses the usual Sports Interactive save folder.
`SCOUTSHEET_SAVES_DIR` still takes precedence over both locations.

# 🙏 Credits & Shoutouts

A massive shoutout to [Randal S. Olson](https://x.com/randal_olson) for creating the [fmsave](https://pypi.org/project/fmsave/) library. This project wouldn't be possible without his incredible work reverse-engineering Football Manager save files! Be sure to check out his other projects on [GitHub](https://github.com/rhiever).

# 📄 License

Distributed under the MIT License. See [LICENSE](https://github.com/absalom12/scoutsheetfm/blob/main/LICENSE.md) for details.

Bundled third-party files, in `static/vendor/`: [AG Grid Community](https://www.ag-grid.com/) 32.3.3 (MIT) and the Barlow, Barlow Condensed and JetBrains Mono fonts (SIL Open Font License 1.1). They ship with the app so it works offline and loads nothing from a CDN.
