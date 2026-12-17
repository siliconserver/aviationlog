"""Issue #20 (About page, versions, updater) and issue #23 (profile, menu)."""
import io
import os
import time

from PIL import Image

import models
import updates


def _release(tag, sha, body="- something", assets=()):
    return {"tag_name": tag, "target_commitish": sha, "published_at": "2026-12-17T10:00:00Z",
            "html_url": f"https://github.com/x/releases/tag/{tag}", "body": body, "draft": False,
            "assets": [{"name": n, "browser_download_url": f"https://dl/{n}"} for n in assets]}


def _commit(sha, message, merge=False):
    return {"sha": sha, "html_url": f"https://github.com/x/commit/{sha}",
            "commit": {"message": message, "committer": {"date": "2026-12-17T10:00:00Z"}},
            "parents": [{}, {}] if merge else [{}]}


def test_parse_assigns_commits_and_pull_requests():
    releases = [_release("v0.2", "m2", assets=["AviationLog-0.2-windows-x64-setup.exe", "aviationlog_0.2_amd64.deb"]),
                _release("v0.1", "m1")]
    commits = [
        _commit("c3", "work in progress"),
        _commit("m2", "Merge pull request #13 from x/y", merge=True),
        _commit("c2", "feature"),
        _commit("m12", "Merge pull request #12 from x/y", merge=True),
        _commit("m1", "Merge pull request #11 from x/y", merge=True),
        _commit("c1", "first"),
    ]
    data = updates.parse(releases, commits)
    assert data["latest"] == "0.2"
    v2, v1 = data["versions"]
    assert [p["number"] for p in v2["pulls"]] == [12, 13]
    assert [p["number"] for p in v1["pulls"]] == [11]
    assert [c["sha"] for c in data["unreleased"]] == ["c3"]
    assert updates.desktop_download(data)["url"].startswith("https://dl/")


def test_about_page_folds_versions_and_links_issues(client, db, monkeypatch):
    data = updates.parse([_release("v0.8", "m2"), _release("v0.7.1", "m1")],
                         [_commit("m2", "Merge pull request #24 from x/y", merge=True),
                          _commit("m1", "Merge pull request #22 from x/y", merge=True)])
    monkeypatch.setitem(updates._cache, "data", data)
    monkeypatch.setitem(updates._cache, "fetched_at", time.time())
    html = client.get("/about").text
    assert html.count("<details class=\"version\" open>") == 1  # only the installed (newest) version
    assert "https://github.com/siliconserver/aviationlog/pull/24" in html
    assert 'href="https://github.com/siliconserver/aviationlog/issues/15"' in html  # (Issue #15) in 0.5
    assert "/admin/update/check" in html


def test_update_install_needs_updater(client, db, monkeypatch, tmp_path):
    monkeypatch.setenv("UPDATE_DIR", str(tmp_path))
    data = updates.parse([_release("v99.0", "m9")], [])
    monkeypatch.setitem(updates._cache, "data", data)
    monkeypatch.setitem(updates._cache, "fetched_at", time.time())
    client.post("/admin/update/install")
    assert not (tmp_path / "request").exists()  # no updater running
    (tmp_path / "alive").write_text(str(int(time.time())))
    html = client.get("/about").text
    assert "/admin/update/install" in html
    client.post("/admin/update/install")
    assert (tmp_path / "request").read_text().split()[1] == "99.0"
    assert client.get("/admin/update/status").json()["state"] == "requested"


def test_profile_name_username_and_avatar(client, db):
    client.post("/profile/name", data={"first_name": " Christian ", "last_name": "Muster"})
    html = client.get("/").text
    assert 'class="nav-user-text">Christian<' in html
    assert "ADMIN admin" in html  # role only in the tooltip
    assert 'class="role-badge"' not in html

    client.post("/admin/users/new", data={"username": "other", "password": "other-pass"})
    client.post("/profile/username", data={"username": "OTHER"})
    db.expire_all()
    assert db.query(models.User).filter_by(id=1).one().username == "admin"
    client.post("/profile/username", data={"username": "spotter"})
    client.get("/logout")
    assert client.post("/login", data={"username": "spotter", "password": "admin-password"}).status_code == 200

    buf = io.BytesIO()
    Image.new("RGB", (800, 400), "red").save(buf, "PNG")
    client.post("/profile/avatar", files={"file": ("me.png", buf.getvalue(), "image/png")})
    db.expire_all()
    me = db.query(models.User).filter_by(username="spotter").one()
    assert me.avatar_url and me.avatar_url in client.get("/").text
    r = client.get(me.avatar_url)
    assert r.headers["content-type"] == "image/jpeg"
    assert Image.open(io.BytesIO(r.content)).size == (256, 256)

    client.post("/profile/avatar", files={"file": ("x.png", b"not an image", "image/png")})
    client.post("/profile/avatar/delete")
    db.expire_all()
    me = db.query(models.User).filter_by(username="spotter").one()
    assert me.avatar_url is None and me.avatar_version < 0
    assert client.get("/avatar/%d" % me.id).status_code == 404
