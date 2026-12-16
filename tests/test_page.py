import socket
import threading
import time

import pytest
import uvicorn

sync_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setenv("SCOUTSHEET_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SCOUTSHEET_SAVES_DIR", str(tmp_path / "saves"))
    (tmp_path / "saves" / "Football Manager 26" / "games").mkdir(parents=True)
    import app
    monkeypatch.setattr(app, "STATUS", "empty")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app.app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    while not srv.started:
        time.sleep(.05)
    yield f"http://127.0.0.1:{port}/"
    srv.should_exit = True
    t.join(5)


def test_page_runs_without_js_errors(server):
    # A top-level JS crash (e.g. a const used before its declaration) leaves only the header: the API tests can't see it.
    errors = []
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")  # installed Chrome (present on GitHub runners): no browser download
        page = browser.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))  # uncaught exceptions only: the 409 "no save" responses are expected
        page.goto(server)
        page.wait_for_timeout(1000)  # let startup code (status poll, first render) run; networkidle never comes: the page polls
        browser.close()
    assert errors == []


def test_realism_controls_persist_for_each_club(server):
    import telemetry
    telemetry.set_consent(False)
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        page = browser.new_page()
        page.add_init_script("localStorage.setItem('fm26_lang', 'en')")
        page.goto(server)
        page.wait_for_function("typeof realismSettings === 'function'", timeout=3000)
        mount = """() => {
            document.querySelectorAll('dialog[open]').forEach(d => d.close());
            CLUB = {club_uid: 123, recruitment_context: {club_reputation: 4000, league_reputation: 3000}};
            const el = document.createElement('section'); el.id = 'realismTest';
            el.style.cssText = 'position: fixed; inset: 0 auto auto 0; z-index: 99; background: #000';  // above the empty grid
            el.innerHTML = realismControls(); document.body.append(el);
        }"""
        page.evaluate(mount)
        panel = page.locator('#realismTest')
        assert panel.get_by_label('Club reputation').input_value() == '4'
        assert panel.get_by_label('League reputation').input_value() == '3'
        panel.get_by_role('button', name='Realistic', exact=True).click()
        panel.get_by_label('Club reputation').fill('6.5')
        panel.get_by_label('Club reputation').press('Tab')
        assert page.evaluate('realismSettings()') == {'realism': 'realistic', 'club_reputation': 6500, 'league_reputation': None,
                                                      'manager_reputation': None}
        panel.get_by_label('Your reputation as a manager').fill('5.5')
        panel.get_by_label('Your reputation as a manager').press('Tab')
        assert page.evaluate('realismSettings().manager_reputation') == 5500
        page.reload()
        page.wait_for_function("typeof realismSettings === 'function'")
        page.evaluate(mount)
        assert page.locator('#realismTest').get_by_label('Club reputation').input_value() == '6.5'
        page.locator('#realismTest').get_by_role('button', name='Use save values').click()
        assert page.evaluate('realismSettings().club_reputation') is None
        assert page.evaluate('realismSettings().realism') == 'realistic'
        page.evaluate('CLUB.club_uid = 456')
        assert page.evaluate('realismSettings().realism') == 'off'
        browser.close()


def test_german_catalog_follows_a_german_system(server):
    import json
    import re
    from pathlib import Path

    catalogs = Path(__file__).resolve().parents[1] / 'static' / 'i18n'
    en_keys = json.loads((catalogs / 'es.json').read_text(encoding='utf-8'))
    de = json.loads((catalogs / 'de.json').read_text(encoding='utf-8'))
    assert en_keys.keys() <= de.keys()
    for key, value in de.items():
        assert sorted(re.findall(r'\{\w+\}', key)) == sorted(re.findall(r'\{\w+\}', value)), key

    import telemetry
    telemetry.set_consent(False)
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch(channel='chrome')
        page = browser.new_page(locale='de-DE')
        page.goto(server)
        assert page.locator('html').get_attribute('lang') == 'de'
        assert page.evaluate('SET.cur') == 'EUR'
        load_button = page.locator('#loadBtn')
        assert load_button.get_attribute('aria-label') == 'Spielstand laden'
        assert load_button.get_attribute('title') == 'Spielstand laden'
        assert load_button.locator('svg').count() == 1
        assert page.locator('.nav [data-page="club"]').inner_text().casefold().startswith('mein verein')
        page.locator('#load[open] [data-load-close]').first.click()
        page.get_by_role('button', name='Einstellungen', exact=True).click()
        assert page.locator('[data-set="lang"][data-v="de"]').get_attribute('aria-pressed') == 'true'
        assert page.evaluate("trText('Quick view of Dion Morina')") == 'Kurzübersicht zu Dion Morina'
        assert page.evaluate("trText('No FM27 saves found')") == 'Keine Spielstände für FM27 gefunden'
        assert page.evaluate("[displayPos('GK'), displayPos('DC'), displayPos('AMC')]") == ['TW', 'IV', 'OM']
        assert page.evaluate("[t('Channel Forward'), t('Second Striker')]") == ['Halbraumstürmer', 'Zweiter Stürmer']
        assert page.evaluate("t(INTEREST_FILTER.rank)") == 'Vielversprechende zuerst'
        assert page.evaluate("""() => [...Object.values(ATTR).flat().map(x => 'attributes_' + x),
            ...PERS.map(x => 'personality_' + x)].filter(k =>
                !Object.hasOwn(I18N, k.split('_').slice(1).map(w => w[0].toUpperCase() + w.slice(1)).join(' '))
            )""") == []
        assert page.evaluate("""() => ['attributes_first_touch', 'attributes_work_rate', 'attributes_command_of_area',
            'attributes_handling', 'attributes_punching', 'personality_sportsmanship'].map(label)""") == [
            'Ballannahme', 'Einsatzfreude', 'Strafraumbeherrschung', 'Halten', 'Fausttendenz', 'Fairplay']
        assert page.evaluate("colDef('attributes_injury_proneness').headerTooltip") == 'Verletzungsanfälligkeit'
        assert page.evaluate("""() => {
            const el = document.createElement('div');
            el.innerHTML = heatMap({stat_group: 'GK', attributes_handling: 14}, false, false);
            return [el.querySelector('[data-n]').dataset.n, el.querySelector('.hm-c [aria-hidden]').textContent];
        }""") == ['Halten', 'Hal']
        assert page.evaluate("""() => {
            const el = document.createElement('div');
            el.innerHTML = heatMap({stat_group: 'GK', attributes_handling: 14}, false, false, false, true);
            return el.querySelector('.hm-names .hm-c').textContent;
        }""") == 'Halten14'
        browser.close()


def test_german_header_actions_fit_after_zoom(server):
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch(channel='chrome')
        page = browser.new_page(viewport={'width': 1800, 'height': 1086})
        page.goto(server)
        page.evaluate('document.fonts.ready')
        for width in (1800, 1440, 1024, 390):
            page.set_viewport_size({'width': width, 'height': 1086})
            bounds = page.locator('#loadBtn').evaluate('button => { const r = button.getBoundingClientRect(); return [r.left, r.right]; }')
            assert 0 <= bounds[0] < bounds[1] <= width, (width, bounds)
            if width == 1800:
                load_top = page.locator('#loadBtn').bounding_box()['y']
                assert abs(page.locator('.nav').bounding_box()['y'] - load_top) < 16
        browser.close()


def test_german_club_positions_and_filters_fit_at_window_sizes(server):
    import telemetry
    telemetry.set_consent(False)
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch(channel='chrome')
        page = browser.new_page(viewport={'width': 1512, 'height': 850}, reduced_motion='reduce')
        page.goto(server)
        page.locator('#load[open] [data-load-close]').first.click()
        page.evaluate("""() => {
            MODE = 'fair';
            formation = 'GK DR DC DC DL DM MC MR AML AMR ST'.split(' ');
            META = {role_pos: {attacking_midfielder: ['mc']}, oop_roles: {}};
            CLUB = {
                club_uid: 1, club_name: 'Dresdner SC', shapes: {}, squad: [],
                role_names: {attacking_midfielder: 'Attacking Midfielder'},
                slots: formation.map((pos, i) => ({
                    slot_index: i, pos, need: 0,
                    starter: {uid: i + 1, name: 'Alexander Von der Niederlausitz', fit: i === 6 ? 55 : 50, role: 'attacking_midfielder'}
                })),
                tactics: [{name: '4.3.3 Test', style: 'Custom 커스텀 커스텀', in_possession: formation}],
            };
            ROLESEL = []; OROLESEL = []; OOPF = null; slotSel = 6;
            document.body.dataset.page = 'club';
            renderClub();
        }""")
        role = page.locator('#pitch [data-slot="6"] .bk')
        assert role.inner_text() == 'Off. Mittelfeld'
        assert role.get_attribute('title') == 'Offensiver Mittelfeldspieler'
        assert page.locator('#club .tac b').inner_text() == '4.3.3 Test'
        assert page.locator('#club .tac span').inner_text() == 'Individuell'
        assert page.locator('.d-head .tag').inner_text() == 'Eignung 55'
        toggle = page.locator('#club [data-filters]')
        toggle.click()
        assert toggle.get_attribute('aria-expanded') == 'true'
        panel = page.get_by_role('region', name='Transferziele filtern')
        assert panel.get_by_label('Wechselbereitschaft').is_visible()
        for width in (1800, 1440, 1024, 740, 390):
            page.set_viewport_size({'width': width, 'height': 850})
            assert page.locator('#pitch .slot').evaluate_all("""slots => {
                const pitch = document.querySelector('#pitch').getBoundingClientRect();
                return slots.every(el => {
                    const r = el.getBoundingClientRect();
                    return r.left >= pitch.left - 1 && r.right <= pitch.right + 1;
                });
            }"""), width
            assert panel.evaluate('el => el.scrollWidth <= el.clientWidth + 1'), width
            assert page.locator('#slotCard').evaluate('el => el.getBoundingClientRect().right <= innerWidth + 1'), width
        page.keyboard.press('Escape')
        assert panel.is_hidden()
        assert toggle.evaluate('el => el === document.activeElement')
        browser.close()
