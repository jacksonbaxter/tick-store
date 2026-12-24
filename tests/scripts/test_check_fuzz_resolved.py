#!/usr/bin/env python3
"""Tests for scripts/check_fuzz_resolved.py, the entry render_results.py runs check_fuzz.py
through. Run with:

    python3 -I tests/scripts/test_check_fuzz_resolved.py

Each test makes a repository of its own under the repo's gitignored build/ folder, holding the
files G-3's tie names, as tests/scripts/test_check_fuzz.py's does, and a valid G-3 file naming a
commit of the earlier history: an id no object here has, which resolves only through its row of
scripts/commit_ids.csv, as the real file's does in a clone of this history. A commit that is
merely an object in the store, made with git commit-tree and reached by no ref, is refused
through the entry, where check_fuzz.py alone, which never asks whether a commit is in HEAD's
history, passes it.
"""

import contextlib
import copy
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

# Git exports GIT_DIR and its kin to hooks and to `git rebase --exec`. Inherited, they would
# turn this file's git calls on the caller's repository instead of its own scratch ones: git's
# own list of a repository's variables goes, and GIT_NAMESPACE, before anything here runs git.
for git_variable in (*subprocess.run(["git", "rev-parse", "--local-env-vars"], check=True,
                                     capture_output=True, text=True).stdout.split(),
                     "GIT_NAMESPACE"):
    os.environ.pop(git_variable, None)

REPO_ROOT = Path(__file__).resolve().parents[2]
ENTRY = REPO_ROOT / "scripts" / "check_fuzz_resolved.py"
CHECK_FUZZ = REPO_ROOT / "scripts" / "check_fuzz.py"
SCRATCH_ROOT = REPO_ROOT / "build" / "test_check_fuzz_resolved"

sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "tests" / "scripts"))
import check_fuzz  # noqa: E402
import check_fuzz_resolved  # noqa: E402
import commit_ids  # noqa: E402
import render_results  # noqa: E402
import test_check_fuzz as fuzz_fixture  # noqa: E402
from test_git_env import git  # noqa: E402

# An id of the earlier history: it names no object here.
EARLIER = hashlib.sha256(b"the commit G-3 judged, before the rewrite").hexdigest()[:40]


def document_at(commit):
    """test_check_fuzz.py's valid G-3 file, naming `commit` in its header and every run."""
    document = copy.deepcopy(fuzz_fixture.valid_document())
    document["header"]["commit"] = commit
    for run in document["runs"]:
        run["commit"] = commit
    return document


class EntryTest(unittest.TestCase):
    def setUp(self):
        SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
        self.dir = Path(tempfile.mkdtemp(dir=SCRATCH_ROOT))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.repo = self.dir / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        git(self.repo, "config", "gc.auto", "0")
        git(self.repo, "config", "maintenance.auto", "false")
        for name, text in fuzz_fixture.CODE.items():
            (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / name).write_text(text, encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "the code G-3 judged")
        self.code = git(self.repo, "rev-parse", "HEAD")
        self.tree = git(self.repo, "rev-parse", "HEAD^{tree}")
        self.stray = git(self.repo, "commit-tree", self.tree, "-m", "reached by no ref")
        self.write_map(EARLIER)
        self.cmake = self.dir / "CMakeLists.txt"
        self.cmake.write_text(fuzz_fixture.CMAKE, encoding="utf-8")

    def write_map(self, *cited):
        (self.repo / "scripts").mkdir(exist_ok=True)
        (self.repo / commit_ids.MAP).write_text(
            commit_ids.HEADER + "\n" + "".join(f"{form},{self.code},{self.tree}\n"
                                               for form in sorted(cited)), encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "the map")

    def run_with(self, script, commit, repo=None):
        path = self.dir / f"fuzz-g3-{commit[:12]}.json"
        path.write_text(json.dumps(document_at(commit), indent=1), encoding="utf-8")
        return subprocess.run([sys.executable, "-I", str(script), "--cmake", str(self.cmake),
                               "--repo", str(repo or self.repo), str(path)],
                              capture_output=True, text=True, check=False)

    def test_an_earlier_id_is_tied_through_its_row_and_named_as_carried(self):
        done = self.run_with(ENTRY, EARLIER)
        self.assertEqual(done.returncode, check_fuzz.EXIT_OK, done.stderr)
        self.assertIn(f"ok, tied: nothing fuzzed changed since {EARLIER[:12]}", done.stdout)
        # check_fuzz.py alone hands git the id as it stands, which names nothing here.
        alone = self.run_with(CHECK_FUZZ, EARLIER)
        self.assertEqual(alone.returncode, check_fuzz.EXIT_INVALID, alone.stdout)

    def test_the_row_s_commit_is_what_the_code_is_compared_with(self):
        with (self.repo / "src/codec/pfor.cpp").open("a", encoding="utf-8") as file:
            file.write("// changed\n")
        git(self.repo, "commit", "-q", "-am", "the fuzzed code changed")
        done = self.run_with(ENTRY, EARLIER)
        self.assertEqual(done.returncode, check_fuzz.EXIT_INVALID, done.stdout)
        self.assertIn(f"the fuzzed code changed after {EARLIER[:12]}, the file's commit: "
                      "src/codec/pfor.cpp", done.stderr)

    def test_a_commit_merely_in_the_store_is_refused_through_the_entry(self):
        alone = self.run_with(CHECK_FUZZ, self.stray)
        self.assertEqual(alone.returncode, check_fuzz.EXIT_OK, alone.stderr)
        done = self.run_with(ENTRY, self.stray)
        self.assertEqual(done.returncode, check_fuzz.EXIT_INVALID, done.stdout)
        self.assertIn(f"{self.stray[:12]} is in no commit of this checkout's full history",
                      done.stderr)
        self.assertIn(f"check_fuzz_resolved: {self.stray[:12]} names {self.stray[:12]}, a commit "
                      "this checkout holds that is not in HEAD's history", done.stderr)

    def test_an_earlier_id_with_no_row_is_refused(self):
        other = hashlib.sha256(b"another earlier commit").hexdigest()[:40]
        done = self.run_with(ENTRY, other)
        self.assertEqual(done.returncode, check_fuzz.EXIT_INVALID, done.stdout)
        self.assertIn(f"{other[:12]} is in no commit of this checkout's full history",
                      done.stderr)

    def test_a_row_with_a_false_tree_is_refused(self):
        (self.repo / commit_ids.MAP).write_text(
            f"{commit_ids.HEADER}\n{EARLIER},{self.code},{self.stray}\n", encoding="utf-8")
        done = self.run_with(ENTRY, EARLIER)
        self.assertEqual(done.returncode, check_fuzz.EXIT_INVALID, done.stdout)
        self.assertIn(f"whose tree is {self.tree[:12]}, not the row's {self.stray[:12]}",
                      done.stderr)

    def test_a_shallow_clone_lacking_the_row_s_commit_is_not_judged(self):
        (self.repo / "docs/NOTES.md").write_text("# Notes\nlater\n", encoding="utf-8")
        git(self.repo, "commit", "-q", "-am", "later")
        shallow = self.dir / "shallow"
        subprocess.run(["git", "clone", "-q", "--depth", "1", self.repo.as_uri(), str(shallow)],
                       check=True, capture_output=True)
        git(shallow, "config", "gc.auto", "0")
        git(shallow, "config", "maintenance.auto", "false")
        done = self.run_with(ENTRY, EARLIER, shallow)
        self.assertEqual(done.returncode, check_fuzz.EXIT_UNJUDGED, done.stdout + done.stderr)
        self.assertIn(f"could not judge whether the fuzzed code changed after {EARLIER[:12]}: "
                      f"{EARLIER[:12]} is not in this checkout's history, as in a shallow clone",
                      done.stderr)
        self.assertNotIn("check_fuzz_resolved:", done.stderr)

    def test_an_exported_tree_is_not_judged_as_before(self):
        exported = self.dir / "exported"
        shutil.copytree(self.repo, exported, ignore=shutil.ignore_patterns(".git"))
        (exported / "COMMIT").write_text(self.code + "\n", encoding="utf-8")
        done = self.run_with(ENTRY, EARLIER, exported)
        alone = self.run_with(CHECK_FUZZ, EARLIER, exported)
        self.assertEqual((done.returncode, done.stdout, done.stderr),
                         (alone.returncode, alone.stdout, alone.stderr))
        self.assertEqual(done.returncode, check_fuzz.EXIT_UNJUDGED)

    def test_only_a_commit_id_is_resolved_and_check_fuzz_s_git_is_put_back(self):
        calls = []

        def recording(repo, *arguments):
            calls.append(arguments)
            return subprocess.CompletedProcess(["git"], 0, "", "")
        resolved = check_fuzz_resolved.resolving(recording)
        resolved(self.repo, "cat-file", "-e", f"{EARLIER[:12]}^{{commit}}")
        resolved(self.repo, "diff", "--name-only", EARLIER, "--", "src", "fuzz")
        resolved(self.repo, "rev-parse", "--show-toplevel")
        self.assertEqual(calls, [("cat-file", "-e", f"{self.code}^{{commit}}"),
                                 ("diff", "--name-only", self.code, "--", "src", "fuzz"),
                                 ("rev-parse", "--show-toplevel")])
        self.assertIs(check_fuzz.git, check_fuzz_resolved.GIT)

    def test_content_only_leaves_out_today_s_code_and_nothing_else(self):
        # The code changed and a fuzz target was added since: the file is stale, and still true.
        with (self.repo / "src/codec/pfor.cpp").open("a", encoding="utf-8") as file:
            file.write("// changed\n")
        with self.cmake.open("a", encoding="utf-8") as file:
            file.write("tick_store_add_fuzzer(fuzz_new)\n")
        path = self.dir / f"fuzz-g3-{EARLIER[:12]}.json"
        path.write_text(json.dumps(document_at(EARLIER)), encoding="utf-8")
        arguments = ["--cmake", str(self.cmake), "--repo", str(self.repo), str(path)]

        def verdict(*options):
            return subprocess.run([sys.executable, "-I", str(ENTRY), *options, *arguments],
                                  capture_output=True, text=True, check=False).returncode

        self.assertEqual(verdict(), check_fuzz.EXIT_INVALID)
        self.assertEqual(verdict("--content-only"), check_fuzz.EXIT_OK)
        path.write_text(path.read_text().replace('"targets_clean": ', '"targets_clean": 1'))
        self.assertEqual(verdict("--content-only"), check_fuzz.EXIT_INVALID)

    def test_render_results_runs_g3_s_validator_through_the_entry(self):
        self.assertEqual(render_results.CHECK_FUZZ, ENTRY)

    def test_render_results_ties_g3_s_file_through_the_entry(self):
        # render_results.py's own call of G-3's validator, on this repository's made-up ids, so
        # the verdict does not hang on which earlier commits the checkout's store holds: an
        # earlier id is tied through its row, and a commit merely in the store is refused.
        for commit, expected in ((EARLIER, check_fuzz.EXIT_OK),
                                 (self.stray, check_fuzz.EXIT_INVALID)):
            with self.subTest(commit=commit[:12]):
                path = self.dir / f"fuzz-g3-{commit[:12]}.json"
                path.write_text(json.dumps(document_at(commit), indent=1), encoding="utf-8")
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = render_results.validate(
                        [path], None, render_results.CHECK_FUZZ,
                        ("--cmake", str(self.cmake), "--repo", str(self.repo)), echo=True)
                self.assertEqual(code, expected, out.getvalue() + err.getvalue())

    def test_a_shallow_clone_names_the_reason_of_a_refusal(self):
        # A row with a false tree is no want of history: in a shallow clone, too, the resolver's
        # reason is printed beside check_fuzz.py's own words, whose exit stands.
        (self.repo / "docs/NOTES.md").write_text("# Notes\nlater\n", encoding="utf-8")
        git(self.repo, "commit", "-q", "-am", "later")
        shallow = self.dir / "shallow"
        subprocess.run(["git", "clone", "-q", "--depth", "1", self.repo.as_uri(), str(shallow)],
                       check=True, capture_output=True)
        git(shallow, "config", "gc.auto", "0")
        git(shallow, "config", "maintenance.auto", "false")
        head = git(shallow, "rev-parse", "HEAD")
        (shallow / commit_ids.MAP).write_text(
            f"{commit_ids.HEADER}\n{EARLIER},{head},{self.tree}\n", encoding="utf-8")
        done = self.run_with(ENTRY, EARLIER, shallow)
        alone = self.run_with(CHECK_FUZZ, EARLIER, shallow)
        self.assertEqual(done.returncode, alone.returncode, done.stderr)
        self.assertEqual(done.returncode, check_fuzz.EXIT_UNJUDGED, done.stdout + done.stderr)
        self.assertIn(f"check_fuzz_resolved: {EARLIER[:12]} its row, scripts/commit_ids.csv:2, "
                      f"names {head[:12]}, whose tree is ", done.stderr)
        self.assertIn(f"not the row's {self.tree[:12]}", done.stderr)


if __name__ == "__main__":
    unittest.main()
