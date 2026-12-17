"""Versions and update check via GitHub (issue #20), modelled on fire-elite.

At most every 6 hours the releases and the latest commits of the repository are
fetched from GitHub (no login; GitHub allows 60 requests per hour and IP, one
fetch needs up to 4). Every commit is assigned to its version, and the merge
commits give the pull requests of a version ("Changes" button on the About page).
The releases are created by .github/workflows/release.yml, their target commit is
the merge into main.

If GitHub cannot be reached, the About page shows the built-in changelog.

Installing an update from the app works only with Docker and the optional
"updater" container from docker-compose.yml (compose profile "updater"). The app
itself has no access to Docker: it only places a request file in UPDATE_DIR. The
updater looks there every 5 seconds, writes a heartbeat and runs
`docker compose pull && docker compose up -d` in the project folder. Files:
  alive       heartbeat of the updater (Unix seconds)
  request     request from the app
  started     when the updater started the update
  exitcode    result of the update (0 = success)
  update.log  output of pull and up
The desktop apps have no Docker; they only show a link to the new installer.
"""
import json
import logging
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request

logger = logging.getLogger("updates")

REPO = os.environ.get("GITHUB_REPO", "siliconserver/aviationlog")
API = os.environ.get("GITHUB_API", "https://api.github.com")
CACHE_SECONDS = 6 * 3600
CHECK_MIN_SECONDS = 60
COMMIT_PAGES = 3  # 100 commits each
PR_MERGE = re.compile(r"^Merge pull request #(\d+)")

_lock = threading.Lock()
_cache = {"fetched_at": 0.0, "data": None, "error": None}


def version_tuple(v: str):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")) or (0,)


def is_desktop() -> bool:
    return os.environ.get("AVIATIONLOG_DESKTOP") == "1"


def _get(path: str, app_version: str):
    req = urllib.request.Request(
        f"{API}{path}",
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"AviationLog/{app_version} (+https://github.com/{REPO})",
        },
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def parse(releases: list, commits: list) -> dict:
    """Turns the GitHub answers into versions with commits and pull requests."""
    releases = [r for r in releases if not r.get("draft") and not r.get("prerelease")]
    target = {r["target_commitish"]: r["tag_name"] for r in releases}
    versions, by_tag = [], {}
    for r in releases:
        v = {
            "version": r["tag_name"].lstrip("v"),
            "date": (r.get("published_at") or "")[:10],
            "url": r.get("html_url"),
            "items": [line[2:].strip() for line in (r.get("body") or "").splitlines() if line.startswith("- ")],
            "commits": [],
            "pulls": [],
            "assets": [{"name": a["name"], "url": a["browser_download_url"]} for a in r.get("assets") or []],
        }
        versions.append(v)
        by_tag[r["tag_name"]] = v
    versions.sort(key=lambda v: version_tuple(v["version"]), reverse=True)

    # Commits come newest first. Everything before the first release commit is not
    # released yet; after that every commit belongs to the release seen last.
    unreleased, current = [], None
    for c in commits:
        if c["sha"] in target:
            current = by_tag[target[c["sha"]]]
        message = (c["commit"]["message"] or "").splitlines()[0]
        entry = {
            "sha": c["sha"][:7],
            "url": c["html_url"],
            "message": message,
            "date": ((c["commit"].get("committer") or {}).get("date") or "")[:10],
            "merge": len(c.get("parents") or []) > 1,
        }
        (current["commits"] if current else unreleased).append(entry)
        m = PR_MERGE.match(message)
        if m and current is not None:
            number = int(m.group(1))
            current["pulls"].append({"number": number, "url": f"https://github.com/{REPO}/pull/{number}"})
    for v in versions:
        v["pulls"].sort(key=lambda p: p["number"])
    latest = versions[0]["version"] if versions else None
    return {"versions": versions, "unreleased": unreleased, "latest": latest}


def _fetch(app_version: str) -> dict:
    releases = _get(f"/repos/{REPO}/releases?per_page=100", app_version)
    commits = []
    for page in range(1, COMMIT_PAGES + 1):
        batch = _get(f"/repos/{REPO}/commits?sha=main&per_page=100&page={page}", app_version)
        commits.extend(batch)
        if len(batch) < 100:
            break
    return parse(releases, commits)


def refresh(app_version: str, force: bool = False):
    """Fetches again when the cache is older than 6 hours. Errors are kept,
    the last good state stays."""
    with _lock:
        if not force and time.time() - _cache["fetched_at"] < CACHE_SECONDS:
            return
        _cache["fetched_at"] = time.time()  # after an error too, next try in 6 h
    if os.environ.get("UPDATE_CHECK") == "off":
        return
    try:
        data = _fetch(app_version)
        with _lock:
            _cache["data"] = data
            _cache["error"] = None
        logger.info("Versions loaded from GitHub, latest: %s", data["latest"])
    except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError) as exc:
        with _lock:
            _cache["error"] = str(exc)
        logger.warning("Update check failed: %s", exc)


def refresh_in_background(app_version: str):
    threading.Thread(target=refresh, args=(app_version,), daemon=True).start()


def check_now(app_version: str) -> bool:
    """"Check for updates": asks GitHub right away, but at most once a minute."""
    if time.time() - _cache["fetched_at"] < CHECK_MIN_SECONDS:
        return False
    refresh(app_version, force=True)
    return True


def status(app_version: str) -> dict:
    """Installed and latest version, whether an update is there. Starts a fetch in
    the background when the cache is old, never blocks."""
    if time.time() - _cache["fetched_at"] >= CACHE_SECONDS:
        refresh_in_background(app_version)
    data = _cache["data"]
    latest = data["latest"] if data else None
    return {
        "installed": app_version,
        "latest": latest,
        "update_available": bool(latest) and version_tuple(latest) > version_tuple(app_version),
        "error": _cache["error"],
        "data": data,
        "repo": REPO,
    }


def desktop_download(data: dict | None):
    """Installer of the newest release for this system (desktop apps)."""
    if not data or not data["versions"]:
        return None
    latest = data["versions"][0]
    if sys.platform == "win32":
        suffix = "-setup.exe"
    elif sys.platform == "darwin":
        suffix = ".dmg"
    else:
        suffix = ".deb"
    for a in latest["assets"]:
        if a["name"].endswith(suffix):
            return a
    return {"name": None, "url": latest["url"]}


# ---- installing from the app (Docker with the updater container) --------------------

ALIVE_SECONDS = 30
# AVIATIONLOG_TAG from .env: with a fixed version `docker compose pull` gets nothing newer
PINNED_TAG = os.environ.get("AVIATIONLOG_TAG", "").strip()


def update_dir() -> str:
    return os.environ.get("UPDATE_DIR") or os.path.join(os.environ.get("DATA_DIR", "/data"), "update")


def _path(name: str) -> str:
    return os.path.join(update_dir(), name)


def _read_int(name: str):
    try:
        with open(_path(name), encoding="utf-8") as f:
            return int(f.read().strip().split()[0])
    except (OSError, ValueError, IndexError):
        return None


def _mtime(name: str):
    try:
        return os.path.getmtime(_path(name))
    except OSError:
        return None


def updater_alive(now: float | None = None) -> bool:
    alive = _read_int("alive")
    return alive is not None and abs((now or time.time()) - alive) < ALIVE_SECONDS


def pinned_version():
    """AVIATIONLOG_TAG if it holds a fixed version (not latest/main)."""
    return PINNED_TAG if PINNED_TAG and PINNED_TAG not in ("latest", "main") else None


def install_status() -> dict:
    """state None (never ran), requested, running, ok or failed."""
    now = time.time()
    state, since = None, None
    if os.path.exists(_path("request")):
        state, since = "requested", _mtime("request")
    elif os.path.exists(_path("exitcode")):
        state = "ok" if _read_int("exitcode") == 0 else "failed"
        since = _mtime("exitcode")
    elif os.path.exists(_path("started")):
        state, since = "running", _read_int("started") or _mtime("started")
        if since and now - since > 1800:
            state = "failed"  # no result after 30 minutes
    log = ""
    if state in ("ok", "failed", "running"):
        try:
            with open(_path("update.log"), encoding="utf-8", errors="replace") as f:
                log = "".join(f.readlines()[-40:]).strip()
        except OSError:
            pass
    return {"updater": updater_alive(now), "state": state, "since": since, "log": log,
            "pinned": pinned_version()}


def request_install(version: str = "") -> str:
    """Asks the updater for an update. Returns a message key."""
    if not updater_alive():
        return "update_no_updater"
    if install_status()["state"] in ("requested", "running"):
        return "update_running"
    os.makedirs(update_dir(), exist_ok=True)
    tmp = _path("request.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(f"{int(time.time())} {version}\n")
    os.replace(tmp, _path("request"))
    logger.info("Update requested (latest version on GitHub: %s)", version or "unknown")
    return "update_requested"
