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

# A git commit, merge, fetch, am, rebase, pull, or a push into the repository starts a detached
# `git maintenance run --auto`, which can still be writing under .git while a test removes the
# repository or copies it (docs/NOTES.md, R18). These two settings in a repository stop it there.
HELD_STILL = (("gc.auto", "0"), ("maintenance.auto", "false"))
STARTS_MAINTENANCE = ("commit", "merge", "fetch", "am", "rebase", "pull", "push", "cherry-pick",
                      "revert")
# The words a repository is made by, kept in one string so that this file's own reading of them
# is not itself a git init or clone written in a form it cannot read.
MAKES = tuple("init clone".split())
# The files read: what check.sh runs as script and comparison tests, and the scripts they run.
HELD_FILES = ("tests/scripts/test_*.py", "tests/compare/test_*.py", "scripts/*.py")
# The places that make a repository and give it neither setting, by file and function, with why:
# none of them is ever committed, merged, fetched or pushed into, or rebased.
LEFT_UNHELD = {
    ("scripts/check_hygiene.py", "exported_files"):
        "an empty repository, only listed against, never committed to",
    ("tests/scripts/test_check_hygiene.py", "Hygiene.setUp"):
        "the checked repository: the tests add and list files, never commit",
    ("tests/scripts/test_prove_checks.py", "EveryFaultApplies.setUpClass"):
        "a --shared clone that patches and mutations are applied to and read, never committed",
    ("tests/scripts/test_prove_checks.py", "ContentKeyOfTheRealTree.test_the_keyed_paths_are_"
                                           "those_git_lists_outside_the_five_classes"):
        "a --shared clone that is only listed and keyed",
    **{(f"tests/scripts/{file}", where): "a shallow clone that is only read"
       for file, where in (
           ("test_check_fuzz.py", "TieTest.test_a_clone_too_shallow_to_hold_the_commit_is_not_"
                                  "judged"),
           ("test_check_fuzz_resolved.py", "EntryTest.test_a_shallow_clone_lacking_the_row_s_"
                                           "commit_is_not_judged"),
           ("test_check_fuzz_resolved.py", "EntryTest.test_a_shallow_clone_names_the_reason_of_"
                                           "a_refusal"),
           ("test_check_ties.py", "MissingCommit.test_a_commit_a_shallow_clone_lacks_is_not_"
                                  "judged"),
           ("test_check_ties.py", "MissingCommit.test_a_difference_beside_a_commit_a_shallow_"
                                  "clone_lacks_fails"),
           ("test_check_ties.py", "MissingCommit.test_a_refusal_beside_a_shallow_clone_still_"
                                  "fails"),
           ("test_commit_ids.py", "Resolve.test_a_shallow_clone_lacks_a_row_s_commit_and_says_"
                                  "so"),
           ("test_commit_ids.py", "Check.test_a_shallow_clone_refuses_a_name_the_resolver_"
                                  "refuses"),
           ("test_commit_ids.py", "Check.test_a_shallow_clone_does_not_judge_what_it_lacks"))},
}
# Text that names git and then init or clone on one line and is never run as a script, by file
# and function, with why.
PROSE = {
    ("scripts/prove_checks.py", "<module>"):
        "the faults' descriptions and expected strings, which name what a fault breaks",
}
# A script's commands: the pieces of its text between line ends, &&, ||, ; and |.
SCRIPT_SPLIT = re.compile(r"\n|&&|\|\||;|\|")


def git_word_nodes(call):
    """The string literals a call hands git, or None for a call that does not run git: one
    whose command list or tuple starts with "git", or a helper with "git" in its name (git,
    scratch_git, git_in, self.git)."""
    for argument in call.args:
        if (isinstance(argument, (ast.List, ast.Tuple)) and argument.elts
                and isinstance(argument.elts[0], ast.Constant) and argument.elts[0].value == "git"):
            return [e for e in argument.elts if isinstance(e, ast.Constant)
                    and isinstance(e.value, str)]
    name = getattr(call.func, "id", None) or getattr(call.func, "attr", "")
    if "git" not in name:
        return None
    return [a for a in call.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]


def git_words(call):
    nodes = git_word_nodes(call)
    return None if nodes is None else [node.value for node in nodes]


def setting_of(words):
    """The (name, value) a `git config <name> <value>` call sets, or None."""
    if "config" in words:
        index = words.index("config")
        if tuple(words[index + 1:index + 3]) in HELD_STILL:
            return tuple(words[index + 1:index + 3])
    return None


def call_name(call):
    return getattr(call.func, "id", None) or getattr(call.func, "attr", None)


def made_in(call):
    """The expression naming the repository a making call makes: in a command list the folder
    after -C, else its last element; in a helper's arguments the last for a clone and the first
    for an init; with str(), / and .as_posix() taken off, down to a name or an attribute."""
    node = None
    for argument in call.args:
        if isinstance(argument, (ast.List, ast.Tuple)):
            elts = argument.elts
            words = [e.value if isinstance(e, ast.Constant) else None for e in elts]
            node = elts[words.index("-C") + 1] if "-C" in words[:-1] else elts[-1]
            break
    else:
        if call.args:
            words = [a.value for a in call.args if isinstance(a, ast.Constant)]
            node = call.args[-1] if MAKES[1] in words else call.args[0]
    while True:
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "str" and node.args:
            node = node.args[0]
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
              and node.func.attr == "as_posix"):
            node = node.func.value
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            node = node.left
        else:
            return node


def unheld_repositories(text, name="<text>", left=(), prose=()):
    """Each place in a file's text where a repository is made and not held still, as
    "<name>: <function>: ... (line <line>)".

    What it reads. A git call is a call with a list or tuple literal that starts with "git", or
    a call of a helper with "git" in its name; its words are its string literals. A making is
    such a call with the word init or clone. The next two calls in the making's own function,
    calls inside a call's arguments aside, must be git calls that set the two settings of
    HELD_STILL, or the next one a call of a function of the file that sets both and nothing
    else; any other call between, git or not, readable or not, fails. The functions named in
    `left` give theirs neither: a repository made there must have no git command that starts
    maintenance, read as a git call's word or as a call of a function of the file that runs
    one, after its making in that function where it is made in a local name, anywhere in its
    class where it is made in an attribute of self or cls, and anywhere in the file otherwise;
    and a function listed that makes none fails. A word init or clone written as a string
    literal of its own anywhere but as a word of a git call it reads fails, naming the place.
    In any other string or f-string but a docstring, each command, a piece of the text between
    line ends, &&, ||, ; and |, in which the word git comes before the word init or clone, in
    any form, is a making, whose next two commands with the word git must set the two settings;
    the functions named in `prose` hold such text that is never run.

    What it does not read. Which repository each git call names, beyond a listed place's: a
    setting given to another repository right after the making counts. A making whose words
    init or clone are put together at run time, as "in" + "it", or are read from a file or
    from outside this text. A docstring. Copies: a repository copied with its .git keeps its
    .git/config, so a copy of a held repository is held."""
    tree = ast.parse(text)
    problems, read_words, used = [], set(), set()
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    functions = [node for node in ast.walk(tree)
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
    docstrings = {node.body[0].value for node in ast.walk(tree)
                  if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                                       ast.AsyncFunctionDef))
                  and node.body and isinstance(node.body[0], ast.Expr)
                  and isinstance(node.body[0].value, ast.Constant)}
    qualnames, classes = {}, {}

    def name_functions(node, prefix, owner):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                name_functions(child, f"{prefix}{child.name}.", child)
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qualnames[child] = prefix + child.name
                classes[child] = owner
                name_functions(child, f"{prefix}{child.name}.", owner)
            else:
                name_functions(child, prefix, owner)

    name_functions(tree, "", None)

    def where(node):
        while node in parents:
            node = parents[node]
            if node in qualnames:
                return qualnames[node]
        return "<module>"

    def own_calls(scope):
        """The calls in scope that are not inside a function defined within it, in order."""
        found, stack = [], list(ast.iter_child_nodes(scope))
        while stack:
            node = stack.pop()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                continue
            if isinstance(node, ast.Call):
                found.append(node)
            stack.extend(ast.iter_child_nodes(node))
        return sorted(found, key=lambda call: (call.lineno, call.col_offset))

    def inside(node, outer):
        while node in parents:
            node = parents[node]
            if node is outer:
                return True
        return False

    runs_git, starters, holders = set(), set(), set()
    for function in functions:
        words = [git_words(call) for call in own_calls(function)]
        if any(w is not None for w in words):
            runs_git.add(function.name)
        if any(w and set(w) & set(STARTS_MAINTENANCE) for w in words):
            starters.add(function.name)
        body = [s for s in function.body if not (isinstance(s, ast.Expr)
                                                 and isinstance(s.value, ast.Constant))]
        settings = [setting_of(git_words(s.value) or []) if isinstance(s, ast.Expr)
                    and isinstance(s.value, ast.Call) else None for s in body]
        if body and None not in settings and set(settings) == set(HELD_STILL):
            holders.add(function.name)

    def kind(call):
        nodes = git_word_nodes(call)
        if nodes is not None:
            read_words.update(nodes)
            words = [node.value for node in nodes]
            made = [word for word in words if word in MAKES]
            if made:
                return made[0]
            if setting_of(words):
                return setting_of(words)
            return "starts" if set(words) & set(STARTS_MAINTENANCE) else "git"
        if call_name(call) in holders:
            return "holds"
        if call_name(call) in starters:
            return "starts"
        return "other"

    def starts_in(scope, after=None):
        """Whether a call in scope, or after the given call within it, starts maintenance."""
        calls = (call for call in ast.walk(scope) if isinstance(call, ast.Call))
        return any(kind(call) == "starts" for call in calls
                   if after is None or (call.lineno, call.col_offset) > after)

    for scope in (tree, *functions):
        calls = own_calls(scope)
        kinds = [kind(call) for call in calls]
        place = qualnames.get(scope, "<module>")
        for index, call in enumerate(calls):
            what = kinds[index]
            if what not in MAKES:
                continue
            if place in left:
                used.add(place)
                target = made_in(call)
                locals_ = {node.id for node in ast.walk(scope)
                           if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)}
                if isinstance(target, ast.Name) and target.id in locals_ and scope in qualnames:
                    starts = starts_in(scope, (call.lineno, call.col_offset))
                elif (isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                      and target.value.id in ("self", "cls") and classes.get(scope)):
                    starts = starts_in(classes[scope])
                else:
                    starts = starts_in(tree)
                if starts:
                    problems.append(f"{name}: {place}: a repository made by git {what} is "
                                    f"listed as never committed to, and git starts maintenance "
                                    f"where it can reach it (line {call.lineno})")
                continue
            followers, have = [], set()
            for c, k in zip(calls[index + 1:], kinds[index + 1:]):
                if inside(c, call) or any(inside(c, f) for f in followers):
                    continue
                followers.append(c)
                if k == "holds":
                    have = set(HELD_STILL)
                elif k in HELD_STILL:
                    have.add(k)
                else:
                    break
                if have == set(HELD_STILL) or len(followers) == 2:
                    break
            for setting in HELD_STILL:
                if setting not in have:
                    problems.append(f"{name}: {place}: a repository made by git {what} lacks "
                                    f"{setting[0]} {setting[1]} before any other call in it "
                                    f"(line {call.lineno})")
    for node in ast.walk(tree):
        if (isinstance(node, ast.Constant) and node.value in MAKES and node not in read_words
                and where(node) not in left):
            problems.append(f"{name}: {where(node)}: git {node.value} written in a form this "
                            f"test does not read (line {node.lineno})")
        if node in docstrings:
            continue
        if isinstance(node, ast.JoinedStr):
            script = "{}".join(part.value for part in node.values
                               if isinstance(part, ast.Constant))
        elif (isinstance(node, ast.Constant) and isinstance(node.value, str)
              and not isinstance(parents.get(node), ast.JoinedStr)):
            script = node.value
        else:
            continue
        commands = [command for command in SCRIPT_SPLIT.split(script.replace("\\\n", " "))
                    if re.search(r"\bgit\b", command)]
        for index, command in enumerate(commands):
            made = re.search(r"\bgit\b.*?\b(" + "|".join(MAKES) + r")\b", command)
            if not made:
                continue
            if where(node) in prose:
                used.add(where(node))
                continue
            have = set()
            for setting_command in commands[index + 1:index + 3]:
                for setting in HELD_STILL:
                    if re.search(r"\bconfig\s+" + re.escape(setting[0]) + r"\s+" + setting[1]
                                 + r"\s*$", setting_command):
                        have.add(setting)
            for setting in HELD_STILL:
                if setting not in have:
                    problems.append(f"{name}: {where(node)}: a repository a script's git "
                                    f"{made.group(1)} makes lacks {setting[0]} {setting[1]} "
                                    f"before any other git command in it (line {node.lineno})")
    for place in sorted(set(left) - used):
        problems.append(f"{name}: {place}: listed as making a repository it never commits to, "
                        f"and makes none")
    for place in sorted(set(prose) - used):
        problems.append(f"{name}: {place}: listed as text that names a making and is never "
                        f"run, and holds none")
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
    git(decoy, "config", "gc.auto", "0")
    git(decoy, "config", "maintenance.auto", "false")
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


def made_up(text):
    """Made-up source for the guard's own tests, written with INIT and CLONE so that this file's
    text names no making itself."""
    return text.replace("INIT", MAKES[0]).replace("CLONE", MAKES[1])


class HeldStill(unittest.TestCase):
    """Reviews R18-1 and R19: every repository a test or a script makes has gc.auto 0 and
    maintenance.auto false before any other call in it, which might start git's detached
    maintenance there, but the places LEFT_UNHELD names with why."""

    def test_every_repository_made_is_held_still(self):
        files = sorted(path for pattern in HELD_FILES for path in REPO_ROOT.glob(pattern))
        names = [path.relative_to(REPO_ROOT).as_posix() for path in files]
        self.assertEqual(sorted({file for file, _ in (*LEFT_UNHELD, *PROSE)} - set(names)), [])
        made = 0
        for path, name in zip(files, names):
            text = path.read_text(encoding="utf-8")
            made += sum(1 for call in ast.walk(ast.parse(text)) if isinstance(call, ast.Call)
                        and set(MAKES) & set(git_words(call) or ()))
            with self.subTest(file=name):
                left = {place for file, place in LEFT_UNHELD if file == name}
                prose = {place for file, place in PROSE if file == name}
                problems = unheld_repositories(text, name, left, prose)
                if problems:
                    self.fail("\n".join(problems))
        # Not passed by reading nothing: the git init and git clone calls it found.
        self.assertGreater(made, 20)

    def assert_problems(self, text, expected, left=(), prose=()):
        self.assertEqual(unheld_repositories(made_up(text), "t.py", left, prose),
                         [made_up(line) for line in expected])

    def lacks(self, where, what, line, settings=HELD_STILL):
        return [f"t.py: {where}: a repository made by git {what} lacks {name} {value} before any "
                f"other call in it (line {line})" for name, value in settings]

    def test_a_repository_made_with_neither_setting_is_named_with_both(self):
        self.assert_problems('def make(root):\n'
                             '    git(root, "INIT", "-q")\n'
                             '    git(root, "add", "-A")\n', self.lacks("make", "INIT", 2))

    def test_one_setting_alone_or_a_setting_after_another_call_is_named(self):
        self.assert_problems('def make(root):\n'
                             '    git(root, "INIT", "-q")\n'
                             '    git(root, "config", "gc.auto", "0")\n'
                             '    commit(root)\n'
                             '    git(root, "config", "maintenance.auto", "false")\n'
                             'def commit(root):\n'
                             '    subprocess.run(["git", "-C", str(root), "commit", "-q"])\n',
                             self.lacks("make", "INIT", 2, HELD_STILL[1:]))

    def test_a_repository_whose_commits_are_in_other_functions_is_held_too(self):
        self.assert_problems('class T:\n'
                             '    def setUp(self):\n'
                             '        scratch_git(self.root, "INIT", "-q")\n'
                             '    def test(self):\n'
                             '        scratch_git(self.root, "merge", "side")\n',
                             self.lacks("T.setUp", "INIT", 3))

    def test_both_settings_directly_or_through_a_helper_hold_it(self):
        self.assert_problems('def hold(root):\n'
                             '    """Doc."""\n'
                             '    git(root, "config", "gc.auto", "0")\n'
                             '    git(root, "config", "maintenance.auto", "false")\n'
                             'def make(root, other):\n'
                             '    git(root, "INIT", "-q")\n'
                             '    hold(root)\n'
                             '    git(root, "commit", "-q")\n'
                             '    subprocess.run(["git", "INIT", str(other)])\n'
                             '    subprocess.run(["git", "-C", str(other), "config", "gc.auto", '
                             '"0"])\n'
                             '    subprocess.run(["git", "-C", str(other), "config", '
                             '"maintenance.auto", "false"])\n'
                             '    git(other, "am", "a.patch")\n', [])

    def test_a_git_call_written_as_a_tuple_is_read(self):
        self.assert_problems('class T:\n'
                             '    def setUp(self):\n'
                             '        subprocess.run(("git", "-C", str(self.repo), "INIT", "-q"))\n'
                             '        git(self.repo, "commit", "-q", "-m", "one")\n',
                             self.lacks("T.setUp", "INIT", 3))

    def test_a_clone_is_held_where_it_is_made_whatever_another_method_does(self):
        self.assert_problems('class T:\n'
                             '    def setUp(self):\n'
                             '        git(ROOT, "CLONE", "-q", "a", str(self.tree))\n'
                             '    def test(self):\n'
                             '        git(self.tree, "fetch", "-q", "origin")\n',
                             self.lacks("T.setUp", "CLONE", 3))

    def test_a_repository_rebased_pulled_or_pushed_into_is_held_too(self):
        for command in ("rebase", "pull", "push"):
            with self.subTest(command=command):
                self.assert_problems('def make(root):\n'
                                     '    git(root, "INIT", "-q")\n'
                                     f'    git(root, "{command}", "-q", "origin")\n',
                                     self.lacks("make", "INIT", 2))

    def test_any_call_between_the_making_and_its_settings_is_named(self):
        """Review R19-6, N2: a command list kept in a variable is not read, so it fails."""
        self.assert_problems('def make(root):\n'
                             '    git(root, "INIT", "-q")\n'
                             '    command = ["git", "-C", str(root), "commit", "-q"]\n'
                             '    subprocess.run(command, check=True)\n'
                             '    git(root, "config", "gc.auto", "0")\n'
                             '    git(root, "config", "maintenance.auto", "false")\n',
                             self.lacks("make", "INIT", 2))

    def test_a_making_written_in_a_form_it_does_not_read_is_named(self):
        self.assert_problems('ARGS = ("INIT", "-q")\n'
                             'def make(root):\n'
                             '    run_it(["git", "-C", str(root), *ARGS])\n',
                             ["t.py: <module>: git INIT written in a form this test does not "
                              "read (line 1)"])

    def test_a_listed_place_needs_neither_but_nothing_that_reaches_it_starts_maintenance(self):
        """Review R19-5, N1: held where its repository can be reached, not only in its function."""
        local = ('class T:\n'
                 '    def test(self):\n'
                 '        shallow = ROOT / "b"\n'
                 '        git(ROOT, "CLONE", "-q", "--depth", "1", "a", str(shallow))\n'
                 '        git(shallow, "log")\n'
                 '    def other(self):\n'
                 '        git(self.repo, "commit", "-q")\n')
        self.assert_problems(local, [], left={"T.test"})
        listed = ["t.py: T.test: a repository made by git CLONE is listed as never committed to, "
                  "and git starts maintenance where it can reach it (line 4)"]
        self.assert_problems(local.replace('"log"', '"rebase", "main"'), listed,
                             left={"T.test"})
        in_self = ('class T:\n'
                   '    def setUp(self):\n'
                   '        subprocess.run(["git", "-C", str(self.root), "INIT", "-q"])\n'
                   '    def test(self):\n'
                   '        subprocess.run(["git", "-C", str(self.root), "commit", "-q"])\n'
                   'class U:\n'
                   '    def test(self):\n'
                   '        git(self.repo, "commit", "-q")\n')
        self.assert_problems(in_self, ["t.py: T.setUp: a repository made by git INIT is listed "
                                       "as never committed to, and git starts maintenance where "
                                       "it can reach it (line 3)"], left={"T.setUp"})
        self.assert_problems(in_self.replace('"commit", "-q"])', '"status"])'), [],
                             left={"T.setUp"})
        self.assert_problems(local, ["t.py: T.gone: listed as making a repository it never "
                                     "commits to, and makes none"], left={"T.test", "T.gone"})

    def test_a_script_in_a_string_is_held_by_its_next_two_git_commands(self):
        unheld = ('SCRIPT = f"""\nmkdir "{made}" && git -C "{made}" INIT -q &&\n'
                  'git -C "{made}" -c x=y \\\\\n    commit -q -m m\n"""\n')
        lacks = ["t.py: <module>: a repository a script's git INIT makes lacks gc.auto 0 before "
                 "any other git command in it (line 1)",
                 "t.py: <module>: a repository a script's git INIT makes lacks maintenance.auto "
                 "false before any other git command in it (line 1)"]
        self.assert_problems(unheld, lacks)
        held = unheld.replace('&&\ngit -C', '&&\ngit -C "{made}" config gc.auto 0 &&\n'
                              'git -C "{made}" config maintenance.auto false &&\ngit -C')
        self.assert_problems(held, [])
        self.assert_problems(held.replace("maintenance.auto false", "core.x y"), lacks[1:])

    def test_a_script_making_in_any_option_form_is_read(self):
        """Review R19-6, N3 and N4: git before init or clone on one command, in any form."""
        for making in ('git -c INIT.defaultBranch=main INIT -q "{made}"',
                       'env X=1 git INIT -q "{made}"', 'git --bare CLONE a "{made}"'):
            with self.subTest(making=making):
                what = "CLONE" if "CLONE" in making else "INIT"
                text = f'SCRIPT = f"""\n{making} &&\ngit -C "{{made}}" commit -q -m m\n"""\n'
                self.assert_problems(text, [
                    f"t.py: <module>: a repository a script's git {what} makes lacks {name} "
                    f"{value} before any other git command in it (line 1)"
                    for name, value in HELD_STILL])

    def test_text_that_names_a_making_is_read_unless_listed_as_never_run(self):
        text = 'DESCRIBE = "a repository made by git INIT lacks a setting"\n'
        self.assert_problems(text, [
            f"t.py: <module>: a repository a script's git INIT makes lacks {name} {value} "
            "before any other git command in it (line 1)" for name, value in HELD_STILL])
        self.assert_problems(text, [], prose={"<module>"})
        self.assert_problems('X = 1\n', ["t.py: <module>: listed as text that names a making "
                                         "and is never run, and holds none"],
                             prose={"<module>"})

    def test_a_copy_with_its_git_folder_keeps_the_settings(self):
        """Why copies are not read: the one copy the tests make with its .git, of
        test_check_ties.py's repository, carries the settings it was made with."""
        SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
        scratch = Path(tempfile.mkdtemp(dir=SCRATCH_ROOT))
        self.addCleanup(shutil.rmtree, scratch)
        make_repo(scratch / "made", "made\n")
        shutil.copytree(scratch / "made", scratch / "copy", symlinks=True)
        for setting, value in HELD_STILL:
            self.assertEqual(git(scratch / "copy", "config", "--get", setting), value)

    def test_the_prover_holds_its_tree_still_whether_or_not_it_made_it(self):
        """Review R19-2: prepare_tree sets both on every preparation, not only on a fresh clone."""
        SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
        scratch = Path(tempfile.mkdtemp(dir=SCRATCH_ROOT))
        self.addCleanup(shutil.rmtree, scratch)
        make_repo(scratch / "source", "source\n")
        for run in ("fresh", "again"):
            with self.subTest(run=run):
                done = subprocess.run([sys.executable, "-I", "-c", PROVER_CLONE,
                                       str(REPO_ROOT / "scripts"), str(scratch / "source"),
                                       str(scratch / "work")], capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, said(done.stderr))
                self.assertIn("googletest-src is not fetched", done.stdout)
                for setting, value in HELD_STILL:
                    self.assertEqual(git(scratch / "work" / "tree", "config", "--get", setting),
                                     value)
                    git(scratch / "work" / "tree", "config", "--unset", setting)


if __name__ == "__main__":
    unittest.main()
