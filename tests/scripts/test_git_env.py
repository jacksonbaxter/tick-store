#!/usr/bin/env python3
"""Tests that nothing which makes or clones a repository acts on one a caller's git variables
name. Run with:

    python3 -I tests/scripts/test_git_env.py

Git exports GIT_DIR and its kin to hooks and to `git rebase --exec`. Inherited, they turn a
`git -C <scratch> init`, commit, reset or clone on the repository they name, as the script tests
did on 2026-11-25 when a rebase step ran them (docs/NOTES.md). Each test here makes a decoy
repository in its own scratch folder under build/, sets those variables in a child's environment
to that decoy and nothing else, runs what makes or clones repositories, and the scripts that run
git on the repository they sit in, and requires every file of the decoy, its work tree and its
.git with HEAD, refs, config, index and objects, unchanged byte for byte.
"""

import ast
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# This file makes repositories too: the same clearing as each script test's.
for git_variable in (*subprocess.run(["git", "rev-parse", "--local-env-vars"], check=True,
                                     capture_output=True, text=True).stdout.split(),
                     "GIT_NAMESPACE"):
    os.environ.pop(git_variable, None)

REPO_ROOT = Path(__file__).resolve().parents[2]
TESTS = REPO_ROOT / "tests" / "scripts"
SCRATCH_ROOT = REPO_ROOT / "build" / "test_git_env"
CHECK_SH = REPO_ROOT / "scripts" / "check.sh"

sys.path.insert(0, str(REPO_ROOT / "scripts"))
import check_hygiene  # noqa: E402
import prove_checks  # noqa: E402

# git's own list of a repository's variables, and GIT_NAMESPACE, which it leaves out.
CLEARED = frozenset((*subprocess.run(["git", "rev-parse", "--local-env-vars"], check=True,
                                     capture_output=True, text=True).stdout.split(),
                     "GIT_NAMESPACE"))

# Each script test that makes or clones a repository, by itself or through a helper it calls,
# with one test of it that does.
SCRIPT_TESTS = {
    "test_check_fuzz.py": "TieTest.test_a_file_at_unchanged_code_is_tied_and_passes",
    "test_check_fuzz_resolved.py": "EntryTest.test_a_commit_merely_in_the_store_is_refused_"
                                   "through_the_entry",
    "test_check_hygiene.py": "Hygiene.test_a_clean_repository_passes",
    "test_check_sh.py": "CheckScript.test_a_g3_file_with_no_history_to_tie_it_skips_and_fails_"
                        "under_no_skips",
    "test_commit_ids.py": "Resolve.test_a_commit_merely_in_the_store_is_refused",
    "test_check_ties.py": "SameContent.test_a_short_commit_is_resolved",
    "test_fuzz_g3.py": "LauncherTest.test_a_clean_target_replays_merges_then_runs_timed_on_the_"
                       "merged_set",
    "test_prove_checks.py": "EveryFaultApplies.test_every_listed_mutation_changes_the_committed_"
                            "tree",
    "test_render_writeup.py": "Commits.test_an_exception_is_named_in_the_essay_s_own_sentence",
}

# Each script that runs git on the repository it sits in and is tied to no results file, which
# clears the variables itself, with its arguments: run on its own, as people run it.
VALIDATORS = (("check_ties.py",), ("check_hygiene.py",), ("render_results.py", "--check"),
              ("render_writeup.py", "--check"))

# What a script test that runs git itself is known by: a command list that starts with git, or
# a call of a helper that runs git in this process. Every such file clears the variables.
RUNS_GIT = re.compile(r'\[\s*"git"|check_hygiene\.(tracked_files|exported_files|is_work_tree_top|'
                      r'files_to_check)\(|(check_fuzz|check_ties|fuzz_g3|run_bench|coverage_report|'
                      r'fuzz_results|render_writeup)\.(git|run_git|history_of|history_problem|'
                      r'tied_changes|commit_here|current_commit|main)\(')
CLEARS = '["git", "rev-parse", "--local-env-vars"]'
# Script tests that run git only through a helper that clears the variables itself, with why.
# None today: each file that runs git clears them at its top.
THROUGH_A_CLEARED_HELPER = {}

# A git commit, merge, fetch or am starts a detached `git maintenance run --auto`, which can
# still be writing under .git while a test removes the repository or copies it (docs/NOTES.md,
# "A test that failed by chance"). These two settings in a repository stop it there.
HELD_STILL = (("gc.auto", "0"), ("maintenance.auto", "false"))
STARTS_MAINTENANCE = ("commit", "merge", "fetch", "am")
# The files read: what check.sh runs as script and comparison tests, and the scripts they run.
HELD_FILES = ("tests/scripts/test_*.py", "tests/compare/test_*.py", "scripts/*.py")


def git_words(call):
    """The string literals a call hands git, or None for a call that does not run git: one
    whose command list starts with "git", or a helper with "git" in its name (git,
    scratch_git, git_in, self.git)."""
    for argument in call.args:
        if (isinstance(argument, ast.List) and argument.elts
                and isinstance(argument.elts[0], ast.Constant) and argument.elts[0].value == "git"):
            return [e.value for e in argument.elts if isinstance(e, ast.Constant)
                    and isinstance(e.value, str)]
    name = getattr(call.func, "id", None) or getattr(call.func, "attr", "")
    if "git" not in name:
        return None
    return [a.value for a in call.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]


def setting_of(words):
    """The (name, value) a `git config <name> <value>` call sets, or None."""
    if "config" in words:
        index = words.index("config")
        if tuple(words[index + 1:index + 3]) in HELD_STILL:
            return tuple(words[index + 1:index + 3])
    return None


def call_name(call):
    return getattr(call.func, "id", None) or getattr(call.func, "attr", None)


def unheld_repositories(text, name="<text>"):
    """Each place in a file's text where a repository is made, then committed to, merged into,
    fetched into or applied to with `git am`, before both of HELD_STILL are set, as
    "<name>: <function>: ... lacks <setting> ... (line <line>)".

    It reads the literal words of git calls, not which repository each names. A `git init`
    in a file that starts maintenance anywhere is followed in its own function by both settings
    and by no such call before them. A `git clone` after which its function starts maintenance
    is the same. A function of the file that runs such a git call itself, or that sets both
    settings and nothing else, counts as its call does. A string that runs `git init` or
    `git clone` and then such a git command sets both with `git config` between the two."""
    tree = ast.parse(text)
    problems = []
    functions = [node for node in ast.walk(tree)
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]

    def own_calls(scope):
        """The calls in scope that are not inside a function defined within it."""
        found, stack = [], list(ast.iter_child_nodes(scope))
        while stack:
            node = stack.pop()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                continue
            if isinstance(node, ast.Call):
                found.append(node)
            stack.extend(ast.iter_child_nodes(node))
        return found

    qualnames = {}

    def name_functions(node, prefix):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if not isinstance(child, ast.ClassDef):
                    qualnames[child] = prefix + child.name
                name_functions(child, f"{prefix}{child.name}.")
            else:
                name_functions(child, prefix)

    name_functions(tree, "")
    starters, holders = set(), set()
    for function in functions:
        words = [git_words(call) for call in own_calls(function)]
        if any(w and any(word in STARTS_MAINTENANCE for word in w) for w in words):
            starters.add(function.name)
        body = [s for s in function.body if not (isinstance(s, ast.Expr)
                                                 and isinstance(s.value, ast.Constant))]
        settings = [setting_of(git_words(s.value) or []) if isinstance(s, ast.Expr)
                    and isinstance(s.value, ast.Call) else None for s in body]
        if body and None not in settings and set(settings) == set(HELD_STILL):
            holders.add(function.name)

    def kind(call):
        words = git_words(call)
        if words is not None:
            if any(word in STARTS_MAINTENANCE for word in words):
                return "starts"
            if setting_of(words):
                return setting_of(words)
            if "init" in words:
                return "init"
            if "clone" in words:
                return "clone"
        if call_name(call) in starters:
            return "starts"
        if call_name(call) in holders:
            return "holds"
        return None

    file_starts = any(kind(call) == "starts" for call in ast.walk(tree)
                      if isinstance(call, ast.Call))
    for scope in (tree, *functions):
        calls = sorted(((call.lineno, call.col_offset, kind(call)) for call in own_calls(scope)
                        if kind(call)), key=lambda c: c[:2])
        where = qualnames.get(scope, "<module>")
        for index, (line, _, what) in enumerate(calls):
            if what not in ("init", "clone"):
                continue
            later = [k for _, _, k in calls[index + 1:]]
            before = later[:later.index("starts")] if "starts" in later else later
            if what == "clone" and "starts" not in later:
                continue
            if what == "init" and not file_starts:
                continue
            have = set(HELD_STILL) if "holds" in before else {k for k in before
                                                                  if k in HELD_STILL}
            for setting in HELD_STILL:
                if setting not in have:
                    problems.append(f"{name}: {where}: a repository made by git {what} "
                                    f"lacks {setting[0]} {setting[1]} before git starts "
                                    f"maintenance in it (line {line})")
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            script = "{}".join(part.value for part in node.values
                               if isinstance(part, ast.Constant))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            script = node.value
        else:
            continue
        script = script.replace("\\\n", " ")
        made = re.search(r"\bgit (init|clone)\b", script)
        if not made:
            continue
        starts = re.search(r"\bgit\b[^\n]*?\s(" + "|".join(STARTS_MAINTENANCE) + r")\s",
                           script[made.end():])
        if not starts:
            continue
        between = script[made.end():made.end() + starts.start()]
        for setting in HELD_STILL:
            if not re.search(r"\bconfig\s+" + re.escape(setting[0]) + r"\s+" + setting[1] + r"\b",
                             between):
                problems.append(f"{name}: a script's git {made.group(1)}: a repository lacks "
                                f"{setting[0]} {setting[1]} before git starts maintenance in it "
                                f"(line {node.lineno})")
    return list(dict.fromkeys(problems))

# prepare_tree() pointed at a small source repository: it clones, fetches and resets, then
# stops at the fetched sources the source repository lacks.
PROVER_CLONE = """
import json, os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import prove_checks
prove_checks.REPO_ROOT, prove_checks.WORK = Path(sys.argv[2]), Path(sys.argv[3])
prove_checks.TREE = prove_checks.WORK / "tree"
prove_checks.clear_git_variables()
print(json.dumps(sorted(name for name in os.environ if name.startswith("GIT_"))))
try:
    prove_checks.prepare_tree()
except SystemExit as stop:
    print(stop)
"""


def git(repo, *arguments):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=test", "-c",
                           "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
                           *arguments], capture_output=True, text=True, check=True).stdout.strip()


def make_repo(root, text):
    root.mkdir(parents=True)
    git(root, "init", "-q")
    git(root, "config", "gc.auto", "0")
    git(root, "config", "maintenance.auto", "false")
    (root / "file.txt").write_text(text, encoding="utf-8")
    git(root, "add", "file.txt")
    git(root, "commit", "-q", "-m", text.strip())
    return git(root, "rev-parse", "HEAD")


def said(output):
    """A child's output, indented, so that its own "Ran 1 test" and FAIL lines are not read as
    this file's by check.sh's count of tests or by a fault's expected string."""
    return "\n" + "\n".join("    " + line for line in output.splitlines())


def state(repo):
    """Every file of the repository, its work tree's and its .git's, by path, with its bytes."""
    return {path.relative_to(repo).as_posix(): path.read_bytes()
            for path in sorted(repo.rglob("*")) if path.is_file()}


def clone_of_this_tree(decoy):
    """A decoy that holds this tree's history and an index of its HEAD, so that a script reading
    it in place of this tree gets as far as its `git status` and `git diff`."""
    subprocess.run(["git", "clone", "--quiet", "--shared", "--no-checkout", str(REPO_ROOT),
                    str(decoy)], check=True, capture_output=True)
    git(decoy, "read-tree", "HEAD")


class GitVariables(unittest.TestCase):
    def setUp(self):
        SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
        self.dir = Path(tempfile.mkdtemp(dir=SCRATCH_ROOT))
        self.addCleanup(shutil.rmtree, self.dir)
        self.runs = 0

    def callers(self, make=lambda decoy: make_repo(decoy, "decoy\n")):
        """A fresh decoy, and the environment of a caller whose git names it, for each way a
        caller may: its git directory alone, as a rebase step's, and with its work tree."""
        for work_tree in (False, True):
            self.runs += 1
            decoy = self.dir / f"decoy-{self.runs}"
            make(decoy)
            git_dir = decoy / ".git"
            env = dict(os.environ, GIT_DIR=str(git_dir), GIT_COMMON_DIR=str(git_dir),
                       GIT_INDEX_FILE=str(git_dir / "index"),
                       GIT_OBJECT_DIRECTORY=str(git_dir / "objects"), GIT_NAMESPACE="decoy")
            if work_tree:
                env["GIT_WORK_TREE"] = str(decoy)
            yield ("GIT_DIR and GIT_WORK_TREE" if work_tree else "GIT_DIR"), decoy, env

    def assert_unchanged(self, decoy, before, what):
        after = state(decoy)
        changed = sorted(name for name in before.keys() | after.keys()
                         if before.get(name) != after.get(name))
        if changed:
            self.fail(f"{what} changed the decoy repository the caller's git variables name: "
                      + ", ".join(changed))

    def test_each_script_test_keeps_to_its_own_repositories(self):
        for name, test in SCRIPT_TESTS.items():
            for caller, decoy, env in self.callers():
                with self.subTest(file=name, caller=caller):
                    before = state(decoy)
                    done = subprocess.run([sys.executable, "-I", str(TESTS / name), test],
                                          capture_output=True, text=True, env=env)
                    self.assert_unchanged(decoy, before, f"{name} {test}")
                    self.assertEqual(done.returncode, 0, said(done.stderr[-3000:]))

    def stand_in(self, made, seen):
        """A python3 first on PATH, which the hygiene step runs: it makes a repository of its
        own, as a script test does, and writes down the git variables it was given."""
        folder = made.parent / f"{made.name}-bin"
        folder.mkdir()
        script = folder / "python3"
        script.write_text(f"""#!/bin/sh
env | sed -n 's/^\\(GIT_[A-Z_]*\\)=.*/\\1/p' > "{seen}"
git init -q "{made}" &&
git -C "{made}" config gc.auto 0 &&
git -C "{made}" config maintenance.auto false &&
git -C "{made}" -c user.name=t -c user.email=t@t -c commit.gpgsign=false \\
    commit -q --allow-empty -m made
""")
        script.chmod(0o755)
        return folder

    def run_check_sh(self, env, logs):
        return subprocess.run([str(CHECK_SH), "--log-dir", str(logs), "--only", "hygiene"],
                              capture_output=True, text=True,
                              env=dict(env, CXX=os.environ.get("CXX", "c++")))

    def test_check_sh_clears_them_before_any_step(self):
        for caller, decoy, env in self.callers():
            with self.subTest(caller=caller):
                before = state(decoy)
                made, seen = self.dir / f"made-{self.runs}", self.dir / f"seen-{self.runs}.txt"
                folder = self.stand_in(made, seen)
                done = self.run_check_sh(dict(env, PATH=f"{folder}{os.pathsep}{env['PATH']}"),
                                         self.dir / f"logs-{self.runs}")
                self.assert_unchanged(decoy, before, "a step of check.sh")
                self.assertEqual(done.returncode, 0, said(done.stdout + done.stderr))
                self.assertEqual(git(made, "rev-list", "--count", "HEAD"), "1")
                self.assertEqual(sorted(set(seen.read_text().split()) & CLEARED), [])

    def test_check_sh_still_reads_its_own_tree(self):
        names, kind = check_hygiene.files_to_check(REPO_ROOT)
        for caller, decoy, env in self.callers():
            with self.subTest(caller=caller):
                before = state(decoy)
                logs = self.dir / f"logs-{self.runs}"
                done = self.run_check_sh(env, logs)
                self.assert_unchanged(decoy, before, "check.sh's hygiene step")
                self.assertEqual(done.returncode, 0, said(done.stdout + done.stderr))
                self.assertIn(f"{len(names)} {kind} clean", (logs / "hygiene.log").read_text())

    def test_prove_checks_clears_them_before_it_clones(self):
        source = self.dir / "source"
        commit = make_repo(source, "source\n")
        for caller, decoy, env in self.callers():
            with self.subTest(caller=caller):
                before = state(decoy)
                work = self.dir / f"work-{self.runs}"
                done = subprocess.run([sys.executable, "-I", "-c", PROVER_CLONE,
                                       str(REPO_ROOT / "scripts"), str(source), str(work)],
                                      capture_output=True, text=True, env=env)
                self.assert_unchanged(decoy, before, "prove_checks.py's clone")
                self.assertEqual(done.returncode, 0, said(done.stderr))
                left, stopped = done.stdout.splitlines()[:2]
                self.assertEqual(sorted(set(json.loads(left)) & CLEARED), [])
                self.assertIn("googletest-src is not fetched", stopped)
                self.assertEqual(git(work / "tree", "rev-parse", "HEAD"), commit)

    @unittest.skipUnless(check_hygiene.is_work_tree_top(REPO_ROOT),
                         "an exported tree has no history to make a decoy of")
    def test_each_script_run_on_its_own_keeps_to_its_own_repository(self):
        env = dict(os.environ, TMPDIR=str(self.dir))
        for script, *arguments in VALIDATORS:
            command = [sys.executable, "-I", str(REPO_ROOT / "scripts" / script), *arguments]
            plain = subprocess.run(command, capture_output=True, text=True, env=env)
            for caller, decoy, caller_env in self.callers(clone_of_this_tree):
                with self.subTest(script=script, caller=caller):
                    before = state(decoy)
                    done = subprocess.run(command, capture_output=True, text=True,
                                          env=dict(caller_env, TMPDIR=str(self.dir)))
                    self.assert_unchanged(decoy, before, f"{script} run on its own")
                    # The same verdict as with no variables: it read this tree, not the decoy.
                    self.assertEqual((done.returncode, done.stdout),
                                     (plain.returncode, plain.stdout), said(done.stderr[-3000:]))

    def test_every_script_test_that_runs_git_clears_them(self):
        for path in sorted([*TESTS.glob("test_*.py"), *(REPO_ROOT / "tests" / "compare").glob(
                "test_*.py")]):
            text = path.read_text(encoding="utf-8")
            if RUNS_GIT.search(text) and path.name not in THROUGH_A_CLEARED_HELPER:
                with self.subTest(file=path.name):
                    self.assertIn(CLEARS, text, f"{path.name} runs git and does not clear a "
                                  "caller's git variables first")

    def test_prove_checks_clears_them_before_anything_else(self):
        with mock.patch.object(prove_checks, "clear_git_variables",
                               side_effect=RuntimeError("cleared first")):
            with contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(RuntimeError, "cleared first"):
                    prove_checks.main(["--list"])


class HeldStill(unittest.TestCase):
    """Review R18-1: every repository a test makes and commits to, merges into, fetches into or
    applies to with `git am`, and each the scripts make so, has gc.auto 0 and maintenance.auto
    false before the first of these, which would start git's detached maintenance in it."""

    def test_every_repository_made_and_committed_to_is_held_still(self):
        files = sorted(path for pattern in HELD_FILES for path in REPO_ROOT.glob(pattern))
        made = 0
        for path in files:
            text = path.read_text(encoding="utf-8")
            made += sum(1 for call in ast.walk(ast.parse(text)) if isinstance(call, ast.Call)
                        and {"init", "clone"} & set(git_words(call) or ()))
            with self.subTest(file=path.name):
                problems = unheld_repositories(text, path.relative_to(REPO_ROOT).as_posix())
                if problems:
                    self.fail("\n".join(problems))
        # Not passed by reading nothing: the git init and git clone calls it found.
        self.assertGreater(made, 20)

    def assert_problems(self, text, expected):
        self.assertEqual(unheld_repositories(text, "t.py"), expected)

    def test_a_repository_committed_to_with_neither_setting_is_named_with_both(self):
        self.assert_problems('def make(root):\n'
                             '    git(root, "init", "-q")\n'
                             '    git(root, "commit", "-q", "-m", "one")\n',
                             ["t.py: make: a repository made by git init lacks gc.auto 0 before "
                              "git starts maintenance in it (line 2)",
                              "t.py: make: a repository made by git init lacks maintenance.auto "
                              "false before git starts maintenance in it (line 2)"])

    def test_one_setting_alone_or_a_setting_after_the_commit_is_named(self):
        self.assert_problems('def make(root):\n'
                             '    git(root, "init", "-q")\n'
                             '    git(root, "config", "gc.auto", "0")\n'
                             '    commit(root)\n'
                             '    git(root, "config", "maintenance.auto", "false")\n'
                             'def commit(root):\n'
                             '    subprocess.run(["git", "-C", str(root), "commit", "-q"])\n',
                             ["t.py: make: a repository made by git init lacks maintenance.auto "
                              "false before git starts maintenance in it (line 2)"])

    def test_a_repository_whose_commits_are_in_other_functions_is_held_too(self):
        self.assert_problems('class T:\n'
                             '    def setUp(self):\n'
                             '        scratch_git(self.root, "init", "-q")\n'
                             '    def test(self):\n'
                             '        scratch_git(self.root, "merge", "side")\n',
                             ["t.py: T.setUp: a repository made by git init lacks gc.auto 0 "
                              "before git starts maintenance in it (line 3)",
                              "t.py: T.setUp: a repository made by git init lacks "
                              "maintenance.auto false before git starts maintenance in it "
                              "(line 3)"])

    def test_both_settings_directly_or_through_a_helper_hold_it(self):
        self.assert_problems('def hold(root):\n'
                             '    """Doc."""\n'
                             '    git(root, "config", "gc.auto", "0")\n'
                             '    git(root, "config", "maintenance.auto", "false")\n'
                             'def make(root, other):\n'
                             '    git(root, "init", "-q")\n'
                             '    hold(root)\n'
                             '    git(root, "commit", "-q")\n'
                             '    subprocess.run(["git", "init", str(other)])\n'
                             '    subprocess.run(["git", "-C", str(other), "config", "gc.auto", '
                             '"0"])\n'
                             '    subprocess.run(["git", "-C", str(other), "config", '
                             '"maintenance.auto", "false"])\n'
                             '    git(other, "am", "a.patch")\n', [])

    def test_a_clone_is_held_where_its_function_then_fetches(self):
        self.assert_problems('def tree():\n'
                             '    git_in(SOURCE, "clone", "-q", "a", "b")\n'
                             '    git_in(TREE, "fetch", "-q", "origin")\n'
                             'def read():\n'
                             '    git(ROOT, "clone", "-q", "--depth", "1", "a", "c")\n'
                             '    git(ROOT, "log")\n',
                             ["t.py: tree: a repository made by git clone lacks gc.auto 0 before "
                              "git starts maintenance in it (line 2)",
                              "t.py: tree: a repository made by git clone lacks maintenance.auto "
                              "false before git starts maintenance in it (line 2)"])

    def test_a_file_that_never_starts_maintenance_needs_neither(self):
        self.assert_problems('def make(root):\n'
                             '    git(root, "init", "-q")\n'
                             '    git(root, "add", "-A")\n', [])

    def test_a_script_in_a_string_is_held_by_its_config_lines(self):
        made = " ".join(("git", "init", '-q "{made}" &&\n'))
        unheld = f'SCRIPT = f"""\n{made}git -C "{{made}}" -c x=y \\\\\n    commit -q -m m\n"""\n'
        self.assert_problems(unheld, [
            "t.py: a script's git init: a repository lacks gc.auto 0 before git starts "
            "maintenance in it (line 1)",
            "t.py: a script's git init: a repository lacks maintenance.auto false before git "
            "starts maintenance in it (line 1)"])
        held = unheld.replace("git -C", 'git -C "{made}" config gc.auto 0 &&\n'
                              'git -C "{made}" config maintenance.auto false &&\ngit -C')
        self.assert_problems(held, [])

if __name__ == "__main__":
    unittest.main()
