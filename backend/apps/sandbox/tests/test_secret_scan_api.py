"""
API tests for secret scanning in the sandbox (#3551): the simulated pre-commit
hook, the filter-repo simulator, the project export and the command verifier.
Synthetic tokens are built at runtime.
"""

import io
import zipfile

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.sandbox.models import Project, ProjectFile, SandboxExecutionLog
from apps.sandbox.verifier import SandboxVerifier

User = get_user_model()

TOKEN = "ghp_" + "C" * 36
SCAN_URL = "/api/sandbox/secret-scan/"
FILTER_REPO_URL = "/api/sandbox/filter-repo/"
VERIFY_URL = "/api/sandbox/verify/"


@pytest.fixture
def learner(db):
    return User.objects.create_user(username="learner", password="pw-for-tests")


@pytest.fixture
def anon_client(db):
    return APIClient()


@pytest.fixture
def learner_client(learner):
    api = APIClient()
    api.force_authenticate(user=learner)
    return api


def leaky_diff():
    return (
        "diff --git a/app.py b/app.py\n"
        "--- a/app.py\n"
        "+++ b/app.py\n"
        "@@ -1,1 +1,2 @@\n"
        " import os\n"
        f'+TOKEN = "{TOKEN}"\n'
    )


# --- Pre-commit hook --------------------------------------------------------


def test_scan_requires_login(anon_client):
    response = anon_client.post(SCAN_URL, {"diff": "x"}, format="json")
    assert response.status_code == 401


def test_clean_commit_is_accepted(learner_client):
    diff = "--- a/a.py\n+++ b/a.py\n@@ -0,0 +1 @@\n+print('hello')\n"
    response = learner_client.post(SCAN_URL, {"diff": diff}, format="json")

    assert response.status_code == 200
    assert response.data["accepted"] is True
    assert response.data["findings"] == []
    assert response.data["warning"] == ""


def test_commit_with_a_secret_is_rejected_with_a_warning(learner_client):
    response = learner_client.post(SCAN_URL, {"diff": leaky_diff()}, format="json")

    assert response.status_code == 422
    assert response.data["accepted"] is False
    assert response.data["blocked"] is True
    assert response.data["findings"][0]["rule"] == "github-pat"
    assert response.data["findings"][0]["line"] == 2
    assert ".gitignore" in response.data["warning"]
    assert TOKEN not in response.content.decode()


def test_files_can_be_scanned_instead_of_a_diff(learner_client):
    response = learner_client.post(
        SCAN_URL,
        {"files": {".env": f"GITHUB_TOKEN={TOKEN}\n", "README.md": "# Demo"}},
        format="json",
    )

    assert response.status_code == 422
    assert {f["rule"] for f in response.data["findings"]} == {"env-file", "github-pat"}


@pytest.mark.parametrize(
    "body",
    [{}, {"diff": "x", "files": {"a": "b"}}, {"files": {"a" * 300: "x"}}],
)
def test_scan_request_validation(learner_client, body):
    response = learner_client.post(SCAN_URL, body, format="json")
    assert response.status_code == 400


# --- filter-repo simulator --------------------------------------------------


def commits():
    return [
        {"hash": "aaaaaaa", "message": "init", "files": {"app.py": "print(1)\n"}},
        {
            "hash": "bbbbbbb",
            "message": "add env",
            "files": {".env": f"GITHUB_TOKEN={TOKEN}\n"},
        },
    ]


def test_filter_repo_simulator_purges_the_file(learner_client):
    response = learner_client.post(
        FILTER_REPO_URL,
        {"command": "git filter-repo --invert-paths --path .env", "commits": commits()},
        format="json",
    )

    assert response.status_code == 200
    assert response.data["clean"] is True
    assert response.data["pruned_commits"] == ["bbbbbbb"]
    assert response.data["final_tree"] == ["app.py"]
    assert TOKEN not in response.content.decode()


def test_filter_repo_simulator_explains_a_bad_command(learner_client):
    response = learner_client.post(
        FILTER_REPO_URL,
        {"command": "git filter-repo --path .env --force", "commits": commits()},
        format="json",
    )

    assert response.status_code == 400
    assert "--force is not needed" in response.data["detail"]


def test_filter_repo_requires_login(anon_client):
    response = anon_client.post(
        FILTER_REPO_URL, {"command": "git filter-repo"}, format="json"
    )
    assert response.status_code == 401


# --- Project export ---------------------------------------------------------


def export(learner_client, project):
    return learner_client.get(f"/api/sandbox/projects/{project.id}/export_zip/")


def test_export_with_a_secret_is_refused(learner_client, learner):
    project = Project._default_manager.create(user=learner, name="Leaky")
    ProjectFile._default_manager.create(
        project=project, path="src/app.py", content="x = 1\n"
    )
    ProjectFile._default_manager.create(
        project=project, path="src/config.py", content=f'TOKEN = "{TOKEN}"\n'
    )

    response = export(learner_client, project)

    assert response.status_code == 422
    assert response["Content-Type"].startswith("application/json")
    assert response.data["code"] == "secrets_detected"
    assert response.data["findings"][0]["path"] == "src/config.py"
    assert "filter-repo" in response.data["warning"]
    assert TOKEN not in response.content.decode()


def test_export_with_an_env_file_is_refused(learner_client, learner):
    project = Project._default_manager.create(user=learner, name="Env")
    ProjectFile._default_manager.create(
        project=project, path=".env", content="DEBUG=true\n"
    )

    response = export(learner_client, project)

    assert response.status_code == 422
    assert response.data["findings"][0]["rule"] == "env-file"


def test_clean_export_still_returns_the_zip(learner_client, learner):
    project = Project._default_manager.create(user=learner, name="Clean")
    ProjectFile._default_manager.create(
        project=project, path="src/app.py", content="x = 1\n"
    )
    ProjectFile._default_manager.create(
        project=project, path=".env.example", content="GITHUB_TOKEN=your-token\n"
    )
    ProjectFile._default_manager.create(
        project=project,
        path="src/fixture.py",
        content=f'TOKEN = "{TOKEN}"  # pragma: allowlist secret\n',
    )

    response = export(learner_client, project)

    assert response.status_code == 200
    assert response["Content-Type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert set(archive.namelist()) == {
            "src/app.py",
            ".env.example",
            "src/fixture.py",
            "README.md",
        }


# --- Command verifier -------------------------------------------------------


def test_command_with_a_token_is_rejected_and_logged_redacted(learner_client):
    command = f"git remote add origin https://me:{TOKEN}@github.com/me/repo.git"
    response = learner_client.post(
        VERIFY_URL,
        {"command": command, "expected_command": command},
        format="json",
    )

    assert response.status_code == 200
    assert response.data["accepted"] is False
    assert "credential helper" in response.data["feedback"]
    log = SandboxExecutionLog._default_manager.get()
    assert TOKEN not in log.command
    assert "[REDACTED]" in log.command


def test_sandbox_verifier_rejects_a_command_with_a_token():
    result = SandboxVerifier.verify_single_command(f"git commit -m 'key {TOKEN}'")

    assert result["is_valid"] is False
    assert "Never type credentials" in result["reason"]
    assert SandboxVerifier.verify_single_command("git status")["is_valid"] is True


def test_sandbox_verifier_scan_commit():
    assert SandboxVerifier.scan_commit(leaky_diff())["accepted"] is False
    clean = "--- a/a.py\n+++ b/a.py\n@@ -0,0 +1 @@\n+x = 1\n"
    assert SandboxVerifier.scan_commit(clean)["accepted"] is True
