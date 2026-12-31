"""Open or update the pull request that proposes a release (`bump2v release <part> --pr`).

For branches nobody may push to: the version commit goes to a branch of its own,
bump2v/release-<base>, and a pull request proposes it. Merging it is the release; the next
run on the base branch tags the merged version (bump2v/__main__.py does that part).

GitHub through its REST API (a token from GITHUB_TOKEN, GH_TOKEN or `gh auth token`),
GitLab through push options, so no API call. Which host it is comes from the remote's URL.
Standard library only.
"""
import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request

RELEASE_BRANCH = "bump2v/release-{base}"


class HostError(Exception):
    def __init__(self, message, hint=None):
        super().__init__(message)
        self.message, self.hint = message, hint


def host(remote_url):
    """github, gitlab or None for the remote that gets the release branch: from its URL, never
    from where the CI runs (a GitHub Actions job can push to another host). GITHUB_SERVER_URL
    and CI_SERVER_HOST name self-hosted servers; BUMP2V_HOST (github, gitlab, none) overrides."""
    forced = os.environ.get("BUMP2V_HOST", "").strip().lower()
    if forced:
        return forced if forced in ("github", "gitlab") else None
    name = _host_name(remote_url)
    if not name:
        return None
    github_server = _host_name(os.environ.get("GITHUB_SERVER_URL", ""))
    if name == "github.com" or name.endswith(".ghe.com") or (github_server and name == github_server):
        return "github"
    gitlab_server = os.environ.get("CI_SERVER_HOST", "").lower()
    if name == "gitlab.com" or "gitlab" in name or (gitlab_server and name == gitlab_server):
        return "gitlab"
    return None


def _host_name(url):
    url = url or ""
    match = re.match(r"^[\w.-]+@([\w.-]+):", url)  # git@github.com:owner/repo.git
    if match:
        return match.group(1).lower()
    return (urllib.parse.urlsplit(url).hostname or "").lower()


def github_repo(remote_url):
    """owner/repo for a GitHub remote, from its URL (else GITHUB_REPOSITORY)."""
    url = remote_url or ""
    match = re.match(r"^[\w.-]+@[\w.-]+:(?P<path>.+)$", url)
    if match:
        path = match.group("path")
    elif urllib.parse.urlsplit(url).netloc:
        path = urllib.parse.urlsplit(url).path
    else:
        return os.environ.get("GITHUB_REPOSITORY")  # a local path (BUMP2V_HOST=github)
    parts = [p for p in path.strip("/").removesuffix(".git").split("/") if p]
    return "/".join(parts[-2:]) if len(parts) >= 2 else None


def github_api(remote_url):
    """The API for the remote's host, so the token only ever goes to that host:
    api.github.com, api.<name>.ghe.com, or GITHUB_API_URL (GitHub Actions sets it, and it
    names a GitHub Enterprise Server) unless that belongs to another server."""
    name = _host_name(remote_url)
    configured = os.environ.get("GITHUB_API_URL", "").rstrip("/")
    server = _host_name(os.environ.get("GITHUB_SERVER_URL", ""))
    if configured and (not name or not server or name == server):
        return configured
    if name == "github.com":
        return "https://api.github.com"
    if name.endswith(".ghe.com"):
        return f"https://api.{name}"
    raise HostError(f"Can't tell which GitHub API serves {name or remote_url}, so the token "
                    "isn't sent anywhere.",
                    hint="Set GITHUB_API_URL to its API (for GitHub Enterprise Server: "
                         "https://<host>/api/v3).")


def gitlab_push_options(base, title):
    """The push options that make GitLab open (or keep) the merge request."""
    return ["-o", "merge_request.create", "-o", f"merge_request.target={base}",
            "-o", f"merge_request.title={title}", "-o", "merge_request.remove_source_branch"]


def _token(hostname=""):
    for name in ("GITHUB_TOKEN", "GH_TOKEN"):
        if os.environ.get(name):
            return os.environ[name]
    if shutil.which("gh"):
        # gh's login for the remote's host, never another host's.
        gh = subprocess.run(["gh", "auth", "token"] + (["--hostname", hostname] if hostname else []),
                            capture_output=True, text=True, encoding="utf-8", errors="replace")
        if gh.returncode == 0 and gh.stdout.strip():
            return gh.stdout.strip()
    return None


def _request(method, url, token, data=None):
    request = urllib.request.Request(
        url, method=method,
        data=json.dumps(data).encode("utf-8") if data is not None else None,
        headers={"Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}",
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "bump2v"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            text = response.read().decode("utf-8")
            return json.loads(text) if text else None
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        try:
            said = json.loads(body).get("message") or body
        except ValueError:
            said = body
        raise HostError(f"GitHub answered {e.code} to {method} {urllib.parse.urlsplit(url).path}: {said}",
                        hint=_github_hint(e.code, said)) from e
    except urllib.error.URLError as e:
        raise HostError(f"Couldn't reach the GitHub API ({e.reason}).",
                        hint="Check the network, or GITHUB_API_URL on GitHub Enterprise.") from e


def _github_hint(code, said):
    if "not permitted to create or approve pull requests" in said:
        return ("Let workflows open pull requests: Settings > Actions > General > Workflow "
                "permissions > Allow GitHub Actions to create and approve pull requests. Or "
                "pass a GitHub App or personal token (the action's token input).")
    if code in (401, 403, 404):
        return ("The token needs to open pull requests: in GitHub Actions, permissions: "
                "contents: write and pull-requests: write; elsewhere a token with repo access "
                "in GITHUB_TOKEN or GH_TOKEN.")
    return None


def open_github(remote_url, head, base, title, body):
    """Open the release pull request, or update the open one. Returns {"url", "number", "created"}."""
    repo = github_repo(remote_url)
    if not repo:
        raise HostError(f"Can't tell the GitHub repository from the remote URL ({remote_url}).",
                        hint="Set GITHUB_REPOSITORY=owner/repo.")
    api = github_api(remote_url)
    token = _token(_host_name(remote_url))
    if not token:
        raise HostError(
            "No GitHub token, so the pull request can't be opened (the release branch is pushed).",
            hint="Set GITHUB_TOKEN or GH_TOKEN (in GitHub Actions: GITHUB_TOKEN: "
                 "${{ github.token }}), or sign in with `gh auth login`.")
    owner = repo.split("/")[0]
    query = urllib.parse.urlencode({"state": "open", "head": f"{owner}:{head}", "base": base})
    existing = _request("GET", f"{api}/repos/{repo}/pulls?{query}", token) or []
    if existing:
        pull = existing[0]
        changed = pull.get("title") != title or (pull.get("body") or "") != body
        if changed:
            _request("PATCH", f"{api}/repos/{repo}/pulls/{pull['number']}", token,
                     {"title": title, "body": body})
        return {"url": pull.get("html_url"), "number": pull.get("number"), "created": False,
                "updated": changed}
    pull = _request("POST", f"{api}/repos/{repo}/pulls", token,
                    {"title": title, "head": head, "base": base, "body": body})
    return {"url": pull.get("html_url"), "number": pull.get("number"), "created": True,
            "updated": False}
