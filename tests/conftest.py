import pytest

# The variables CI systems use to name the branch, pull request or tag of a run. bump2v
# reads them to put a detached CI checkout back on its branch; this suite's own CI sets
# some of them, so every test starts without them and sets the ones it needs.
CI_BRANCH_VARIABLES = (
    "BUMP2V_BRANCH", "GITHUB_REF_TYPE", "GITHUB_REF_NAME", "GITHUB_HEAD_REF",
    "CI_COMMIT_BRANCH", "CI_COMMIT_TAG", "CI_MERGE_REQUEST_IID", "CI_COMMIT_PULL_REQUEST",
    "BITBUCKET_BRANCH", "BITBUCKET_TAG", "BITBUCKET_PR_ID", "BRANCH_NAME", "CHANGE_ID",
    "TAG_NAME", "GIT_BRANCH", "JENKINS_URL", "BUILD_SOURCEBRANCH", "TF_BUILD",
    "SYSTEM_PULLREQUEST_PULLREQUESTID", "CIRCLE_BRANCH", "CIRCLE_TAG", "CIRCLE_PR_NUMBER",
    "BUILDKITE", "BUILDKITE_BRANCH", "BUILDKITE_TAG", "BUILDKITE_PULL_REQUEST",
    "TRAVIS_BRANCH", "TRAVIS_TAG", "TRAVIS_PULL_REQUEST", "DRONE_BRANCH", "DRONE_TAG",
    "DRONE_PULL_REQUEST",
)


@pytest.fixture(autouse=True)
def _no_ci_branch(monkeypatch):
    for name in CI_BRANCH_VARIABLES:
        monkeypatch.delenv(name, raising=False)
