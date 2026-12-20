"""`ols login --browser`: reuse the Overleaf session of a browser that is already logged in (#130)."""

import http.cookiejar
import json
import os
import sqlite3
import sys
import time
import types

import pytest
import responses
from click.testing import CliRunner

from olsync import auth as olauth
from olsync import olsync as cli
from pathlib import Path

FIXTURES = Path(__file__).parent.parent / "fixtures"
PROJECT_URL = "https://www.overleaf.com/project"

SELF_HOSTED = "https://overleaf.example.com"


def make_cookie(name, value, domain, expires=None):
    return http.cookiejar.Cookie(
        version=0,
        name=name,
        value=value,
        port=None,
        port_specified=False,
        domain=domain,
        domain_specified=domain.startswith("."),
        domain_initial_dot=domain.startswith("."),
        path="/",
        path_specified=True,
        secure=True,
        expires=expires,
        discard=expires is None,
        comment=None,
        comment_url=None,
        rest={},
    )


@pytest.fixture
def no_pyside(monkeypatch):
    monkeypatch.setitem(sys.modules, "PySide6", None)


@pytest.fixture
def rsps():
    with responses.RequestsMock() as mock:
        yield mock


@pytest.fixture
def browsers(monkeypatch):
    """
    A fake browser_cookie3 shaped like the real one: one class per browser, whose constructor fetches the cookie key
    (counted in `browsers.keys_fetched`, e.g. a Keychain prompt on macOS) and whose `load()` reads `self.cookie_file`.
    - `browsers.stores[name]`: the cookies of that browser, or an exception `load()` raises
    - `browsers.stores[(name, cookie_file)]`: the cookies of one profile, for browsers with profiles
    - `browsers.defaults[name]`: the cookie file the class finds (a real file, for list_profiles)
    - `browsers.calls`: (browser, domain_name) of every `load()`; `browsers.files_read`: its cookie file
    """
    fake = types.ModuleType("browser_cookie3")
    fake.stores = {}
    fake.calls = []
    fake.defaults = {}
    fake.files_read = []
    fake.keys_fetched = []

    def browser_class(name):
        class FakeBrowser:
            def __init__(self, cookie_file=None, domain_name="", key_file=None):
                fake.keys_fetched.append(name)
                self.cookie_file = cookie_file or fake.defaults.get(name)
                self.domain_name = domain_name

            def load(self):
                fake.calls.append((name, self.domain_name))
                fake.files_read.append(self.cookie_file)
                store = fake.stores.get((name, self.cookie_file), fake.stores.get(name, []))
                if isinstance(store, Exception):
                    raise store
                jar = http.cookiejar.CookieJar()
                for cookie in store:
                    # Like the real library: a substring match on the domain
                    if self.domain_name in cookie.domain:
                        jar.set_cookie(cookie)
                return jar

        return FakeBrowser

    from olsync import browsercookies

    for name in browsercookies.BROWSERS:
        setattr(fake, browsercookies.BROWSER_CLASSES[name], browser_class(name))
    monkeypatch.setitem(sys.modules, "browser_cookie3", fake)
    return fake


def dashboard_ok(rsps, url=PROJECT_URL):
    rsps.add(responses.GET, url, body=(FIXTURES / "dashboard_2026.html").read_text(), content_type="text/html")


def invoke(*args, input=None):
    return CliRunner().invoke(cli.main, ["login", *args], input=input)


def test_login_from_chrome_stores_the_overleaf_session_and_nothing_else(no_pyside, browsers, rsps, tmp_path):
    browsers.stores["chrome"] = [
        make_cookie("overleaf_session2", "s3cret", ".overleaf.com"),
        make_cookie("GCLB", "lb", "www.overleaf.com"),
        make_cookie("unrelated", "x", ".overleaf.com"),
        make_cookie("overleaf_session2", "lookalike", "evil-overleaf.com"),
        make_cookie("SID", "google", ".google.com"),
    ]
    dashboard_ok(rsps)
    auth = tmp_path / ".olauth"
    result = invoke("--browser", "chrome", "--auth-file", str(auth))
    assert result.exit_code == 0, result.output
    assert "s3cret" not in result.output
    assert olauth.load_auth(auth) == {
        "cookies": {"overleaf_session2": "s3cret", "GCLB": "lb"},
        "csrf": "csrf-from-page",
        "server": "https://www.overleaf.com",
    }
    # Only Overleaf's cookies are asked for, never the whole cookie store
    assert browsers.calls == [("chrome", "overleaf.com")]
    assert "overleaf_session2=s3cret" in rsps.calls[0].request.headers["Cookie"]


def test_login_from_browser_on_a_self_hosted_server(no_pyside, browsers, rsps, tmp_path):
    browsers.stores["firefox"] = [
        make_cookie("overleaf_session2", "wrong-server", ".overleaf.com"),
        make_cookie("overleaf.sid", "ce-session", "overleaf.example.com"),
    ]
    dashboard_ok(rsps, SELF_HOSTED + "/project")
    auth = tmp_path / ".olauth"
    result = invoke("--browser", "firefox", "--server", SELF_HOSTED, "--auth-file", str(auth))
    assert result.exit_code == 0, result.output
    assert olauth.load_auth(auth)["cookies"] == {"overleaf.sid": "ce-session"}
    assert olauth.load_auth(auth)["server"] == SELF_HOSTED
    assert browsers.calls == [("firefox", "overleaf.example.com")]


def test_expired_browser_cookies_are_ignored(no_pyside, browsers, tmp_path):
    browsers.stores["chrome"] = [
        make_cookie("overleaf_session2", "old", ".overleaf.com", expires=int(time.time()) - 60)
    ]
    auth = tmp_path / ".olauth"
    result = invoke("--browser", "chrome", "--auth-file", str(auth))
    assert result.exit_code != 0
    assert "No Overleaf session found in chrome" in result.output
    assert not auth.exists()


def test_without_a_browser_name_the_first_browser_with_a_valid_session_is_used(no_pyside, browsers, rsps, tmp_path):
    from olsync import browsercookies

    first, second, third = browsercookies.BROWSERS[:3]
    browsers.stores[first] = RuntimeError("cookie database is locked")
    browsers.stores[second] = [make_cookie("overleaf_session2", "logged-out", ".overleaf.com")]
    browsers.stores[third] = [make_cookie("overleaf_session2", "valid", ".overleaf.com")]
    rsps.add(responses.GET, PROJECT_URL, status=302, headers={"Location": "/login"})
    dashboard_ok(rsps)
    auth = tmp_path / ".olauth"
    result = invoke("--browser", "--auth-file", str(auth))
    assert result.exit_code == 0, result.output
    assert olauth.load_auth(auth)["cookies"] == {"overleaf_session2": "valid"}
    assert f"Using the Overleaf session of {third}." in result.output
    # Stops at the first browser with a valid session
    assert [name for name, _ in browsers.calls] == [first, second, third]
    assert browsers.keys_fetched == [first, second, third]


def test_no_session_in_any_browser_fails_with_hints(no_pyside, browsers, tmp_path):
    browsers.stores["chrome"] = RuntimeError("Unable to get key for cookie decryption")
    auth = tmp_path / ".olauth"
    result = invoke("--browser", "--auth-file", str(auth))
    assert result.exit_code != 0
    assert "No Overleaf session found in any supported browser" in result.output
    assert "ols login --browser chrome" in result.output
    assert "ols login --cookie" in result.output
    # Most browsers aren't installed at all, so read errors are only listed with -v
    assert "Unable to get key for cookie decryption" not in result.output
    assert not auth.exists()

    verbose = invoke("--browser", "-v", "--auth-file", str(auth))
    assert "chrome could not be read: Unable to get key for cookie decryption" in verbose.output


def test_unreadable_browser_explains_the_problem(no_pyside, browsers, tmp_path):
    browsers.stores["chrome"] = RuntimeError("Unable to get key for cookie decryption")
    auth = tmp_path / ".olauth"
    result = invoke("--browser", "chrome", "--auth-file", str(auth))
    assert result.exit_code != 0
    assert "could not be read" in result.output
    assert "Unable to get key for cookie decryption" in result.output
    assert "ols login --cookie" in result.output
    assert not auth.exists()


def test_logged_out_browser_session_fails_and_writes_nothing(no_pyside, browsers, rsps, tmp_path):
    browsers.stores["chrome"] = [make_cookie("overleaf_session2", "logged-out", ".overleaf.com")]
    rsps.add(responses.GET, PROJECT_URL, status=302, headers={"Location": "/login"})
    auth = tmp_path / ".olauth"
    result = invoke("--browser", "chrome", "--auth-file", str(auth))
    assert result.exit_code != 0
    assert "not logged in" in result.output
    assert not auth.exists()


def test_unknown_browser_is_a_usage_error(no_pyside, browsers, tmp_path):
    result = invoke("--browser", "netscape", "--auth-file", str(tmp_path / ".olauth"))
    assert result.exit_code == 2
    assert "netscape" in result.output


def test_browser_and_cookie_options_are_exclusive(no_pyside, browsers, tmp_path):
    result = invoke("--browser", "chrome", "--cookie", "--auth-file", str(tmp_path / ".olauth"))
    assert result.exit_code == 2
    assert "--browser" in result.output and "--cookie" in result.output


def test_missing_browser_cookie3_explains_how_to_install_it(no_pyside, monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "browser_cookie3", None)
    result = invoke("--browser", "chrome", "--auth-file", str(tmp_path / ".olauth"))
    assert result.exit_code != 0
    assert 'pip install "overleaf-sync[browser]"' in result.output
    assert "ols login --cookie" in result.output


def firefox_cookie_db(path, cookies):
    """A cookies.sqlite in the schema Firefox uses (moz_cookies), with (host, name, value, expiry) rows"""
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE moz_cookies (id INTEGER PRIMARY KEY, originAttributes TEXT NOT NULL DEFAULT '', name TEXT, "
            "value TEXT, host TEXT, path TEXT, expiry INTEGER, lastAccessed INTEGER, creationTime INTEGER, "
            "isSecure INTEGER, isHttpOnly INTEGER, inBrowserElement INTEGER DEFAULT 0, sameSite INTEGER DEFAULT 0, "
            "rawSameSite INTEGER DEFAULT 0, schemeMap INTEGER DEFAULT 0)"
        )
        db.executemany(
            "INSERT INTO moz_cookies (host, name, value, path, expiry, isSecure, isHttpOnly) "
            "VALUES (?, ?, ?, '/', ?, 1, 1)",
            cookies,
        )
    db.close()


def test_reads_a_real_firefox_cookie_database(tmp_path, monkeypatch):
    """The real browser_cookie3 parsing a Firefox cookie file, not a fake (skipped without the `browser` extra)"""
    pytest.importorskip("browser_cookie3")
    from olsync import browsercookies

    db = tmp_path / "cookies.sqlite"
    in_a_year = int(time.time()) + 365 * 24 * 3600
    firefox_cookie_db(
        db,
        [
            (".overleaf.com", "overleaf_session2", "s3cret", in_a_year),
            ("www.overleaf.com", "GCLB", "lb", in_a_year),
            ("www.overleaf.com", "overleaf_session2", "expired", int(time.time()) - 60),
            ("evil-overleaf.com", "overleaf_session2", "lookalike", in_a_year),
            (".google.com", "SID", "google", in_a_year),
        ],
    )
    use_firefox_profile(monkeypatch, str(db))
    store = browsercookies.open_browser("firefox", "https://www.overleaf.com")
    cookies = browsercookies.read_session_cookies(store, "https://www.overleaf.com", ["overleaf_session2", "GCLB"])
    assert cookies == {"overleaf_session2": "s3cret", "GCLB": "lb"}


def use_firefox_profile(monkeypatch, cookie_file):
    """Make the real browser_cookie3 find `cookie_file` as Firefox's default profile, instead of the user's"""
    browser_cookie3 = pytest.importorskip("browser_cookie3")

    class FirefoxWithThisProfile(browser_cookie3.Firefox):
        def __init__(self, cookie_file_=None, domain_name="", key_file=None):
            super().__init__(cookie_file_ or cookie_file, domain_name, key_file)

    monkeypatch.setattr(browser_cookie3, "Firefox", FirefoxWithThisProfile)


def test_finds_the_session_in_another_real_firefox_profile(tmp_path, monkeypatch):
    """
    The real browser_cookie3 reads only Firefox's default profile; the other profiles next to it are found and read
    too (skipped without the `browser` extra)
    """
    pytest.importorskip("browser_cookie3")
    from olsync import browsercookies

    profiles = tmp_path / "Profiles"
    in_a_year = int(time.time()) + 365 * 24 * 3600
    for folder, cookies in [
        ("a1b2c3.default-release", [(".google.com", "SID", "google", in_a_year)]),
        ("d4e5f6.work", [(".overleaf.com", "overleaf_session2", "work-session", in_a_year)]),
    ]:
        (profiles / folder).mkdir(parents=True)
        firefox_cookie_db(profiles / folder / "cookies.sqlite", cookies)
    (profiles / "Crash Reports").mkdir()
    use_firefox_profile(monkeypatch, str(profiles / "a1b2c3.default-release" / "cookies.sqlite"))

    store = browsercookies.open_browser("firefox", "https://www.overleaf.com")
    found = browsercookies.list_profiles(store)
    assert [profile.name for profile in found] == ["default-release", "work"]
    sessions = [
        browsercookies.read_session_cookies(store, "https://www.overleaf.com", ["overleaf_session2"], p.cookie_file)
        for p in found
    ]
    assert sessions == [{}, {"overleaf_session2": "work-session"}]


def test_a_firefox_profile_is_read_with_its_own_session_store(tmp_path, monkeypatch):
    """
    Firefox keeps the cookies of the running session in the profile's session store, which browser_cookie3 reads
    next to the cookie file. Reading another profile with the same object must not mix in the default profile's
    session cookies (skipped without the `browser` extra)
    """
    pytest.importorskip("browser_cookie3")
    from olsync import browsercookies

    profiles = tmp_path / "Profiles"
    for folder in ["a1b2c3.default-release", "d4e5f6.work"]:
        (profiles / folder).mkdir(parents=True)
        firefox_cookie_db(profiles / folder / "cookies.sqlite", [])
    # Only the default profile is logged in, and only in its running session
    session = {"windows": [{"cookies": [{"host": ".overleaf.com", "name": "overleaf_session2", "value": "default"}]}]}
    (profiles / "a1b2c3.default-release" / "sessionstore.js").write_text(json.dumps(session))
    use_firefox_profile(monkeypatch, str(profiles / "a1b2c3.default-release" / "cookies.sqlite"))

    store = browsercookies.open_browser("firefox", "https://www.overleaf.com")
    default, work = browsercookies.list_profiles(store)
    read = lambda profile: browsercookies.read_session_cookies(  # noqa: E731
        store, "https://www.overleaf.com", ["overleaf_session2"], profile.cookie_file
    )
    assert read(default) == {"overleaf_session2": "default"}
    assert read(work) == {}


def chrome_user_data(root, profiles, names=None, relative=("Cookies",)):
    """A Chromium user data folder with an (empty) cookie file in each profile folder, and its `Local State`"""
    for folder in profiles:
        cookie_file = root.joinpath(folder, *relative)
        cookie_file.parent.mkdir(parents=True, exist_ok=True)
        cookie_file.touch()
    if names is not None:
        info = {folder: {"name": name} for folder, name in names.items()}
        (root / "Local State").write_text(json.dumps({"profile": {"info_cache": info}}))
    return {folder: str(root.joinpath(folder, *relative)) for folder in profiles}


def test_the_session_is_found_in_another_chrome_profile(no_pyside, browsers, rsps, tmp_path):
    """The default profile is logged out (or not logged in at all), another profile has the session"""
    files = chrome_user_data(
        tmp_path / "google-chrome",
        ["Default", "Profile 1", "Profile 17"],
        names={"Default": "Personal", "Profile 1": "College", "Profile 17": "Work"},
    )
    (tmp_path / "google-chrome" / "Profile 2").mkdir()  # A profile folder without cookies
    browsers.defaults["chrome"] = files["Default"]
    browsers.stores[("chrome", files["Default"])] = [make_cookie("overleaf_session2", "expired", ".overleaf.com")]
    browsers.stores[("chrome", files["Profile 1"])] = [make_cookie("overleaf_session2", "valid", ".overleaf.com")]
    browsers.stores[("chrome", files["Profile 17"])] = [make_cookie("unrelated", "x", ".overleaf.com")]
    rsps.add(responses.GET, PROJECT_URL, status=302, headers={"Location": "/login"})
    dashboard_ok(rsps)
    auth = tmp_path / ".olauth"
    result = invoke("--browser", "chrome", "--auth-file", str(auth))
    assert result.exit_code == 0, result.output
    assert olauth.load_auth(auth)["cookies"] == {"overleaf_session2": "valid"}
    assert 'Using the Overleaf session of chrome (profile "College").' in result.output
    assert "Found" not in result.output  # Only one valid session: nothing to choose
    # Default first, then every other profile
    assert browsers.files_read == [files["Default"], files["Profile 1"], files["Profile 17"]]


def test_no_session_in_any_chrome_profile(no_pyside, browsers, tmp_path):
    files = chrome_user_data(tmp_path / "google-chrome", ["Default", "Profile 1", "Profile 2"])
    browsers.defaults["chrome"] = files["Default"]
    auth = tmp_path / ".olauth"
    result = invoke("--browser", "chrome", "--auth-file", str(auth))
    assert result.exit_code != 0
    assert "No Overleaf session found in chrome (searched its 3 profiles)" in result.output
    assert browsers.files_read == [files["Default"], files["Profile 1"], files["Profile 2"]]
    assert not auth.exists()


def test_an_unreadable_chrome_profile_does_not_stop_the_search(no_pyside, browsers, rsps, tmp_path):
    files = chrome_user_data(tmp_path / "google-chrome", ["Default", "Profile 1"])
    browsers.defaults["chrome"] = files["Default"]
    browsers.stores[("chrome", files["Default"])] = RuntimeError("database is locked")
    browsers.stores[("chrome", files["Profile 1"])] = [make_cookie("overleaf_session2", "valid", ".overleaf.com")]
    dashboard_ok(rsps)
    auth = tmp_path / ".olauth"
    result = invoke("--browser", "chrome", "--auth-file", str(auth))
    assert result.exit_code == 0, result.output
    assert 'chrome (profile "Profile 1")' in result.output  # No Local State: the folder name
    assert olauth.load_auth(auth)["cookies"] == {"overleaf_session2": "valid"}


def test_chromium_profiles_are_listed_default_first_in_numeric_order(tmp_path):
    from olsync import browsercookies

    root = tmp_path / "User Data"
    files = chrome_user_data(
        root,
        ["Profile 10", "Profile 9", "Default", "Guest Profile", "System Profile"],
        relative=("Network", "Cookies"),  # Chrome on Windows
    )
    found = browsercookies.chromium_profiles(files["Profile 9"])
    assert [profile.cookie_file for profile in found] == [files["Profile 9"], files["Default"], files["Profile 10"]]
    assert [profile.name for profile in found] == ["Profile 9", "Default", "Profile 10"]


def test_a_single_chromium_profile_or_no_profile_folders_have_no_profile_name(tmp_path):
    from olsync import browsercookies

    only_default = chrome_user_data(tmp_path / "chrome", ["Default"])["Default"]
    assert browsercookies.chromium_profiles(only_default) == [browsercookies.Profile(None, only_default)]
    # Opera keeps its cookies in the user data folder itself
    opera = tmp_path / "opera" / "Cookies"
    opera.parent.mkdir()
    opera.touch()
    assert browsercookies.chromium_profiles(str(opera)) == [browsercookies.Profile(None, str(opera))]


def dashboard_of_accounts(rsps, accounts, url=PROJECT_URL):
    """The dashboard of the account whose session cookie is sent (`accounts`: session value to email), else /login"""
    page = (FIXTURES / "dashboard_2026.html").read_text()

    def respond(request):
        cookies = request.headers.get("Cookie", "")
        for session, email in accounts.items():
            if f"={session}" in cookies:
                return 200, {}, page.replace("<head>", f'<head><meta name="ol-usersEmail" content="{email}">', 1)
        return 302, {"Location": "/login"}, ""

    rsps.add_callback(responses.GET, url, callback=respond, content_type="text/html")


@pytest.fixture
def three_chrome_profiles(browsers, tmp_path):
    """Chrome profiles Personal (Default), College and Work, each logged in to a different Overleaf account"""
    files = chrome_user_data(
        tmp_path / "google-chrome",
        ["Default", "Profile 1", "Profile 2"],
        names={"Default": "Personal", "Profile 1": "College", "Profile 2": "Work"},
    )
    browsers.defaults["chrome"] = files["Default"]
    for folder, session in [("Default", "personal"), ("Profile 1", "college"), ("Profile 2", "work")]:
        browsers.stores[("chrome", files[folder])] = [make_cookie("overleaf_session2", session, ".overleaf.com")]
    return {"personal": "me@gmail.example", "college": "me@college.example", "work": "me@work.example"}


def test_several_logged_in_profiles_let_the_user_choose(no_pyside, three_chrome_profiles, rsps, tmp_path, monkeypatch):
    dashboard_of_accounts(rsps, three_chrome_profiles)
    monkeypatch.setattr(cli, "is_interactive", lambda: True)
    auth = tmp_path / ".olauth"
    result = invoke("--browser", "chrome", "--auth-file", str(auth), input="2\n")
    assert result.exit_code == 0, result.output
    assert "Found 3 Overleaf sessions:" in result.output
    assert '1) me@gmail.example (chrome, profile "Personal")' in result.output
    assert '2) me@college.example (chrome, profile "College")' in result.output
    assert '3) me@work.example (chrome, profile "Work")' in result.output
    assert olauth.load_auth(auth)["cookies"] == {"overleaf_session2": "college"}
    assert 'Using the Overleaf session of me@college.example (chrome, profile "College").' in result.output


def test_choosing_rejects_a_number_out_of_range_and_defaults_to_the_first(
    no_pyside, three_chrome_profiles, rsps, tmp_path, monkeypatch
):
    dashboard_of_accounts(rsps, three_chrome_profiles)
    monkeypatch.setattr(cli, "is_interactive", lambda: True)
    auth = tmp_path / ".olauth"
    result = invoke("--browser", "chrome", "--auth-file", str(auth), input="7\n\n")
    assert result.exit_code == 0, result.output
    assert "7 is not in the range 1<=x<=3" in result.output
    assert olauth.load_auth(auth)["cookies"] == {"overleaf_session2": "personal"}


def test_without_a_terminal_the_first_session_is_used_and_the_others_listed(
    no_pyside, three_chrome_profiles, rsps, tmp_path, monkeypatch
):
    dashboard_of_accounts(rsps, three_chrome_profiles)
    monkeypatch.setattr(cli, "is_interactive", lambda: False)
    auth = tmp_path / ".olauth"
    result = invoke("--browser", "chrome", "--auth-file", str(auth))
    assert result.exit_code == 0, result.output
    assert "Found 3 Overleaf sessions; using the first one" in result.output
    assert "me@work.example" in result.output
    assert olauth.load_auth(auth)["cookies"] == {"overleaf_session2": "personal"}


def test_without_a_name_the_first_logged_in_browser_is_used_and_the_others_are_not_opened(
    no_pyside, browsers, rsps, tmp_path, monkeypatch
):
    """
    Opening a browser fetches its cookie key (a Keychain prompt on macOS), so the search stops at the first browser
    with a valid session; all of its profiles are still offered. The same account in two profiles is listed once.
    """
    from olsync import browsercookies

    first, second, third = browsercookies.BROWSERS[:3]
    files = chrome_user_data(tmp_path / "browser", ["Default", "Profile 1", "Profile 2"])
    browsers.defaults[second] = files["Default"]
    browsers.stores[(second, files["Default"])] = [make_cookie("overleaf_session2", "a1", ".overleaf.com")]
    browsers.stores[(second, files["Profile 1"])] = [make_cookie("overleaf_session2", "a2", ".overleaf.com")]
    browsers.stores[(second, files["Profile 2"])] = [make_cookie("overleaf_session2", "b", ".overleaf.com")]
    browsers.stores[third] = [make_cookie("overleaf_session2", "c", ".overleaf.com")]
    dashboard_of_accounts(
        rsps, {"a1": "a@example.com", "a2": "a@example.com", "b": "b@example.com", "c": "c@example.com"}
    )
    monkeypatch.setattr(cli, "is_interactive", lambda: True)
    auth = tmp_path / ".olauth"
    result = invoke("--browser", "--auth-file", str(auth), input="2\n")
    assert result.exit_code == 0, result.output
    assert "Found 2 Overleaf sessions:" in result.output
    assert f'1) a@example.com ({second}, profile "Default")' in result.output
    assert f'2) b@example.com ({second}, profile "Profile 2")' in result.output
    assert "c@example.com" not in result.output
    assert olauth.load_auth(auth)["cookies"] == {"overleaf_session2": "b"}
    # The third browser is never opened, so its key isn't fetched
    assert browsers.keys_fetched == [first, second]


@pytest.mark.parametrize("problem", ["missing folder", "read-only folder"])
def test_an_auth_file_that_cannot_be_written_is_explained(no_pyside, browsers, rsps, tmp_path, problem):
    if problem == "read-only folder" and (sys.platform == "win32" or os.geteuid() == 0):
        pytest.skip("folder permissions don't stop writing here")
    browsers.stores["chrome"] = [make_cookie("overleaf_session2", "s3cret", ".overleaf.com")]
    dashboard_ok(rsps)
    folder = tmp_path / "login"
    if problem == "read-only folder":
        folder.mkdir(mode=0o555)
    auth = folder / ".olauth"
    result = invoke("--browser", "chrome", "--auth-file", str(auth))
    assert result.exit_code == 1, result.output
    assert f"Could not save the login to `{auth}`" in result.output
    assert isinstance(result.exception, SystemExit)  # A clean error, no traceback
    assert not auth.exists()


def test_the_cookie_key_is_fetched_once_per_browser_not_per_profile(no_pyside, browsers, rsps, tmp_path):
    """
    browser_cookie3 fetches the key in the browser object's constructor; on macOS that is a Keychain prompt. All
    profiles are read with one object, so Chrome with 3 profiles asks once, not 4 times.
    """
    files = chrome_user_data(tmp_path / "google-chrome", ["Default", "Profile 1", "Profile 2"])
    browsers.defaults["chrome"] = files["Default"]
    browsers.stores[("chrome", files["Profile 2"])] = [make_cookie("overleaf_session2", "valid", ".overleaf.com")]
    dashboard_ok(rsps)
    result = invoke("--browser", "chrome", "--auth-file", str(tmp_path / ".olauth"))
    assert result.exit_code == 0, result.output
    assert browsers.keys_fetched == ["chrome"]
    assert browsers.files_read == [files["Default"], files["Profile 1"], files["Profile 2"]]
