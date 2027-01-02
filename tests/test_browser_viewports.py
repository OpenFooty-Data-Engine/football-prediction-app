"""Real-browser viewport tests: no horizontal overflow, dock, theme switch.

These need a Playwright installation and a Chromium binary; when either is
missing every test skips, so the suite still passes on a machine without a
browser. A throwaway Streamlit server is started on a free port for the lifetime
of the module, rendering the real app against the real stylesheet.
"""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import time
from pathlib import Path

import pytest

playwright_sync = pytest.importorskip(
    "playwright.sync_api", reason="Sync Playwright API is required"
)

CHROMIUM = (
    shutil.which("chromium")
    or shutil.which("chromium-browser")
    or shutil.which("google-chrome")
    or os.environ.get("PLAYWRIGHT_CHROMIUM")
)
pytestmark = pytest.mark.skipif(
    not CHROMIUM,
    reason="no Chromium binary (set PLAYWRIGHT_CHROMIUM) for browser viewport tests",
)

REPO = Path(__file__).resolve().parents[1]


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def server_url():
    port = _free_port()
    proc = subprocess.Popen(
        [
            "python3",
            "-m",
            "streamlit",
            "run",
            str(REPO / "app.py"),
            "--server.port",
            str(port),
            "--server.headless",
            "true",
            "--browser.gatherUsageStats",
            "false",
            "--server.fileWatcherType",
            "none",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        cwd=REPO,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(40):
            try:
                import urllib.request

                if urllib.request.urlopen(f"{url}/_stcore/health", timeout=1).status == 200:
                    break
            except Exception:
                time.sleep(0.4)
        else:
            raise RuntimeError("streamlit test server did not become ready")
        yield url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()


PHONES = [(360, 800), (390, 844), (430, 932)]


def _overflow(page) -> int:
    return page.evaluate(
        "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
    )


def _launch():
    from playwright.sync_api import sync_playwright

    play = sync_playwright().start()
    browser = play.chromium.launch(executable_path=CHROMIUM, headless=True)
    return play, browser


def test_no_horizontal_overflow_on_phones(server_url):
    play, browser = _launch()
    try:
        for route in ("/", "/Upcoming_Fixtures", "/Match_Centre", "/Teams",
                      "/Competitions", "/Calendar", "/Search", "/Prediction_Lab",
                      "/System_Information"):
            for width, height in PHONES:
                page = browser.new_page(viewport={"width": width, "height": height})
                page.goto(server_url + route, wait_until="networkidle", timeout=60000)
                page.wait_for_timeout(2000)
                assert _overflow(page) <= 2, f"{route} overflows horizontally at {width}px"
                page.close()
    finally:
        browser.close()
        play.stop()


def test_a_deep_link_runs_the_entrypoint_and_shows_the_workspaces(server_url):
    """A bookmark must not fall back to Streamlit's stock flat page list."""
    play, browser = _launch()
    try:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto(server_url + "/Upcoming_Fixtures", wait_until="networkidle", timeout=60000)
        sidebar = page.inner_text("section[data-testid='stSidebar']")
        for workspace in ("Explore", "Predict", "Evaluate", "System & Support", "Personal"):
            assert workspace in sidebar, (workspace, sidebar)
    finally:
        browser.close()
        play.stop()


def test_the_dock_more_sheet_lists_the_exploration_pages(server_url):
    play, browser = _launch()
    try:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.goto(server_url + "/", wait_until="networkidle", timeout=60000)
        page.click("#of-dock-more > summary")
        hrefs = page.eval_on_selector_all(
            "#of-dock-more .of-dock__sheet a", "nodes => nodes.map(n => n.getAttribute('href'))"
        )
        for expected in ("/Teams", "/Competitions", "/Calendar", "/Match_Centre"):
            assert expected in hrefs, (expected, hrefs)
    finally:
        browser.close()
        play.stop()


def test_phone_viewport_shows_a_fixed_dock_and_active_page(server_url):
    play, browser = _launch()
    try:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.goto(server_url + "/", wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(2000)
        assert page.evaluate("getComputedStyle(document.getElementById('of-dock')).display") == "grid"
        active = page.evaluate(
            "document.querySelector('.of-dock__item--active')?.textContent.trim()"
        )
        assert active == "Home"
        page.close()
    finally:
        browser.close()
        play.stop()


def test_desktop_viewport_hides_the_dock(server_url):
    play, browser = _launch()
    try:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto(server_url + "/", wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(2000)
        assert page.evaluate("getComputedStyle(document.getElementById('of-dock')).display") == "none"
        assert _overflow(page) == 0
        page.close()
    finally:
        browser.close()
        play.stop()


ALERT_AND_SELECT_PROBE = """
() => {
  const parse = (c) => {
    const m = c.match(/[\\d.]+/g);
    if (!m) return [0, 0, 0, 0];
    const v = m.map(Number);
    return [v[0], v[1], v[2], v.length > 3 ? v[3] : 1];
  };
  const blend = (fg, bg) => {
    const a = fg[3];
    return [
      fg[0] * a + bg[0] * (1 - a),
      fg[1] * a + bg[1] * (1 - a),
      fg[2] * a + bg[2] * (1 - a),
      1,
    ];
  };
  const backdrop = (el) => {
    const layers = [];
    for (let n = el; n; n = n.parentElement) {
      const c = parse(getComputedStyle(n).backgroundColor);
      if (c[3] > 0) layers.push(c);
    }
    let bg = [255, 255, 255, 1];
    for (const c of layers.reverse()) bg = blend(c, bg);
    return bg;
  };
  const out = {};
  const alertText = document.querySelector('[data-testid="stAlertContainer"] p');
  if (alertText) {
    out.alert = {color: parse(getComputedStyle(alertText).color), bg: backdrop(alertText)};
  }
  const select = document.querySelector('[data-testid="stSelectbox"] div:has(> input)');
  if (select) out.select = {bg: backdrop(select)};
  return out;
}
"""


def _luminance(rgb):
    def channel(value):
        value = value / 255
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4

    return 0.2126 * channel(rgb[0]) + 0.7152 * channel(rgb[1]) + 0.0722 * channel(rgb[2])


def _contrast(fg, bg):
    high, low = sorted((_luminance(fg), _luminance(bg)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_daylight_native_widgets_keep_their_contrast(server_url):
    """Native alerts and selects are token-styled, not left on the dark base theme."""
    play, browser = _launch()
    try:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto(server_url + "/Settings", wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(2000)
        page.click('label:has-text("Daylight")')
        page.wait_for_timeout(2000)
        probe = page.evaluate(ALERT_AND_SELECT_PROBE)
        assert probe.get("alert"), "expected a warning alert on the unconfigured Settings page"
        assert _contrast(probe["alert"]["color"], probe["alert"]["bg"]) >= 4.5, probe
        assert probe.get("select"), "expected a selectbox on Settings"
        assert _luminance(probe["select"]["bg"]) > 0.5, probe
        page.close()
    finally:
        browser.close()
        play.stop()


def test_daylight_theme_switches_the_background(server_url):
    play, browser = _launch()
    try:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto(server_url + "/", wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(2000)
        night = page.evaluate(
            "getComputedStyle(document.documentElement).getPropertyValue('--of-bg').trim()"
        )
        assert night == "#0B1220"
        page.click('label:has-text("Daylight")')
        page.wait_for_timeout(2000)
        day = page.evaluate(
            "getComputedStyle(document.documentElement).getPropertyValue('--of-bg').trim()"
        )
        assert day == "#F4F6F9"
        page.close()
    finally:
        browser.close()
        play.stop()