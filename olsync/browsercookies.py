"""Browser session reuse"""

##################################################
# MIT License
##################################################
# File: browsercookies.py
# Description: Reads the Overleaf session cookies from a browser that is logged in (`ols login --browser`)
# Author: Moritz Glöckl
# License: MIT
##################################################

import json
import os
from collections import namedtuple
from urllib.parse import urlsplit

# Browsers that can be read, in the order `ols login --browser` (without a name) tries them; the names are the
# functions of browser_cookie3
BROWSERS = [
    "chrome",
    "firefox",
    "edge",
    "brave",
    "chromium",
    "vivaldi",
    "opera",
    "opera_gx",
    "arc",
    "librewolf",
    "safari",
]

# browser_cookie3's class of each browser; an instance's `cookie_file` is the cookie file it reads by default
BROWSER_CLASSES = {
    "chrome": "Chrome",
    "firefox": "Firefox",
    "edge": "Edge",
    "brave": "Brave",
    "chromium": "Chromium",
    "vivaldi": "Vivaldi",
    "opera": "Opera",
    "opera_gx": "OperaGX",
    "arc": "Arc",
    "librewolf": "LibreWolf",
    "safari": "Safari",
}

Profile = namedtuple("Profile", ["name", "cookie_file"])
Profile.__doc__ = """A browser profile: its name as the browser shows it (None if the browser has only one profile) and
its cookie file (None for browser_cookie3's default)"""

MISSING_LIBRARY_MESSAGE = (
    'Logging in with a browser\'s session needs browser-cookie3. Install it with: pip install "overleaf-sync[browser]"'
    "\nAlternatively, copy the session cookie yourself: ols login --cookie"
)


class MissingLibraryError(Exception):
    """browser-cookie3 (the `browser` extra) is not installed"""


class BrowserReadError(Exception):
    """The browser's cookie store could not be read (not installed, locked, or its cookies can't be decrypted)"""


def domain_matches(cookie_domain, host):
    """True if a cookie set for `cookie_domain` (e.g. `.overleaf.com`) is sent to `host` (e.g. `www.overleaf.com`)"""
    domain = cookie_domain.lstrip(".").lower()
    return host == domain or host.endswith("." + domain)


def load_library():
    try:
        import browser_cookie3
    except ImportError as e:
        if e.name != "browser_cookie3":
            raise
        raise MissingLibraryError(MISSING_LIBRARY_MESSAGE) from None
    return browser_cookie3


def split_chromium_cookie_file(cookie_file):
    """
    Split a Chromium cookie file into the browser's user data folder, the profile folder and the path inside it
    (`<user data>/<profile>/Cookies`, or `<profile>/Network/Cookies` on Windows)
    Returns: (user data folder, profile folder name, path inside the profile folder)
    """
    profile_dir, relative = os.path.split(cookie_file)
    if os.path.basename(profile_dir) == "Network":
        profile_dir, network = os.path.split(profile_dir)
        relative = os.path.join(network, relative)
    user_data_dir, folder = os.path.split(profile_dir)
    return user_data_dir, folder, relative


def is_chromium_profile_folder(folder):
    return folder == "Default" or folder.startswith("Profile ")


def profile_sort_key(folder):
    """`Default` first, then `Profile <n>` by n (so `Profile 10` comes after `Profile 9`)"""
    number = folder.removeprefix("Profile ")
    return (0, 0, "") if folder == "Default" else (1, int(number), "") if number.isdigit() else (2, 0, folder)


def chromium_profile_names(user_data_dir):
    """The names the browser shows for its profile folders, from its `Local State` file (empty if unreadable)"""
    try:
        with open(os.path.join(user_data_dir, "Local State"), encoding="utf-8") as f:
            info = json.load(f)["profile"]["info_cache"]
        return {folder: profile["name"] for folder, profile in info.items() if profile.get("name")}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def chromium_profiles(cookie_file):
    """
    All profiles of a Chromium-based browser, given the cookie file of one of them: the `Default` and `Profile <n>`
    folders of its user data folder. Browsers without profile folders (e.g. Opera) have just the one profile.
    Returns: list of Profile, the one of `cookie_file` first
    """
    user_data_dir, folder, relative = split_chromium_cookie_file(cookie_file)
    if not is_chromium_profile_folder(folder):
        return [Profile(None, cookie_file)]
    folders = sorted(
        (
            entry
            for entry in os.listdir(user_data_dir)
            if is_chromium_profile_folder(entry) and os.path.isfile(os.path.join(user_data_dir, entry, relative))
        ),
        key=profile_sort_key,
    )
    folders = [folder] + [entry for entry in folders if entry != folder]
    if len(folders) == 1:
        return [Profile(None, cookie_file)]
    names = chromium_profile_names(user_data_dir)
    return [Profile(names.get(entry, entry), os.path.join(user_data_dir, entry, relative)) for entry in folders]


def firefox_profiles(cookie_file):
    """
    All profiles of a Firefox-based browser, given the cookie file of one of them: the folders next to its profile
    folder that have a `cookies.sqlite` (`<profiles>/<random>.<name>/cookies.sqlite`)
    Returns: list of Profile, the one of `cookie_file` first
    """
    profile_dir = os.path.dirname(cookie_file)
    profiles_dir = os.path.dirname(profile_dir)
    folders = sorted(
        entry
        for entry in os.listdir(profiles_dir)
        if os.path.isfile(os.path.join(profiles_dir, entry, "cookies.sqlite"))
    )
    folders = [os.path.basename(profile_dir)] + [entry for entry in folders if entry != os.path.basename(profile_dir)]
    if len(folders) == 1:
        return [Profile(None, cookie_file)]
    return [Profile(entry.split(".", 1)[-1], os.path.join(profiles_dir, entry, "cookies.sqlite")) for entry in folders]


def open_browser(browser, server):
    """
    Create the one browser_cookie3 object of a browser that all its profiles are read with. Its constructor fetches
    the key the cookies are encrypted with (macOS: from the Keychain, which may ask the user; Windows: DPAPI; Linux:
    the keyring), so it must run only once per browser.
    Params: browser (a name from BROWSERS), server (base URL; only cookies of its domain are read)
    Returns: the browser_cookie3 object, for list_profiles and read_session_cookies
    Raises: MissingLibraryError, BrowserReadError if the browser isn't installed or its key can't be fetched
    """
    browser_cookie3 = load_library()
    try:
        return getattr(browser_cookie3, BROWSER_CLASSES[browser])(domain_name=domain_filter(server))
    except Exception as e:  # BrowserCookieError (not installed), but also e.g. OS keyring errors
        raise BrowserReadError(str(e) or type(e).__name__) from e


def domain_filter(server):
    """
    The domain browser_cookie3 should read cookies of. It filters by substring: "overleaf.com" also finds cookies for
    ".overleaf.com" when the server is www.overleaf.com. Cookies of lookalike domains are dropped by domain_matches.
    """
    return urlsplit(server).hostname.lower().removeprefix("www.")


def list_profiles(store):
    """
    The profiles of a browser, the one browser_cookie3 reads by default first (Chromium: `Default`; Firefox: the
    default profile)
    Params: store (from open_browser)
    Returns: list of Profile
    """
    cookie_file = getattr(store, "cookie_file", None)  # Safari has one cookie file per user and no `cookie_file`
    if not cookie_file:
        return [Profile(None, None)]
    try:
        if hasattr(store, "session_file"):  # Firefox-based
            return firefox_profiles(cookie_file)
        return chromium_profiles(cookie_file)
    except OSError:
        return [Profile(None, cookie_file)]


def point_at_profile(store, cookie_file):
    """
    Make the browser_cookie3 object read another profile. Its `load()` reads `cookie_file`; Firefox-based browsers
    also read the profile's session store (cookies of the running session), whose paths their constructor derives
    from the cookie file, so they are moved along. Otherwise the session cookies of the default profile would be
    mixed into another profile's.
    """
    store.cookie_file = cookie_file
    if hasattr(store, "session_file"):
        profile_dir = os.path.dirname(cookie_file)
        store.session_file = os.path.join(profile_dir, "sessionstore.js")
        store.session_file_lz4 = os.path.join(profile_dir, "sessionstore-backups", "recovery.jsonlz4")


def read_session_cookies(store, server, cookie_names, cookie_file=None):
    """
    Read the session cookies of an Overleaf server from one profile of a browser. Only cookies of the server's domain
    are requested from the browser (see open_browser), and only the given, unexpired ones are returned.
    Params: store (from open_browser), server (base URL), cookie_names (names of the cookies to return),
            cookie_file (a profile's cookie file, see list_profiles; None for the one the store reads by default)
    Returns: dict of cookie name to value, empty if the profile has no session for the server
    Raises: BrowserReadError if the profile's cookies can't be read
    """
    host = urlsplit(server).hostname.lower()
    try:
        if cookie_file is not None:
            point_at_profile(store, cookie_file)
        cookies = list(store.load())
    except Exception as e:  # BrowserCookieError, but also e.g. sqlite3 or decryption errors
        raise BrowserReadError(str(e) or type(e).__name__) from e
    return {
        cookie.name: cookie.value
        for cookie in cookies
        if cookie.name in cookie_names and domain_matches(cookie.domain, host) and not cookie.is_expired()
    }
