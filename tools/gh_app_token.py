#!/usr/bin/env python3
"""GitHub App identity for agents: installation tokens for `gh` and git, without touching the
user's own credentials.

The agent acts on GitHub as the App's bot (`<slug>[bot]`), so the evidence gate can tell its
label events from a person's (`AGENT_LOGINS`), and the App installation's repository list fences
what the agent can reach. Installation tokens last one hour; this tool mints them from the App's
private key, caches them (0600) and refreshes them ten minutes before they expire, so a run can
last any length of time.

Configuration (environment wins over the file):
  AGENTIC_APP_ID               App ID (number on the App's General page) or Client ID (Iv…)
  AGENTIC_APP_INSTALLATION_ID  optional; found automatically when the App has one installation
  AGENTIC_APP_KEY              private key path (default ~/.config/agentic-sdlc/github-app.pem)
  AGENTIC_APP_CONFIG           config file (default ~/.config/agentic-sdlc/github-app.json):
                               {"app_id": "...", "installation_id": "...", "key": "..."}
  AGENTIC_APP_CACHE            cache dir (default ~/.cache/agentic-sdlc)

Commands:
  token                 print a valid installation token
  info                  App, bot login and the repositories the installation can reach (no token)
  setup-clone DIR       make one clone push/pull as the App: repo-local credential helper that
                        replaces any inherited helper (keychain etc.), bot commit identity
  clone URL DIR         git clone as the App, then setup-clone
  shim DIR              write DIR/gh: runs the real gh with a fresh GH_TOKEN on every call; put
                        DIR first on PATH in the agent's environment
  git-credential OP     git credential-helper protocol (used by setup-clone)

Needs `openssl` on PATH (RS256 signing); otherwise standard library only.
"""
from __future__ import annotations

import argparse
import base64
import calendar
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

API = os.environ.get("GITHUB_API_URL", "https://api.github.com")
REFRESH_MARGIN = 600  # seconds before expiry at which a cached token is replaced


def _cfg() -> dict:
    path = Path(os.environ.get("AGENTIC_APP_CONFIG", "~/.config/agentic-sdlc/github-app.json")).expanduser()
    c = json.loads(path.read_text()) if path.exists() else {}
    c = {
        "app_id": os.environ.get("AGENTIC_APP_ID") or c.get("app_id"),
        "installation_id": os.environ.get("AGENTIC_APP_INSTALLATION_ID") or c.get("installation_id"),
        "key": os.environ.get("AGENTIC_APP_KEY") or c.get("key") or "~/.config/agentic-sdlc/github-app.pem",
    }
    if not c["app_id"]:
        raise SystemExit("gh_app_token: set AGENTIC_APP_ID or app_id in the config file")
    c["app_id"], c["key"] = str(c["app_id"]), Path(c["key"]).expanduser()
    if not c["key"].exists():
        raise SystemExit(f"gh_app_token: private key not found: {c['key']}")
    return c


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def app_jwt(app_id: str, key: Path, now: int | None = None) -> str:
    now = int(time.time()) if now is None else now
    head = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64(json.dumps({"iat": now - 60, "exp": now + 540, "iss": app_id}, separators=(",", ":")).encode())
    signing_input = f"{head}.{body}".encode()
    r = subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(key)], input=signing_input, capture_output=True)
    if r.returncode != 0:
        raise SystemExit(f"gh_app_token: openssl signing failed: {r.stderr.decode().strip()}")
    return f"{head}.{body}.{_b64(r.stdout)}"


def _api(method: str, path: str, bearer: str) -> object:
    req = urllib.request.Request(API + path, method=method, headers={
        "Authorization": f"Bearer {bearer}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "agentic-sdlc-gh-app-token",
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = resp.read()
    except urllib.error.HTTPError as e:
        raise SystemExit(f"gh_app_token: {method} {path}: HTTP {e.code} {e.read().decode(errors='replace')[:200]}")
    return json.loads(data) if data else None


def installation_id(c: dict, jwt: str) -> str:
    if c["installation_id"]:
        return str(c["installation_id"])
    inst = _api("GET", "/app/installations", jwt)
    if len(inst) != 1:
        raise SystemExit(f"gh_app_token: App has {len(inst)} installations; set AGENTIC_APP_INSTALLATION_ID")
    return str(inst[0]["id"])


def _parse_time(s: str) -> int:
    return calendar.timegm(time.strptime(s, "%Y-%m-%dT%H:%M:%SZ"))


def token(c: dict | None = None, now: float | None = None) -> str:
    c = c or _cfg()
    now = time.time() if now is None else now
    cache_dir = Path(os.environ.get("AGENTIC_APP_CACHE", "~/.cache/agentic-sdlc")).expanduser()
    cache = cache_dir / f"app-{c['app_id']}-{c['installation_id'] or 'auto'}.json"
    if cache.exists():
        try:
            t = json.loads(cache.read_text())
            if t["expires_at"] - now > REFRESH_MARGIN:
                return t["token"]
        except (ValueError, KeyError):
            pass
    jwt = app_jwt(c["app_id"], c["key"])
    r = _api("POST", f"/app/installations/{installation_id(c, jwt)}/access_tokens", jwt)
    t = {"token": r["token"], "expires_at": _parse_time(r["expires_at"])}
    cache_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=cache_dir)  # 0600; rename is atomic, so concurrent callers are safe
    with os.fdopen(fd, "w") as f:
        json.dump(t, f)
    os.replace(tmp, cache)
    return t["token"]


def bot_identity(c: dict) -> tuple[str, str]:
    app = _api("GET", "/app", app_jwt(c["app_id"], c["key"]))
    login = f"{app['slug']}[bot]"
    user = _api("GET", f"/users/{urllib.request.quote(login)}", token(c))
    return login, f"{user['id']}+{login}@users.noreply.github.com"


def _self_cmd() -> str:
    return f"{shlex.quote(sys.executable)} {shlex.quote(str(Path(__file__).resolve()))}"


def _helper_args() -> list[str]:
    # the empty value resets helpers inherited from global/system config (e.g. osxkeychain)
    return ["-c", "credential.helper=", "-c", f"credential.helper=!{_self_cmd()} git-credential"]


def setup_clone(d: Path, c: dict | None = None) -> None:
    c = c or _cfg()
    run = lambda *a: subprocess.run(["git", "-C", str(d), "config", "--local", *a], check=True)
    subprocess.run(["git", "-C", str(d), "config", "--local", "--unset-all", "credential.helper"],
                   capture_output=True)
    run("--add", "credential.helper", "")
    run("--add", "credential.helper", f"!{_self_cmd()} git-credential")
    name, email = bot_identity(c)
    run("user.name", name)
    run("user.email", email)


def cmd_git_credential(op: str) -> None:
    if op != "get":
        return  # nothing to store or erase: tokens come from the App key
    fields = dict(l.split("=", 1) for l in sys.stdin.read().splitlines() if "=" in l)
    if fields.get("host") != "github.com":
        return
    print("username=x-access-token")
    print(f"password={token()}")


def cmd_shim(d: Path) -> None:
    d.mkdir(parents=True, exist_ok=True)
    shim = d / "gh"
    path = os.pathsep.join(p for p in os.environ.get("PATH", "").split(os.pathsep)
                           if p and Path(p).resolve() != d.resolve())
    real = shutil.which("gh", path=path)
    if not real:
        raise SystemExit("gh_app_token: gh not found on PATH")
    shim.write_text("#!/bin/sh\n"
                    "# agentic-sdlc: gh as the GitHub App (fresh installation token per call)\n"
                    f'GH_TOKEN="$({_self_cmd()} token)" || exit 1\n'
                    f'export GH_TOKEN\nexec {shlex.quote(real)} "$@"\n')
    shim.chmod(0o755)
    print(shim)


def cmd_info() -> None:
    c = _cfg()
    jwt = app_jwt(c["app_id"], c["key"])
    app = _api("GET", "/app", jwt)
    inst = installation_id(c, jwt)
    repos = _api("GET", "/installation/repositories?per_page=100", token(c))
    print(json.dumps({
        "app_id": app["id"], "slug": app["slug"], "bot_login": f"{app['slug']}[bot]",
        "installation_id": int(inst), "permissions": app["permissions"],
        "repositories": sorted(r["full_name"] for r in repos["repositories"]),
    }, indent=2))


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("token")
    sub.add_parser("info")
    p = sub.add_parser("setup-clone"); p.add_argument("dir")
    p = sub.add_parser("clone"); p.add_argument("url"); p.add_argument("dir")
    p = sub.add_parser("shim"); p.add_argument("dir")
    p = sub.add_parser("git-credential"); p.add_argument("op")
    a = ap.parse_args(argv)
    if a.cmd == "token":
        print(token())
    elif a.cmd == "info":
        cmd_info()
    elif a.cmd == "setup-clone":
        setup_clone(Path(a.dir))
    elif a.cmd == "clone":
        subprocess.run(["git", *_helper_args(), "clone", "--quiet", a.url, a.dir], check=True)
        setup_clone(Path(a.dir))
    elif a.cmd == "shim":
        cmd_shim(Path(a.dir).expanduser())
    elif a.cmd == "git-credential":
        cmd_git_credential(a.op)


if __name__ == "__main__":
    main()
