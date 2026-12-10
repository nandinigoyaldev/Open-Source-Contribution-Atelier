"""
Tests for the ``git filter-repo`` simulator (#3551). The leaked token is
synthetic and built at runtime.
"""

import json

import pytest

from apps.sandbox.ast_verifier import ASTVerifier
from apps.sandbox.linter import lint_command
from apps.sandbox.services import verify_git_command
from apps.sandbox.services.filter_repo import (
    MAX_COMMITS,
    REMOVED,
    FilterRepoError,
    parse_expressions,
    parse_filter_repo_command,
    simulate_filter_repo,
)

TOKEN = "ghp_" + "B" * 36


def history():
    return [
        {
            "hash": "a1a1a1a",
            "message": "Initial commit",
            "author": "learner",
            "files": {"README.md": "# Demo\n", "app.py": "print('hi')\n"},
        },
        {
            "hash": "b2b2b2b",
            "message": "Add local settings",
            "files": {".env": f"GITHUB_TOKEN={TOKEN}\n"},
        },
        {
            "hash": "c3c3c3c",
            "message": "Call the API",
            "files": {"app.py": f'TOKEN = "{TOKEN}"\nprint(TOKEN)\n'},
        },
        {
            "hash": "d4d4d4d",
            "message": "Remove .env",
            "files": {".env": None},
        },
        {
            "hash": "e5e5e5e",
            "message": "Docs",
            "files": {"README.md": "# Demo\n\nRun app.py\n", "docs/setup.md": "..."},
        },
    ]


def by_original(result):
    return {commit["original_hash"]: commit for commit in result["commits"]}


def test_invert_paths_removes_the_file_from_every_commit():
    result = simulate_filter_repo(
        history(), "git filter-repo --invert-paths --path .env"
    )

    assert result["removed_paths"] == [".env"]
    # Commits that only touched .env become empty and are dropped.
    assert result["pruned_commits"] == ["b2b2b2b", "d4d4d4d"]
    assert result["commit_map"]["b2b2b2b"] is None
    for commit in result["commits"]:
        assert ".env" not in commit["files"]
    # The token is still hard-coded in app.py, so the history is not clean.
    assert result["clean"] is False
    assert [(f["path"], f["commit"]) for f in result["remaining_findings"]] == [
        ("app.py", result["commit_map"]["c3c3c3c"])
    ]
    assert "Secrets are still in the history" in result["next_steps"][0]


def test_paths_and_replace_text_together_clean_the_history():
    result = simulate_filter_repo(
        history(),
        "git filter-repo --invert-paths --path .env --replace-text secrets.txt",
        expressions=f"literal:{TOKEN}\n",
    )

    assert result["clean"] is True
    assert result["remaining_findings"] == []
    # .env is dropped by the path filter, so only app.py needs a replacement.
    assert result["replacements"] == 1
    commits = by_original(result)
    assert commits["c3c3c3c"]["files"]["app.py"].startswith(f'TOKEN = "{REMOVED}"')
    assert TOKEN not in json.dumps(result)
    assert result["final_tree"] == ["README.md", "app.py", "docs/setup.md"]


def test_unchanged_commits_keep_their_hash_and_later_ones_are_rewritten():
    result = simulate_filter_repo(
        history(), "git filter-repo --invert-paths --path .env"
    )
    commits = by_original(result)

    assert commits["a1a1a1a"]["hash"] == "a1a1a1a"
    assert commits["a1a1a1a"]["rewritten"] is False
    for original in ("c3c3c3c", "e5e5e5e"):
        assert commits[original]["rewritten"] is True
        assert commits[original]["hash"] != original
        assert len(commits[original]["hash"]) == 7
    assert result["rewritten_commits"] == 2


def test_rewrite_is_deterministic():
    command = "git filter-repo --invert-paths --path .env"
    assert simulate_filter_repo(history(), command) == simulate_filter_repo(
        history(), command
    )


def test_replacement_with_custom_text_and_in_messages():
    commits = history()
    commits[2]["message"] = f"Use token {TOKEN}"
    result = simulate_filter_repo(
        commits,
        "git filter-repo --replace-text s.txt --replace-message s.txt",
        expressions=f"{TOKEN}==>[gone]\n",
    )
    commit = by_original(result)["c3c3c3c"]

    assert commit["message"] == "Use token [gone]"
    assert commit["files"]["app.py"].startswith('TOKEN = "[gone]"')
    assert TOKEN not in json.dumps(result)
    # The token is gone, but the .env file itself is still in the history.
    assert result["clean"] is False
    assert {f["rule"] for f in result["remaining_findings"]} == {"env-file"}


def test_path_without_invert_keeps_only_that_path():
    result = simulate_filter_repo(history(), "git filter-repo --path docs")

    assert result["final_tree"] == ["docs/setup.md"]
    assert [c["original_hash"] for c in result["commits"]] == ["e5e5e5e"]


def test_path_glob_and_directory_paths():
    commits = [
        {
            "hash": "1111111",
            "message": "keys",
            "files": {
                "certs/server.pem": "pem",
                "config/secrets/a.json": "{}",
                "src/main.py": "print(1)",
            },
        }
    ]
    result = simulate_filter_repo(
        commits,
        "git filter-repo --invert-paths --path-glob '*.pem' --path=config/secrets/",
    )

    assert result["final_tree"] == ["src/main.py"]
    assert result["removed_paths"] == ["certs/server.pem", "config/secrets/a.json"]


def test_next_steps_teach_rotation_gitignore_and_reclone():
    result = simulate_filter_repo(
        history(),
        "git filter-repo --invert-paths --path .env --replace-text s.txt",
        expressions=TOKEN,
    )
    steps = " ".join(result["next_steps"])

    for expected in ("rotate", ".gitignore", "re-clone", "push --force"):
        assert expected in steps


@pytest.mark.parametrize(
    "command, message",
    [
        ("git filter-repo --invert-paths --path .env --force", "--force is not"),
        ("git filter-repo -f --path .env", "--force is not"),
        ("git filter-repo --strip-blobs-bigger-than 1M", "Unsupported option"),
        ("git filter-repo .env", "Unexpected argument"),
        ("git filter-repo --invert-paths", "needs at least one --path"),
        ("git filter-repo", "Nothing to do"),
        ("git filter-repo --path", "--path needs a value"),
        ("git filter-repo --path ../outside", "not a path inside"),
        ("git filter-repo --path /etc/passwd", "not a path inside"),
        ("git filter-branch --tree-filter x", "must start with 'git filter-repo'"),
        ("git filter-repo --path 'unclosed", "unclosed quote"),
    ],
)
def test_invalid_commands_get_a_friendly_error(command, message):
    with pytest.raises(FilterRepoError, match=message):
        parse_filter_repo_command(command)


def test_replace_text_needs_expressions():
    with pytest.raises(FilterRepoError, match="Send the content of s.txt"):
        simulate_filter_repo(history(), "git filter-repo --replace-text s.txt")


@pytest.mark.parametrize(
    "expressions, message",
    [
        ("regex:ghp_.*", "literal expressions only"),
        ("glob:*.pem", "literal expressions only"),
        ("\n\n", "no expressions"),
    ],
)
def test_unsupported_expressions(expressions, message):
    with pytest.raises(FilterRepoError, match=message):
        parse_expressions(expressions)


def test_expressions_are_applied_longest_first():
    assert parse_expressions("abc\nabcdef==>X\n") == [("abcdef", "X"), ("abc", REMOVED)]


@pytest.mark.parametrize(
    "commits, message",
    [
        ([], "non-empty list"),
        ("not a list", "non-empty list"),
        ([{"message": "no hash"}], "needs a 'hash'"),
        ([{"hash": "a"}, {"hash": "a"}], "repeats the hash"),
        ([{"hash": "a", "files": {"x": 1}}], "must be text or null"),
        ([{"hash": "a", "files": ["x"]}], "needs 'files'"),
        ([{"hash": str(n)} for n in range(MAX_COMMITS + 1)], "at most"),
    ],
)
def test_invalid_history_is_rejected(commits, message):
    with pytest.raises(FilterRepoError, match=message):
        simulate_filter_repo(commits, "git filter-repo --invert-paths --path .env")


# --- The command is allowed in the sandbox, deliberately --------------------


def test_linter_accepts_filter_repo_with_supported_options_only():
    assert lint_command("git filter-repo --invert-paths --path .env").is_valid
    assert lint_command("git filter-repo --replace-text=secrets.txt").is_valid

    rejected = lint_command("git filter-repo --invert-paths --path .env --force")
    assert not rejected.is_valid
    assert "--force" in (rejected.message or "")
    assert not lint_command("git filter-repo").is_valid


def test_verify_accepts_the_expected_filter_repo_command():
    command = "git filter-repo --invert-paths --path .env"
    result = verify_git_command(command, command)

    assert result.accepted is True


def test_default_lesson_allowlist_accepts_filter_repo_but_not_force():
    allowed = ASTVerifier.verify_command("git filter-repo --invert-paths --path .env")
    forced = ASTVerifier.verify_command(
        "git filter-repo --invert-paths --path .env --force"
    )

    assert allowed.is_valid, allowed.reason
    assert not forced.is_valid
