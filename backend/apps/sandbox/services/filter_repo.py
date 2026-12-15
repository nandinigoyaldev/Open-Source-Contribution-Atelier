"""
A ``git filter-repo`` simulator for the sandbox's simulated Git world (#3551).

Deleting a leaked file in a new commit does not remove it from the history.
Real projects rewrite the history with ``git filter-repo``; this module lets a
learner practise that on a simulated commit list, nothing touches a real
repository. Supported, as with the real tool:

* ``git filter-repo --invert-paths --path .env`` removes ``.env`` (a file or a
  directory) from every commit. ``--path`` can be repeated, ``--path-glob``
  takes a glob (``'*.pem'``).
* ``git filter-repo --path src`` keeps *only* the given paths.
* ``git filter-repo --replace-text secrets.txt`` replaces text in every file of
  every commit; ``--replace-message secrets.txt`` does the same in commit
  messages. The content of ``secrets.txt`` is sent as ``expressions``, one
  expression per line: ``TEXT`` or ``literal:TEXT`` (replaced with
  ``***REMOVED***``) or ``TEXT==>REPLACEMENT``. ``regex:`` and ``glob:``
  expressions are not supported here.

Commits that become empty are dropped, as filter-repo does. A commit keeps its
hash only when neither it nor any earlier commit changed. ``--force`` is not
needed (the simulated repository always counts as a fresh clone) and the
sandbox denies it anyway.

A commit is ``{"hash": str, "message": str, "author": str (optional),
"files": {path: content}}``, oldest first; ``files`` holds the changes the
commit makes and a ``None`` content deletes the file.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import shlex
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from .secret_scanner import MAX_SCAN_CHARS, SecretScanner, default_scanner

REMOVED = "***REMOVED***"
MAX_COMMAND_LENGTH = 500
MAX_COMMITS = 100
MAX_FILES_PER_COMMIT = 50
MAX_PATH_LENGTH = 255
MAX_MESSAGE_LENGTH = 5_000
MAX_EXPRESSIONS = 50
MAX_EXPRESSIONS_CHARS = 20_000

_VALUE_OPTIONS = ("--path", "--path-glob", "--replace-text", "--replace-message")
_FLAG_OPTIONS = ("--invert-paths",)
SUPPORTED_OPTIONS = _FLAG_OPTIONS + _VALUE_OPTIONS


class FilterRepoError(ValueError):
    """The command or the simulated history cannot be processed."""


@dataclass
class FilterRepoOptions:
    paths: List[str] = field(default_factory=list)
    path_globs: List[str] = field(default_factory=list)
    invert_paths: bool = False
    replace_text: Optional[str] = None
    replace_message: Optional[str] = None

    @property
    def filters_paths(self) -> bool:
        return bool(self.paths or self.path_globs)

    def keeps(self, path: str) -> bool:
        if not self.filters_paths:
            return True
        matched = any(
            path == wanted or path.startswith(wanted + "/") for wanted in self.paths
        ) or any(fnmatch.fnmatchcase(path, glob) for glob in self.path_globs)
        return not matched if self.invert_paths else matched


def _clean_path(value: str) -> str:
    path = value.replace("\\", "/").strip()
    while path.startswith("./"):
        path = path[2:]
    path = path.rstrip("/")
    if not path or path.startswith("/") or ".." in path.split("/"):
        raise FilterRepoError(
            f"'{value}' is not a path inside the repository. Use a relative path "
            "such as .env or config/secrets.json."
        )
    return path


def parse_filter_repo_command(command: str) -> FilterRepoOptions:
    """Parse ``git filter-repo ...`` into options, with learner-friendly errors."""
    if len(command) > MAX_COMMAND_LENGTH:
        raise FilterRepoError(
            f"The command is longer than {MAX_COMMAND_LENGTH} characters."
        )
    try:
        tokens = shlex.split(command)
    except ValueError:
        raise FilterRepoError("The command has an unclosed quote.") from None
    if tokens[:2] != ["git", "filter-repo"]:
        raise FilterRepoError("The command must start with 'git filter-repo'.")

    options = FilterRepoOptions()
    rest = tokens[2:]
    index = 0
    while index < len(rest):
        token = rest[index]
        index += 1
        name, has_value, value = token.partition("=")
        if name in _FLAG_OPTIONS and not has_value:
            options.invert_paths = True
            continue
        if name in _VALUE_OPTIONS:
            if not has_value:
                if index >= len(rest) or rest[index].startswith("--"):
                    raise FilterRepoError(f"{name} needs a value.")
                value = rest[index]
                index += 1
            if name == "--path":
                options.paths.append(_clean_path(value))
            elif name == "--path-glob":
                if not value or len(value) > MAX_PATH_LENGTH:
                    raise FilterRepoError("--path-glob needs a glob such as '*.pem'.")
                options.path_globs.append(value)
            elif name == "--replace-text":
                options.replace_text = value
            else:
                options.replace_message = value
            continue
        if name in ("--force", "-f"):
            raise FilterRepoError(
                "--force is not needed here: the simulated repository is a fresh "
                "clone, and the sandbox does not allow --force."
            )
        if token.startswith("-"):
            raise FilterRepoError(
                f"Unsupported option '{name}'. The simulator supports: "
                + ", ".join(SUPPORTED_OPTIONS)
                + "."
            )
        raise FilterRepoError(
            f"Unexpected argument '{token}'. Paths go after --path, e.g. "
            f"git filter-repo --invert-paths --path {token}"
        )

    if options.invert_paths and not options.filters_paths:
        raise FilterRepoError(
            "--invert-paths needs at least one --path or --path-glob, e.g. "
            "git filter-repo --invert-paths --path .env"
        )
    if not (options.filters_paths or options.replace_text or options.replace_message):
        raise FilterRepoError(
            "Nothing to do. To remove a file from every commit use "
            "git filter-repo --invert-paths --path <file>; to replace a value use "
            "git filter-repo --replace-text <expressions file>."
        )
    return options


def parse_expressions(text: str) -> List[Tuple[str, str]]:
    """``--replace-text`` expressions as ``(text, replacement)`` pairs."""
    if len(text) > MAX_EXPRESSIONS_CHARS:
        raise FilterRepoError(
            f"The expressions file is longer than {MAX_EXPRESSIONS_CHARS} characters."
        )
    rules: List[Tuple[str, str]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        if line.startswith(("regex:", "glob:")):
            raise FilterRepoError(
                "The sandbox simulator supports literal expressions only: write "
                "the exact text, optionally followed by ==>replacement."
            )
        if line.startswith("literal:"):
            line = line[len("literal:") :]
        if "==>" in line:
            old, new = line.rsplit("==>", 1)
        else:
            old, new = line, REMOVED
        if old:
            rules.append((old, new))
    if not rules:
        raise FilterRepoError("The expressions file has no expressions.")
    if len(rules) > MAX_EXPRESSIONS:
        raise FilterRepoError(f"Use at most {MAX_EXPRESSIONS} expressions.")
    # Longest first, so that a value is replaced before a part of it.
    return sorted(rules, key=lambda rule: len(rule[0]), reverse=True)


def _replace(text: str, rules: Sequence[Tuple[str, str]]) -> Tuple[str, int]:
    count = 0
    for old, new in rules:
        found = text.count(old)
        if found:
            count += found
            text = text.replace(old, new)
    return text, count


def _validate_commits(commits: Any) -> List[Dict[str, Any]]:
    if not isinstance(commits, list) or not commits:
        raise FilterRepoError("Send the simulated history as a non-empty list.")
    if len(commits) > MAX_COMMITS:
        raise FilterRepoError(f"The simulator handles at most {MAX_COMMITS} commits.")
    budget = MAX_SCAN_CHARS
    seen: Set[str] = set()
    cleaned: List[Dict[str, Any]] = []
    for position, commit in enumerate(commits, start=1):
        where = f"Commit {position}"
        if not isinstance(commit, dict):
            raise FilterRepoError(f"{where} must be an object.")
        commit_hash = commit.get("hash")
        if not isinstance(commit_hash, str) or not 0 < len(commit_hash) <= 64:
            raise FilterRepoError(f"{where} needs a 'hash' (a short string).")
        if commit_hash in seen:
            raise FilterRepoError(f"{where} repeats the hash {commit_hash}.")
        seen.add(commit_hash)
        message = commit.get("message", "")
        author = commit.get("author", "")
        if not isinstance(message, str) or len(message) > MAX_MESSAGE_LENGTH:
            raise FilterRepoError(f"{where} has an invalid 'message'.")
        if not isinstance(author, str) or len(author) > MAX_PATH_LENGTH:
            raise FilterRepoError(f"{where} has an invalid 'author'.")
        files = commit.get("files", {})
        if not isinstance(files, dict) or len(files) > MAX_FILES_PER_COMMIT:
            raise FilterRepoError(
                f"{where} needs 'files': an object of at most "
                f"{MAX_FILES_PER_COMMIT} paths."
            )
        changes: Dict[str, Optional[str]] = {}
        for path, content in files.items():
            if not isinstance(path, str) or len(path) > MAX_PATH_LENGTH:
                raise FilterRepoError(f"{where} has an invalid path.")
            if content is not None and not isinstance(content, str):
                raise FilterRepoError(
                    f"{where}: the content of {path} must be text or null."
                )
            budget -= len(content or "") + len(message)
            if budget < 0:
                raise FilterRepoError(
                    f"The simulated history is larger than {MAX_SCAN_CHARS} "
                    "characters."
                )
            changes[_clean_path(path)] = content
        cleaned.append(
            {
                "hash": commit_hash,
                "message": message,
                "author": author,
                "files": changes,
            }
        )
    return cleaned


def _commit_hash(
    parent: Optional[str], message: str, author: str, files: Dict[str, Optional[str]]
) -> str:
    payload = json.dumps(
        [parent, message, author, sorted(files.items(), key=lambda item: item[0])]
    )
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:7]


def _next_steps(options: FilterRepoOptions, clean: bool) -> List[str]:
    steps = []
    if not clean:
        steps.append(
            "Secrets are still in the history (see remaining_findings). Remove "
            "the file with --invert-paths --path, or replace the value with "
            "--replace-text, and run the simulation again."
        )
    steps += [
        "Revoke or rotate the leaked secret with the provider. Rewriting the "
        "history does not un-leak a secret that was already pushed or shared.",
        "In a real repository, filter-repo removes the 'origin' remote on "
        "purpose. Add it back and force-push the rewritten history: "
        "git remote add origin <url>, then git push --force --all and "
        "git push --force --tags (the sandbox itself never allows --force).",
        "Ask every collaborator to re-clone; an old clone still has the secret "
        "and would bring it back with the next push.",
    ]
    if options.filters_paths and options.invert_paths:
        steps.append(
            "Add the removed file to .gitignore so it is not committed again, "
            "and commit a .env.example with placeholder values instead."
        )
    return steps


def simulate_filter_repo(
    commits: Any,
    command: str,
    expressions: Optional[str] = None,
    scanner: Optional[SecretScanner] = None,
) -> Dict[str, Any]:
    """Run ``command`` over the simulated history and report the result."""
    options = parse_filter_repo_command(command)
    rules: List[Tuple[str, str]] = []
    if options.replace_text or options.replace_message:
        if expressions is None:
            name = options.replace_text or options.replace_message
            raise FilterRepoError(
                f"Send the content of {name} as 'expressions': one value per "
                "line, optionally followed by ==>replacement."
            )
        rules = parse_expressions(expressions)
    history = _validate_commits(commits)
    scanner = scanner or default_scanner

    rewritten: List[Dict[str, Any]] = []
    pruned: List[str] = []
    commit_map: Dict[str, Optional[str]] = {}
    removed_paths: Set[str] = set()
    replacements = 0
    old_parent: Optional[str] = None
    new_parent: Optional[str] = None

    for commit in history:
        files: Dict[str, Optional[str]] = {}
        for path, content in commit["files"].items():
            if not options.keeps(path):
                removed_paths.add(path)
                continue
            if content is not None and options.replace_text:
                content, count = _replace(content, rules)
                replacements += count
            files[path] = content
        message = commit["message"]
        if options.replace_message:
            message, count = _replace(message, rules)
            replacements += count

        original_hash = commit["hash"]
        if commit["files"] and not files:
            # Every change of this commit was removed: filter-repo drops it.
            pruned.append(original_hash)
            commit_map[original_hash] = None
            old_parent = original_hash
            continue

        unchanged = (
            files == commit["files"]
            and message == commit["message"]
            and new_parent == old_parent
        )
        new_hash = (
            original_hash
            if unchanged
            else _commit_hash(new_parent, message, commit["author"], files)
        )
        rewritten.append(
            {
                "hash": new_hash,
                "original_hash": original_hash,
                "rewritten": new_hash != original_hash,
                "message": message,
                "author": commit["author"],
                "files": files,
            }
        )
        commit_map[original_hash] = new_hash
        old_parent = original_hash
        new_parent = new_hash

    remaining: List[Dict[str, Any]] = []
    for commit in rewritten:
        live = {path: content or "" for path, content in commit["files"].items()}
        for finding in scanner.scan_files(live).findings:
            remaining.append({**finding.as_dict(), "commit": commit["hash"]})
        for finding in scanner.scan_text(commit["message"], path="(commit message)"):
            remaining.append({**finding.as_dict(), "commit": commit["hash"]})

    clean = not remaining
    final_tree: Dict[str, str] = {}
    for commit in rewritten:
        for path, content in commit["files"].items():
            if content is None:
                final_tree.pop(path, None)
            else:
                final_tree[path] = content

    return {
        "command": command,
        "commits": rewritten,
        "pruned_commits": pruned,
        "rewritten_commits": sum(1 for commit in rewritten if commit["rewritten"]),
        "commit_map": commit_map,
        "removed_paths": sorted(removed_paths),
        "replacements": replacements,
        "final_tree": sorted(final_tree),
        "remaining_findings": remaining,
        "clean": clean,
        "next_steps": _next_steps(options, clean),
    }
