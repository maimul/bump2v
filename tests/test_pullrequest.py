import pytest

from bump2v import pullrequest


@pytest.mark.parametrize("url, repo", [
    ("https://github.com/owner/repo.git", "owner/repo"),
    ("https://x-access-token:abc@github.com/owner/repo", "owner/repo"),
    ("git@github.com:owner/repo.git", "owner/repo"),
    ("ssh://git@github.com/owner/repo.git", "owner/repo"),
    ("/tmp/somewhere", None),
])
def test_github_repo_from_the_remote_url(url, repo):
    assert pullrequest.github_repo(url) == repo


@pytest.mark.parametrize("url, host", [
    ("https://github.com/o/r.git", "github"),
    ("git@github.com:o/r.git", "github"),
    ("https://acme.ghe.com/o/r.git", "github"),
    ("https://gitlab.com/o/r.git", "gitlab"),
    ("git@gitlab.example.com:o/r.git", "gitlab"),
    ("https://bitbucket.org/o/r.git", None),
    ("/srv/git/r.git", None),
])
def test_host_from_the_remote_url(url, host):
    assert pullrequest.host(url) == host


def test_where_the_ci_runs_doesnt_decide(monkeypatch):
    # A GitHub Actions job that pushes to another remote must not open a pull request
    # on the workflow's own repository.
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_REPOSITORY", "someone/workflow-repo")
    assert pullrequest.host("/srv/git/r.git") is None
    assert pullrequest.host("https://gitlab.com/o/r.git") == "gitlab"


def test_self_hosted_servers(monkeypatch):
    monkeypatch.setenv("GITHUB_SERVER_URL", "https://git.example.com")
    assert pullrequest.host("https://git.example.com/o/r.git") == "github"
    monkeypatch.delenv("GITHUB_SERVER_URL")
    monkeypatch.setenv("CI_SERVER_HOST", "code.example.com")
    assert pullrequest.host("git@code.example.com:o/r.git") == "gitlab"


@pytest.mark.parametrize("value, host", [("github", "github"), ("GitLab", "gitlab"), ("none", None)])
def test_bump2v_host_overrides(monkeypatch, value, host):
    monkeypatch.setenv("BUMP2V_HOST", value)
    assert pullrequest.host("https://github.com/o/r.git") == host


def test_gitlab_push_options():
    assert pullrequest.gitlab_push_options("main", "Release 1.2.0") == [
        "-o", "merge_request.create", "-o", "merge_request.target=main",
        "-o", "merge_request.title=Release 1.2.0", "-o", "merge_request.remove_source_branch"]


@pytest.mark.parametrize("url, env, api", [
    ("https://github.com/o/r.git", {}, "https://api.github.com"),
    ("git@acme.ghe.com:o/r.git", {}, "https://api.acme.ghe.com"),
    # GitHub Actions on a GitHub Enterprise Server sets both.
    ("https://git.example.com/o/r.git", {"GITHUB_SERVER_URL": "https://git.example.com",
                                         "GITHUB_API_URL": "https://git.example.com/api/v3"},
     "https://git.example.com/api/v3"),
    # Actions on github.com, releasing a repository on another host: not api.github.com.
    ("git@acme.ghe.com:o/r.git", {"GITHUB_SERVER_URL": "https://github.com",
                                  "GITHUB_API_URL": "https://api.github.com"}, "https://api.acme.ghe.com"),
])
def test_the_api_belongs_to_the_remote_host(monkeypatch, url, env, api):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert pullrequest.github_api(url) == api


def test_an_unknown_github_host_gets_no_token(monkeypatch):
    monkeypatch.setenv("BUMP2V_HOST", "github")
    monkeypatch.setenv("GITHUB_SERVER_URL", "https://github.com")
    monkeypatch.setenv("GITHUB_API_URL", "https://api.github.com")
    with pytest.raises(pullrequest.HostError, match="isn't sent anywhere"):
        pullrequest.github_api("https://git.example.com/o/r.git")
