#!/usr/bin/env python3
"""Tests for scripts/commit_ids.py, the resolver of cited commit ids, and for the rules
scripts/check_ties.py holds the map and the cited ids to. Run with:

    python3 -I tests/scripts/test_commit_ids.py

Each test builds a small git repository of its own under the repo's gitignored build/ folder,
with a commit of its history, a commit that is merely an object in its store, made with git
commit-tree and reached by no ref, and ids that name no object at all, as the ids of the earlier
history name nothing in a clone of this one. The ids are made when the test runs, so no hex word
here is one the scan of the tree would have to judge. The last tests read the real tree: the
committed map holds, and every id the results files store resolves.
"""

import contextlib
import dataclasses
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Git exports GIT_DIR and its kin to hooks and to `git rebase --exec`. Inherited, they would
# turn this file's git calls on the caller's repository instead of its own scratch ones: git's
# own list of a repository's variables goes, and GIT_NAMESPACE, before anything here runs git.
for git_variable in (*subprocess.run(["git", "rev-parse", "--local-env-vars"], check=True,
                                     capture_output=True, text=True).stdout.split(),
                     "GIT_NAMESPACE"):
    os.environ.pop(git_variable, None)

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRATCH_ROOT = REPO_ROOT / "build" / "test_commit_ids"

sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "tests" / "scripts"))
import check_hygiene  # noqa: E402
import check_ties  # noqa: E402
import commit_ids  # noqa: E402
from test_git_env import git  # noqa: E402

EXPORTED = check_hygiene.exported_tree(REPO_ROOT)
NO_HISTORY = "an exported tree has no git history, which this test reads"
PINS = {"days": {}, "slices": {}}


def made_up(seed, length=40):
    """An id that names nothing: a digest of the seed, holding a letter and a digit."""
    word = hashlib.sha256(seed.encode()).hexdigest()[:length]
    assert any(c.isalpha() for c in word) and any(c.isdigit() for c in word), seed
    return word


def write(root, name, text):
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text, encoding="utf-8")


def map_text(*rows):
    return commit_ids.HEADER + "\n" + "".join(",".join(row) + "\n" for row in rows)


class Fixture:
    """A repository whose first commit is `code`; `stray`, a commit with the same tree that no
    ref reaches; `side`, a commit of another branch; and `head`, the last commit."""

    def __init__(self, root):
        self.root = root
        root.mkdir(parents=True)
        git(root, "init", "-q")
        git(root, "config", "gc.auto", "0")
        git(root, "config", "maintenance.auto", "false")
        write(root, "src/a.cpp", "first\n")
        write(root, "scripts/data_pins.json", json.dumps(PINS) + "\n")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "the code")
        self.code = git(root, "rev-parse", "HEAD")
        self.tree = git(root, "rev-parse", "HEAD^{tree}")
        self.stray = git(root, "commit-tree", self.tree, "-m", "the same tree, reached by no ref")
        git(root, "checkout", "-q", "-b", "side")
        write(root, "docs/side.md", "side\n")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "a side branch")
        self.side = git(root, "rev-parse", "HEAD")
        git(root, "checkout", "-q", "-")
        write(root, "docs/later.md", "later\n")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "later")
        self.head = git(root, "rev-parse", "HEAD")
        self.head_tree = git(root, "rev-parse", "HEAD^{tree}")

    def commit(self, message="more"):
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", message)
        self.head = git(self.root, "rev-parse", "HEAD")
        return self.head

    def resolve(self, form):
        return commit_ids.Resolver(self.root).resolve(form)


class FixtureTest(unittest.TestCase):
    def setUp(self):
        SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
        self.dir = Path(tempfile.mkdtemp(dir=SCRATCH_ROOT))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.repo = Fixture(self.dir / "repo")
        self.root = self.repo.root


class Resolve(FixtureTest):
    def test_a_commit_of_heads_history_resolves_by_any_form(self):
        for form in (self.repo.code, self.repo.code[:12], self.repo.code[:7]):
            with self.subTest(form=form):
                answer = self.repo.resolve(form)
                self.assertEqual((answer.state, answer.commit),
                                 (commit_ids.RESOLVED, self.repo.code))

    def test_a_commit_merely_in_the_store_is_refused(self):
        for form in (self.repo.stray, self.repo.stray[:12]):
            with self.subTest(form=form):
                answer = self.repo.resolve(form)
                self.assertEqual(answer.state, commit_ids.OUTSIDE)
                self.assertIsNone(answer.commit)
                self.assertEqual(answer.held, self.repo.stray)
                self.assertIn("an object merely in the store", answer.reason)

    def test_a_commit_of_another_branch_is_refused(self):
        answer = self.repo.resolve(self.repo.side)
        self.assertEqual((answer.state, answer.commit), (commit_ids.OUTSIDE, None))

    def test_an_id_naming_nothing_with_no_row_is_refused(self):
        answer = self.repo.resolve(made_up("nothing"))
        self.assertEqual((answer.state, answer.commit), (commit_ids.ABSENT, None))
        self.assertIn("names no commit this checkout holds, and no row", answer.reason)

    def test_an_id_of_the_earlier_history_resolves_through_its_row(self):
        earlier = made_up("earlier")
        write(self.root, commit_ids.MAP, map_text((earlier, self.repo.code, self.repo.tree)))
        for form in (earlier, earlier[:12], earlier[:7]):
            with self.subTest(form=form):
                answer = self.repo.resolve(form)
                self.assertEqual((answer.state, answer.commit),
                                 (commit_ids.RESOLVED, self.repo.code))
                self.assertEqual(answer.row.cited_id, earlier)

    def test_a_form_longer_than_the_row_s_id_is_no_form_of_it(self):
        earlier = made_up("earlier")
        write(self.root, commit_ids.MAP, map_text((earlier[:12], self.repo.code,
                                                    self.repo.tree)))
        self.assertEqual(self.repo.resolve(earlier).state, commit_ids.ABSENT)

    def test_a_row_wins_over_the_store_and_the_history(self):
        # The stray commit and HEAD each resolve otherwise; a row for their form decides. A
        # row's own id may not be a form of a commit of HEAD's history (the next test), so the
        # row HEAD's short form matches is an earlier id that shares HEAD's first seven digits.
        shared = self.repo.head[:7] + made_up("shares HEAD's first seven", 5)
        self.assertFalse(self.repo.head.startswith(shared))
        write(self.root, commit_ids.MAP, map_text(
            *sorted(((self.repo.stray[:12], self.repo.code, self.repo.tree),
                     (shared, self.repo.code, self.repo.tree)))))
        for form in (self.repo.stray[:12], self.repo.head[:7]):
            with self.subTest(form=form):
                self.assertEqual(self.repo.resolve(form).commit, self.repo.code)

    def test_a_row_whose_id_is_a_form_of_a_commit_of_the_history_is_refused(self):
        # Such a row would send a commit of this history, which resolves to itself, elsewhere.
        write(self.root, commit_ids.MAP, map_text((self.repo.head[:12], self.repo.code,
                                                    self.repo.tree)))
        for form in (self.repo.head[:12], self.repo.head[:7]):
            with self.subTest(form=form):
                answer = self.repo.resolve(form)
                self.assertEqual((answer.state, answer.commit), (commit_ids.REFUSED, None))
                self.assertIn(f"has the id {self.repo.head[:12]}, a form of "
                              f"{self.repo.head[:12]}, a commit of HEAD's history, which the row "
                              f"would send to {self.repo.code[:12]}", answer.reason)
        # The whole id is no form of the row's shorter id, and resolves to itself.
        self.assertEqual(self.repo.resolve(self.repo.head).commit, self.repo.head)
        # A commit merely in the store is no commit of the history: its row stands.
        write(self.root, commit_ids.MAP, map_text((self.repo.stray[:12], self.repo.code,
                                                    self.repo.tree)))
        self.assertEqual(self.repo.resolve(self.repo.stray[:12]).commit, self.repo.code)

    def test_a_form_of_two_rows_is_refused(self):
        stem = made_up("stem", 12)
        first, second = stem + made_up("one", 28), stem + made_up("two", 28)
        write(self.root, commit_ids.MAP, map_text(
            *sorted(((first, self.repo.code, self.repo.tree),
                     (second, self.repo.head, self.repo.head_tree)))))
        answer = self.repo.resolve(stem)
        self.assertEqual((answer.state, answer.commit), (commit_ids.REFUSED, None))
        self.assertIn("is a form of 2 rows", answer.reason)
        self.assertEqual(self.repo.resolve(first).commit, self.repo.code)

    def test_a_row_whose_tree_is_false_is_refused(self):
        earlier = made_up("earlier")
        write(self.root, commit_ids.MAP, map_text((earlier, self.repo.code,
                                                    self.repo.head_tree)))
        answer = self.repo.resolve(earlier)
        self.assertEqual((answer.state, answer.commit), (commit_ids.REFUSED, None))
        self.assertIn(f"whose tree is {self.repo.tree[:12]}, not the row's "
                      f"{self.repo.head_tree[:12]}", answer.reason)

    def test_a_row_whose_commit_is_not_in_heads_history_is_refused(self):
        earlier = made_up("earlier")
        for commit, state in ((made_up("no commit"), commit_ids.ABSENT),
                              (self.repo.stray, commit_ids.OUTSIDE),
                              (self.repo.side, commit_ids.OUTSIDE)):
            with self.subTest(commit=commit):
                write(self.root, commit_ids.MAP, map_text((earlier, commit, self.repo.tree)))
                answer = self.repo.resolve(earlier)
                self.assertEqual((answer.state, answer.commit), (state, None))
                self.assertIn(f"names {commit[:12]}", answer.reason)

    def test_what_is_no_id_is_refused(self):
        for form in ("HEAD", "main", self.repo.code[:6], self.repo.code.upper(), "", None):
            with self.subTest(form=form):
                answer = self.repo.resolve(form)
                self.assertEqual((answer.state, answer.commit), (commit_ids.REFUSED, None))
                self.assertIn("is not a commit id", answer.reason)

    def test_a_ref_named_like_an_id_is_not_taken_for_it(self):
        name = made_up("a branch", 12)
        git(self.root, "branch", name, self.repo.code)
        answer = self.repo.resolve(name)
        self.assertEqual((answer.state, answer.commit), (commit_ids.ABSENT, None))

    def test_a_ref_named_like_a_held_commit_s_id_is_named_as_a_ref(self):
        # git reads the branch before the id, so its answer is the branch's commit; the reason
        # says the form is a ref's name, not that no commit this checkout holds has that id.
        name = self.repo.code[:12]
        git(self.root, "branch", name, self.repo.head)
        answer = self.repo.resolve(name)
        self.assertEqual((answer.state, answer.commit), (commit_ids.ABSENT, None))
        self.assertIn("is the name of a ref here, which git reads before an id, and a ref's "
                      "name is not taken for an id", answer.reason)
        self.assertNotIn("names no commit this checkout holds", answer.reason)
        # A form no ref is named resolves as ever.
        self.assertEqual(self.repo.resolve(self.repo.code[:11]).commit, self.repo.code)

    def test_a_map_that_is_not_well_formed_resolves_nothing(self):
        write(self.root, commit_ids.MAP, "cited,commit,tree\n")
        answer = self.repo.resolve(self.repo.code)
        self.assertEqual((answer.state, answer.commit), (commit_ids.REFUSED, None))
        self.assertIn("scripts/commit_ids.csv is not well formed", answer.reason)

    def test_a_shallow_clone_lacks_a_row_s_commit_and_says_so(self):
        earlier = made_up("earlier")
        write(self.root, commit_ids.MAP, map_text((earlier, self.repo.code, self.repo.tree)))
        self.repo.commit("the map")
        shallow = self.dir / "shallow"
        subprocess.run(["git", "clone", "-q", "--depth", "1", self.root.as_uri(), str(shallow)],
                       check=True, capture_output=True)
        git(shallow, "config", "gc.auto", "0")
        git(shallow, "config", "maintenance.auto", "false")
        answer = commit_ids.Resolver(shallow).resolve(earlier)
        self.assertEqual((answer.state, answer.commit), (commit_ids.ABSENT, None))

    def test_git_that_fails_or_cannot_be_run_is_a_git_failure(self):
        with mock.patch.object(commit_ids.subprocess, "run", side_effect=FileNotFoundError("git")):
            with self.assertRaisesRegex(commit_ids.GitFailed, "git cannot be run"):
                commit_ids.Resolver(self.root).resolve(self.repo.code)
        refused = subprocess.CompletedProcess(["git"], 128, "", "fatal: bad object HEAD\n")
        with mock.patch.object(commit_ids.subprocess, "run", return_value=refused):
            with self.assertRaisesRegex(commit_ids.GitFailed, "git .* exited 128: "
                                                              "fatal: bad object HEAD"):
                commit_ids.Resolver(self.root).resolve(self.repo.code)


class Form(unittest.TestCase):
    """The map's own rules: scripts/commit_ids.csv is well formed."""

    def problems(self, text):
        return commit_ids.parse(text)[1]

    def test_a_well_formed_map_has_rows_and_no_problem(self):
        first, second = sorted((made_up("a"), made_up("b", 12)))
        rows, problems = commit_ids.parse(map_text((first, made_up("c"), made_up("d")),
                                                   (second, made_up("e"), made_up("f"))))
        self.assertEqual(problems, [])
        self.assertEqual([row.cited_id for row in rows], [first, second])
        self.assertEqual([row.line for row in rows], [2, 3])

    def test_no_map_is_no_rows(self):
        self.assertEqual(commit_ids.parse(None), ([], []))

    def test_each_way_a_map_is_not_well_formed(self):
        full, other = made_up("full"), made_up("other")
        cases = {
            "the header is not cited_id,commit,tree": "id,commit,tree\n",
            "does not end with a newline": map_text((full, full, full)).rstrip("\n"),
            "2 columns, not 3": map_text((full, full)),
            "4 columns, not 3": map_text((full, full, full, full)),
            "cited_id": map_text((full[:6], full, full)),
            "commit": map_text((full, full[:39], full)),
            "tree": map_text((full, full, full.upper())),
            "is out of order": map_text(*sorted(((full, full, full), (other, full, full)),
                                                reverse=True)),
            "is a second row for the id": map_text((full, full, full), (full, other, other)),
            "is a form of line 3's": map_text((full[:12], full, full), (full, other, other)),
        }
        for words, text in cases.items():
            with self.subTest(words=words):
                problems = self.problems(text)
                self.assertTrue(any(words in problem for problem in problems), problems)


class Check(FixtureTest):
    """check_ties.py's rules for the map and for every place an id must resolve, run as the step
    runs it, on a repository whose results file cites an id of the earlier history."""

    def setUp(self):
        super().setUp()
        self.earlier = made_up("earlier")
        self.rows = [(self.earlier, self.repo.code, self.repo.tree)]
        write(self.root, "results/census-10302019.json",
              json.dumps({"commit": self.earlier[:12]}) + "\n")
        self.listed = mock.patch.object(check_ties, "NOT_IDS", ())
        self.listed.start()
        self.addCleanup(self.listed.stop)

    def run_check(self, root=None, commit=True, *arguments):
        if commit:
            write(self.root, commit_ids.MAP, map_text(*sorted(self.rows)))
            write(self.root, "docs/notes.md", "".join(f"{row[0]}\n" for row in self.rows))
            self.repo.commit()
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = check_ties.main(["--repo", str(root or self.root), *arguments])
        return code, out.getvalue(), err.getvalue()

    def test_an_earlier_id_with_its_row_is_judged_at_the_row_s_commit(self):
        code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_OK, err)
        self.assertIn(f"census-10302019.json: ok, nothing it measures changed since "
                      f"{self.earlier[:12]} (census)", out)
        write(self.root, "src/a.cpp", "changed\n")
        code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_REFUSED, out)
        self.assertIn(f"measured at {self.earlier[:12]}, and what it measures changed since: "
                      "src/a.cpp", err)

    def test_an_earlier_id_with_no_row_is_refused(self):
        self.rows = [(made_up("another"), self.repo.code, self.repo.tree)]
        code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_REFUSED, out)
        self.assertIn(f"census-10302019.json: {self.earlier[:12]} is in no commit of this "
                      "checkout's full history", err)

    def test_a_results_commit_merely_in_the_store_is_refused(self):
        write(self.root, "results/census-10302019.json",
              json.dumps({"commit": self.repo.stray}) + "\n")
        code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_REFUSED, out)
        self.assertIn(f"census-10302019.json: {self.repo.stray[:12]} is not in HEAD's history",
                      err)

    def test_a_row_whose_commit_is_not_in_the_history_fails(self):
        for commit in (made_up("no commit"), self.repo.stray):
            with self.subTest(commit=commit):
                self.rows = [(self.earlier, commit, self.repo.tree)]
                code, out, err = self.run_check()
                self.assertEqual(code, check_ties.EXIT_REFUSED, out)
                self.assertIn(f"check_ties: scripts/commit_ids.csv:2: {self.earlier}: its row, "
                              f"scripts/commit_ids.csv:2, names {commit[:12]}, which", err)

    def test_a_row_whose_tree_is_false_fails(self):
        self.rows = [(self.earlier, self.repo.code, self.repo.head_tree)]
        code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_REFUSED, out)
        self.assertIn(f"check_ties: scripts/commit_ids.csv:2: {self.earlier}: its row, "
                      f"scripts/commit_ids.csv:2, names {self.repo.code[:12]}, whose tree is "
                      f"{self.repo.tree[:12]}, not the row's {self.repo.head_tree[:12]}", err)

    def test_a_row_no_file_cites_fails(self):
        uncited = made_up("uncited")
        code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_OK, err)
        write(self.root, commit_ids.MAP, map_text(*sorted(
            self.rows + [(uncited, self.repo.code, self.repo.tree)])))
        code, out, err = self.run_check(commit=False)
        self.assertEqual(code, check_ties.EXIT_REFUSED, out)
        self.assertIn(f"{uncited} stands as a whole word in no tracked file but the map: no "
                      "file cites it", err)

    def test_a_form_of_two_rows_fails(self):
        second = self.earlier[:12] + made_up("second", 28)
        self.rows.append((second, self.repo.head, self.repo.head_tree))
        code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_REFUSED, out)
        self.assertIn(f"check_ties: results/census-10302019.json: {self.earlier[:12]} is a form "
                      "of 2 rows of scripts/commit_ids.csv (line 2, line 3)", err)

    def test_a_row_s_id_that_is_a_form_of_a_commit_of_the_history_fails(self):
        # A row for the first commit's own short form, sending it to the later commit: no
        # results file cites it, so the map's own rule alone refuses it.
        later = self.repo.head
        self.rows.append((self.repo.code[:12], later, self.repo.head_tree))
        code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_REFUSED, out)
        self.assertIn(f": {self.repo.code[:12]} is a form of {self.repo.code[:12]}, a commit of "
                      f"HEAD's history, which the row would send to {later[:12]}: a row is for "
                      "an id of the earlier history alone", err)
        self.assertIn("census-10302019.json: ok", out)

    def test_a_missing_map_is_named(self):
        code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_OK, err)
        self.assertNotIn("is missing", err)
        git(self.root, "rm", "-q", commit_ids.MAP)
        self.repo.commit("no map")
        code, out, err = self.run_check(commit=False)
        self.assertEqual(code, check_ties.EXIT_REFUSED, out)
        self.assertIn(f"census-10302019.json: {self.earlier[:12]} is in no commit", err)
        self.assertIn("check_ties: scripts/commit_ids.csv is missing: an id of the earlier "
                      "history resolves only through its row there", err)

    def test_a_row_s_id_that_is_a_form_of_another_s_fails(self):
        self.rows.append((self.earlier[:12], self.repo.code, self.repo.tree))
        code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_REFUSED, out)
        self.assertIn(f"{self.earlier[:12]} is a form of line 3's {self.earlier} too", err)

    def test_the_id_in_a_results_file_s_name_must_resolve(self):
        gate = made_up("a gate", 12)
        write(self.root, f"results/fuzz-gate-{gate}.json",
              json.dumps({"header": {"commit": self.repo.code}}) + "\n")
        code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_REFUSED, out)
        self.assertIn(f"fuzz-gate-{gate}.json: its name's {gate} names no commit this checkout "
                      "holds, and no row", err)
        (self.root / f"results/fuzz-gate-{gate}.json").rename(
            self.root / f"results/fuzz-gate-{self.earlier[:12]}.json")
        code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_OK, err)

    def test_the_id_in_a_pinned_name_must_resolve(self):
        kept = made_up("kept", 12)
        pins = dict(PINS, replaced_comparison_files={f"Linux-12302019-full-{kept}.json": "0" * 64})
        write(self.root, "scripts/data_pins.json", json.dumps(pins) + "\n")
        code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_REFUSED, out)
        self.assertIn(f"check_ties: the pins file (replaced_comparison_files): Linux-12302019-"
                      f"full-{kept}.json: {kept} names no commit this checkout holds", err)

    def pin_fuzz_file(self, label, commit):
        """results/fuzz-g3-<label>.json, naming `commit`, pinned by its SHA-256 under a stand-in
        key that the fuzz kind declares and PIN_NAMES lets pin that file alone."""
        name = f"fuzz-g3-{label}.json"
        write(self.root, f"results/{name}", json.dumps({"header": {"commit": commit}}) + "\n")
        digest = hashlib.sha256((self.root / "results" / name).read_bytes()).hexdigest()
        kinds = tuple(dataclasses.replace(kind, pin="stand_in_pins") if kind.name == "fuzz"
                      else kind for kind in check_ties.KINDS)
        for patcher in (mock.patch.object(check_ties, "KINDS", kinds),
                        mock.patch.dict(check_ties.PIN_NAMES, {"stand_in_pins": (name,)})):
            patcher.start()
            self.addCleanup(patcher.stop)
        write(self.root, "scripts/data_pins.json",
              json.dumps(dict(PINS, stand_in_pins={name: digest})) + "\n")
        return name

    def test_a_pinned_file_s_commit_must_resolve(self):
        name = self.pin_fuzz_file(self.earlier[:12], self.earlier[:12])
        code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_OK, err)
        self.assertIn(f"{name}: pinned under stand_in_pins", out)
        absent = made_up("a pinned file's commit", 12)
        write(self.root, f"results/{name}", json.dumps({"header": {"commit": absent}}) + "\n")
        digest = hashlib.sha256((self.root / "results" / name).read_bytes()).hexdigest()
        write(self.root, "scripts/data_pins.json",
              json.dumps(dict(PINS, stand_in_pins={name: digest})) + "\n")
        code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_REFUSED, out)
        self.assertIn(f"{name}: {absent} names no commit this checkout holds, and no row", err)
        self.assertNotIn(f"{name}: pinned", out)

    def test_the_id_in_a_pinned_file_s_name_must_resolve(self):
        label = made_up("a pinned file's name", 12)
        name = self.pin_fuzz_file(label, self.earlier[:12])
        code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_REFUSED, out)
        self.assertIn(f"{name}: its name's {label} names no commit this checkout holds, and no "
                      "row", err)
        self.assertNotIn(f"{name}: pinned", out)

    def test_the_id_in_a_bench_or_diag_file_s_name_must_resolve(self):
        for folder in ("bench", "diag"):
            with self.subTest(folder=folder):
                label = made_up(f"a {folder} file's name", 12)
                name = f"{folder}/Linux-x-{label}.json"
                write(self.root, f"results/{name}",
                      json.dumps({"header": {"commit": self.repo.code}}) + "\n")
                try:
                    code, out, err = self.run_check()
                    self.assertEqual(code, check_ties.EXIT_REFUSED, out)
                    self.assertIn(f"{name}: its name's {label} names no commit this checkout "
                                  f"holds, and no row", err)
                finally:
                    (self.root / "results" / name).unlink()

    def test_a_shallow_clone_refuses_a_name_the_resolver_refuses(self):
        # A form of two rows is no want of history: a shallow clone refuses it as a full one does,
        # though it lacks every commit the file and the rows name.
        stem = made_up("a gate's two rows", 12)
        self.rows += [(stem + made_up("one", 28), self.repo.code, self.repo.tree),
                      (stem + made_up("two", 28), self.repo.code, self.repo.tree)]
        write(self.root, f"results/fuzz-gate-{stem}.json",
              json.dumps({"header": {"commit": self.repo.code}}) + "\n")
        code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_REFUSED, out)
        write(self.root, "docs/more.md", "more\n")
        self.repo.commit("one more")
        shallow = self.dir / "shallow"
        subprocess.run(["git", "clone", "-q", "--depth", "1", self.root.as_uri(), str(shallow)],
                       check=True, capture_output=True)
        git(shallow, "config", "gc.auto", "0")
        git(shallow, "config", "maintenance.auto", "false")
        code, out, err = self.run_check(shallow, False)
        self.assertEqual(code, check_ties.EXIT_REFUSED, out + err)
        self.assertIn(f"fuzz-gate-{stem}.json: its name's {stem} is a form of 2 rows of "
                      "scripts/commit_ids.csv", err)

    def test_a_hex_word_in_a_script_must_resolve_or_be_listed(self):
        word = made_up("a word", 12)
        write(self.root, "scripts/tool.py", f"# {word}\n")
        code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_REFUSED, out)
        self.assertIn(f"check_ties: scripts/tool.py:1: {word} names no commit this checkout "
                      "holds, and no row", err)
        with mock.patch.object(check_ties, "NOT_IDS", ((word, "a word for the test"),)):
            code, out, err = self.run_check(commit=False)
        self.assertEqual(code, check_ties.EXIT_OK, err)
        write(self.root, "scripts/tool.py", f"# {self.earlier[:7]} {self.repo.code[:9]}\n")
        code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_OK, err)

    def test_a_listed_word_no_scanned_file_holds_fails(self):
        word = made_up("gone", 12)
        write(self.root, "docs/word.md", f"{word}\n")
        with mock.patch.object(check_ties, "NOT_IDS", ((word, "a word for the test"),)):
            code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_REFUSED, out)
        self.assertIn(f"NOT_IDS lists {word}, a word for the test, and no scanned file but "
                      "scripts/check_ties.py holds it", err)

    def test_what_the_scan_leaves_to_the_rows(self):
        word = made_up("left", 12)
        digits = "".join(str(ord(c) % 10) for c in word)
        # Prose, a patch's index line, a word after 0x, digits alone, letters alone and a hex
        # run longer than an id are no place an id must resolve.
        write(self.root, "docs/prose.md", f"{word}\n")
        write(self.root, "faults/a.patch", f"index {word[:7]}..{word[5:12]} 100644\n")
        write(self.root, "bench/b.cpp", f"auto x = 0x{word}; auto y = {digits}; // abcdefab\n")
        write(self.root, "tests/x.py", f"x = '{word}{word}{word}{word}'\n")
        code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_OK, err)
        write(self.root, "bench/b.cpp", f"auto x = 0x{word}; // {word}\n")
        code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_REFUSED, out)
        self.assertIn(f"check_ties: bench/b.cpp:1: {word} names no commit", err)

    def test_a_shallow_clone_does_not_judge_what_it_lacks(self):
        code, out, err = self.run_check()
        self.assertEqual(code, check_ties.EXIT_OK, err)
        shallow = self.dir / "shallow"
        subprocess.run(["git", "clone", "-q", "--depth", "1", self.root.as_uri(), str(shallow)],
                       check=True, capture_output=True)
        git(shallow, "config", "gc.auto", "0")
        git(shallow, "config", "maintenance.auto", "false")
        code, out, err = self.run_check(shallow, False)
        self.assertEqual(code, check_ties.EXIT_UNJUDGED, out + err)
        self.assertIn("check_ties: not judged: 1 ids the map, a pin or a scanned file holds",
                      err)
        self.assertIn(f"not judged: {self.earlier[:12]} is not in this checkout's history, as in "
                      "a shallow clone", err)

    def test_an_exported_tree_holds_the_map_s_form_alone(self):
        self.run_check()
        exported = self.dir / "exported"
        shutil.copytree(self.root, exported, ignore=shutil.ignore_patterns(".git"))
        (exported / "COMMIT").write_text(self.repo.head + "\n", encoding="utf-8")
        code, out, err = self.run_check(exported, False)
        self.assertEqual(code, check_ties.EXIT_UNJUDGED, out + err)
        self.assertIn("not judged: no history here", err)
        write(exported, commit_ids.MAP, "no map\n")
        code, out, err = self.run_check(exported, False)
        self.assertEqual(code, check_ties.EXIT_REFUSED, out + err)
        self.assertIn("check_ties: scripts/commit_ids.csv:1: the header is not", err)


@unittest.skipIf(EXPORTED, NO_HISTORY)
class RealTree(unittest.TestCase):
    """The committed map and the ids this tree stores, read from the tree itself."""

    def setUp(self):
        for cached in (check_ties.resolver_of, check_ties.resolve, check_ties.shallow_cuts):
            cached.cache_clear()

    def test_the_committed_map_and_every_cited_id_hold(self):
        pins = json.loads((REPO_ROOT / check_ties.PINS_FILE).read_text(encoding="utf-8"))
        problems, waiting = check_ties.commit_id_problems(REPO_ROOT, True, pins)
        self.assertEqual(problems, [], "\n".join(problems))
        self.assertEqual(waiting, [])
        self.assertGreater(len(check_ties.resolver_of(REPO_ROOT).rows), 0)

    def test_every_commit_the_results_files_store_resolves(self):
        resolver = commit_ids.Resolver(REPO_ROOT)
        stored = set()
        for path in sorted((REPO_ROOT / "results").rglob("*.json")):
            document = json.loads(path.read_text(encoding="utf-8"))
            stored |= {value for _, value in check_ties.commits_named(document)}
        refused = {form: resolver.resolve(form).reason for form in sorted(stored)
                   if resolver.resolve(form).state != commit_ids.RESOLVED}
        self.assertEqual(refused, {})
        # The four the results files named at the rewrite: the measured commit, G-3's, the
        # proofs' and the replaced comparison run's.
        for form in ("ede0176b10bb", "8616263b7561", "5a810a275d1a", "67ae574f5666"):
            with self.subTest(form=form):
                answer = resolver.resolve(form)
                self.assertEqual(answer.state, commit_ids.RESOLVED, answer.reason)
                self.assertEqual(answer.row.cited_id[:12], form)

    def test_the_step_refuses_no_results_file_and_no_id_here(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            check_ties.main(["--repo", str(REPO_ROOT)])
        self.assertIn(" 0 refused,", out.getvalue(), err.getvalue())
        self.assertEqual([line for line in err.getvalue().splitlines()
                          if line.startswith("check_ties: ")], [], err.getvalue())


if __name__ == "__main__":
    unittest.main()
