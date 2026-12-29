#!/usr/bin/env python3
"""Tests for scripts/prove_checks.py. Run with:

    python3 -I tests/scripts/test_prove_checks.py

The verdict is what stands between a fault proof and a false claim, so these give it each way
a detection can be wrong, a build error above all. The rest ties the fault list to the checks:
every check has a fault, and every patch in faults/ is used.
"""

import contextlib
import dataclasses
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

# Git exports GIT_DIR and its kin to hooks and to `git rebase --exec`. Inherited, they would
# turn this file's git calls on the caller's repository instead of its own scratch ones: git's
# own list of a repository's variables goes, and GIT_NAMESPACE, before anything here runs git.
for git_variable in (*subprocess.run(["git", "rev-parse", "--local-env-vars"], check=True,
                                     capture_output=True, text=True).stdout.split(),
                     "GIT_NAMESPACE"):
    os.environ.pop(git_variable, None)

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRATCH_ROOT = REPO_ROOT / "build" / "test_prove_checks"
SPEC = importlib.util.spec_from_file_location("prove_checks",
                                              REPO_ROOT / "scripts" / "prove_checks.py")
prove = importlib.util.module_from_spec(SPEC)
sys.modules["prove_checks"] = prove
SPEC.loader.exec_module(prove)

FAULT = prove.Fault("example", "dev-test", "an example", 8, "the expected string")

# This tree as a sync to the Linux host exports it, by the scripts' own rule (review R7-5).
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import check_hygiene  # noqa: E402

EXPORTED = check_hygiene.exported_tree(REPO_ROOT)


def fingerprint(fault):
    """prove.fingerprint with HEAD's blob ids in a checkout, as the prover takes them. An
    exported tree has no HEAD, so there the tests of what else a fingerprint holds take no blob
    ids; the tests of the blobs themselves give theirs."""
    return prove.fingerprint(fault, blob_of={}.get if EXPORTED else None)


def run_of(script_exit=1, status="FAIL", step_exit=8, log="... the expected string ...",
           later_status=""):
    return prove.StepRun(script_exit, status, step_exit, log, later_status)


class Verdict(unittest.TestCase):
    def test_the_expected_failure_is_proven(self):
        self.assertEqual(prove.judge(FAULT, run_of()), "PROVEN")

    def test_a_check_that_still_passes_is_undetected(self):
        self.assertEqual(prove.judge(FAULT, run_of(0, "PASS", 0, "")), "UNDETECTED")

    def test_a_build_error_is_not_a_detection(self):
        verdict = prove.judge(FAULT, run_of(status="BLOCKED", step_exit=-1, log=""))
        self.assertIn("WRONG REASON", verdict)

    def test_the_wrong_exit_code_is_not_a_detection(self):
        self.assertIn("WRONG REASON", prove.judge(FAULT, run_of(step_exit=1)))

    def test_the_wrong_output_is_not_a_detection(self):
        self.assertIn("WRONG REASON", prove.judge(FAULT, run_of(log="something else")))

    def test_a_usage_error_from_the_script_is_not_a_detection(self):
        self.assertIn("WRONG REASON", prove.judge(FAULT, run_of(script_exit=2)))

    def test_a_later_step_that_did_not_run_is_not_proven(self):
        fault = prove.Fault("example", "hygiene", "an example", 8, "the expected string",
                            later_step="render-check")
        self.assertIn("WRONG REASON", prove.judge(fault, run_of(later_status="")))
        self.assertEqual(prove.judge(fault, run_of(later_status="PASS")), "PROVEN")

    def test_a_tolerated_fault_must_pass_and_show_the_warning(self):
        fault = prove.Fault("example", "dev-build", "an example", 0, "warning", tolerated=True)
        self.assertEqual(prove.judge(fault, run_of(0, "PASS", 0, "warning")), "PROVEN")
        self.assertEqual(prove.judge(fault, run_of(0, "PASS", 0, "")), "NOT TOLERATED")
        self.assertEqual(prove.judge(fault, run_of(1, "FAIL", 1, "warning")), "NOT TOLERATED")

    def test_the_control_must_go_unnoticed(self):
        fault = prove.Fault("example", "render-check", "an example", 0, "", control=True)
        self.assertEqual(prove.judge(fault, run_of(0, "PASS", 0, "")), "UNDETECTED")
        self.assertEqual(prove.judge(fault, run_of()), "CONTROL FAILED")


class FaultList(unittest.TestCase):
    def test_every_check_has_a_fault(self):
        steps = subprocess.run([str(REPO_ROOT / "scripts" / "check.sh"), "--list"],
                               capture_output=True, text=True, check=True).stdout.split()
        # A build's failure is the step that needs it, and the -Werror faults cover dev-build.
        checks = {step for step in steps if not step.endswith("-build")}
        proven = {fault.check for fault in prove.FAULTS if not fault.control}
        self.assertEqual(sorted(checks - proven), [])

    def test_every_fault_names_a_real_step(self):
        steps = subprocess.run([str(REPO_ROOT / "scripts" / "check.sh"), "--list"],
                               capture_output=True, text=True, check=True).stdout.split()
        for fault in prove.FAULTS:
            self.assertIn(fault.check, steps, fault.id)

    def test_every_patch_is_used(self):
        ids = {fault.id for fault in prove.FAULTS}
        for patch in prove.FAULTS_DIR.glob("*.patch"):
            self.assertIn(patch.stem, ids)

    def test_fault_ids_are_unique(self):
        ids = [fault.id for fault in prove.FAULTS]
        self.assertEqual(len(ids), len(set(ids)))

    def test_a_changed_fault_has_a_changed_fingerprint(self):
        other = prove.Fault("example", "dev-test", "an example", 8, "another string")
        self.assertNotEqual(fingerprint(FAULT), fingerprint(other))

    def test_a_fault_judged_otherwise_has_a_changed_fingerprint(self):
        # Review RP-11: a tolerated fault must pass, a control go undetected.
        for field in ("tolerated", "control"):
            with self.subTest(field=field):
                other = dataclasses.replace(FAULT, **{field: not getattr(FAULT, field)})
                self.assertNotEqual(fingerprint(FAULT), fingerprint(other))


def mutation_named_alike(argument, helper_value="one"):
    """A mutation called `mutate` that calls a helper with `argument`, as the prover's own
    mutations call edit_json and edit_text; the helper returns `helper_value`."""
    namespace = {}
    exec(compile(f"def helper(argument):\n    return {helper_value!r}\n\n"
                 f"def mutate():\n    return helper({argument!r})\n", "<test mutation>",
                 "exec"), namespace)
    return namespace["mutate"]


class Fingerprint(unittest.TestCase):
    """Review E-5: the key that keeps a proof must change when anything that made the verdict
    changes, the mutation's code, the prover's verdict path, and the prose a fault edits,
    which is outside the code commit the key also holds."""

    def setUp(self):
        SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
        self.root = Path(tempfile.mkdtemp(dir=SCRATCH_ROOT))
        self.addCleanup(shutil.rmtree, self.root)

    def test_a_mutation_with_another_body_has_another_fingerprint(self):
        a = prove.Fault("example", "render-check", "x", 1, "s", mutation_named_alike("a"))
        b = prove.Fault("example", "render-check", "x", 1, "s", mutation_named_alike("b"))
        self.assertEqual(a.mutate.__name__, b.mutate.__name__)
        self.assertNotEqual(fingerprint(a), fingerprint(b))

    def test_a_mutation_whose_helper_changed_has_another_fingerprint(self):
        a = prove.Fault("example", "render-check", "x", 1, "s", mutation_named_alike("a", "one"))
        b = prove.Fault("example", "render-check", "x", 1, "s", mutation_named_alike("a", "two"))
        self.assertNotEqual(fingerprint(a), fingerprint(b))

    def test_an_edited_verdict_changes_every_fingerprint(self):
        before = fingerprint(FAULT)
        original = prove.judge
        self.addCleanup(setattr, prove, "judge", original)
        # An edit to judge() in the script itself: a new body in the script's own globals.
        exec("def judge(fault, result):\n    return 'PROVEN'\n", vars(prove))
        self.assertNotEqual(fingerprint(FAULT), before)

    def test_an_edited_gate_on_stored_verdicts_changes_every_fingerprint(self):
        # Review RP-12: main keeps a stored verdict by is_proven, which proving never reaches.
        before = fingerprint(FAULT)
        original = prove.is_proven
        self.addCleanup(setattr, prove, "is_proven", original)
        exec("def is_proven(entry):\n    return entry.get('verdict') != 'UNDETECTED'\n",
             vars(prove))
        self.assertNotEqual(fingerprint(FAULT), before)

    def test_the_prose_a_patch_edits_is_in_its_fingerprint(self):
        patch = self.root / "example.patch"
        patch.write_text("diff --git a/README.md b/README.md\n--- a/README.md\n"
                         "+++ b/README.md\n@@ -1 +1 @@\n-a\n+b\n")
        original = prove.FAULTS_DIR
        self.addCleanup(setattr, prove, "FAULTS_DIR", original)
        prove.FAULTS_DIR = self.root
        fault = prove.Fault("example", "render-check", "x", 1, "s")
        one = prove.fingerprint(fault, blob_of={"README.md": "1" * 40}.get)
        two = prove.fingerprint(fault, blob_of={"README.md": "2" * 40}.get)
        self.assertNotEqual(one, two)

    def test_the_prose_a_mutation_edits_is_in_its_fingerprint(self):
        fault = next(fault for fault in prove.FAULTS if fault.id == "readme-pitch-figure-edited")
        one = prove.fingerprint(fault, blob_of={"README.md": "1" * 40}.get)
        two = prove.fingerprint(fault, blob_of={"README.md": "2" * 40}.get)
        self.assertNotEqual(one, two)

    def test_the_key_is_of_the_code_loaded_not_the_file_on_disk(self):
        # A commit to the prover while it ran moved its lines on disk, and the key, read from
        # the file, read the wrong lines and stopped the run.
        copy = self.root / "prove_checks.py"
        copy.write_text((REPO_ROOT / "scripts" / "prove_checks.py").read_text())
        spec = importlib.util.spec_from_file_location("prove_checks_copy", copy)
        loaded = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(loaded)
        fault = next(fault for fault in loaded.FAULTS if fault.mutate is not None)
        before = loaded.fingerprint(fault, blob_of={}.get)
        copy.write_text('"""A docstring moved down."""\n\n\n' + copy.read_text())
        self.assertEqual(loaded.fingerprint(fault, blob_of={}.get), before)

    def test_prose_a_fault_does_not_touch_leaves_it_alone(self):
        one = prove.fingerprint(FAULT, blob_of={"README.md": "1" * 40}.get)
        two = prove.fingerprint(FAULT, blob_of={"README.md": "2" * 40}.get)
        self.assertEqual(one, two)


@unittest.skipIf(EXPORTED, "an exported tree has no commit to clone; the prover, which "
                 "applies each fault to a clone of HEAD, needs a checkout too (review R7-5)")
class EveryFaultApplies(unittest.TestCase):
    """Each listed fault breaks what it says on the committed tree: its patch applies, its
    mutation changes a file. Three patches once stopped applying, and nothing saw it until a
    full re-proof reported them."""

    @classmethod
    def setUpClass(cls):
        SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
        cls.root = Path(tempfile.mkdtemp(dir=SCRATCH_ROOT))
        cls.tree = cls.root / "tree"
        subprocess.run(["git", "clone", "--quiet", "--shared", str(REPO_ROOT), str(cls.tree)],
                       check=True)
        scratch_git(cls.tree, "config", "gc.auto", "0")
        scratch_git(cls.tree, "config", "maintenance.auto", "false")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root)

    def git(self, *arguments, root=None):
        return subprocess.run(["git", "-C", str(root or self.tree), *arguments],
                              capture_output=True, text=True, check=False)

    def test_every_listed_patch_applies_to_the_committed_tree(self):
        # A fetched source is outside git; the prover copies it into its clone, so it is
        # checked where it was fetched, when it was.
        fetched = (REPO_ROOT / "build" / "_deps").is_dir()
        for fault in prove.FAULTS:
            patch = prove.patch_of(fault)
            if patch is None:
                continue
            with self.subTest(fault=fault.id):
                done = self.git("apply", "--check", "--whitespace=nowarn",
                                "--exclude=build/_deps/*", str(patch))
                self.assertEqual(done.returncode, 0, done.stderr)
                if "build/_deps/" in patch.read_text():
                    if not fetched:
                        # Review RP-14: said, not passed, when nothing of it was checked.
                        self.skipTest(f"{fault.id}: no build/_deps here, so its fetched "
                                      "source's part of the patch is not checked")
                    done = self.git("apply", "--check", "--whitespace=nowarn",
                                    "--include=build/_deps/*", str(patch), root=REPO_ROOT)
                    self.assertEqual(done.returncode, 0, done.stderr)

    def test_every_listed_mutation_changes_the_committed_tree(self):
        original = prove.TREE
        self.addCleanup(setattr, prove, "TREE", original)
        prove.TREE = self.tree
        for fault in prove.FAULTS:
            if fault.mutate is None or prove.patch_of(fault) is not None:
                continue
            with self.subTest(fault=fault.id):
                try:
                    fault.mutate()
                    changed = self.git("status", "--porcelain").stdout
                finally:
                    self.git("reset", "--quiet", "--hard")
                    self.git("clean", "--quiet", "-fd")
                self.assertTrue(changed.strip(), f"{fault.mutate.__name__} changed nothing")

    def test_every_fault_breaks_something(self):
        for fault in prove.FAULTS:
            with self.subTest(fault=fault.id):
                self.assertTrue(prove.patch_of(fault) or fault.mutate or fault.fault_arguments)


def scratch_git(root, *arguments):
    """git in a scratch repository of a test, with a scratch name and no address."""
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=test", "-c", "user.email=",
                           "-c", "commit.gpgsign=false", *arguments],
                          capture_output=True, text=True, check=True).stdout.strip()


def scratch_write(root, name, text):
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text, encoding="utf-8")


# The five classes the content key leaves out, written out here, apart from the script's
# NOT_CODE, so a class dropped from it or a keyed one added to it fails a test.
EXCLUDED = (":(exclude)results/check-proofs.json", ":(exclude)results/coverage.json",
            ":(exclude)*.md", ":(exclude)faults", ":(exclude)scripts/prove_checks.py")
# A file of each excluded class, and of each class of keyed file; and paths that only resemble
# an exclusion, which are keyed.
EXCLUDED_FILES = ("docs/deep/notes.md", "README.md", "faults/a-fault.patch",
                  "scripts/prove_checks.py", "results/check-proofs.json",
                  "results/coverage.json")
KEYED_FILES = ("src/a.cpp", "include/a.hpp", "CMakeLists.txt", "scripts/check_x.py",
               "tests/scripts/test_x.py", "results/bench/x.json", ".github/workflows/ci.yml")
RESEMBLING = ("xfaults/a", "results/coverage.json.bak", "notes.md.txt")


class ContentKey(unittest.TestCase):
    """The record is kept by a key of the checked content, read from HEAD's tree: it moves
    with every keyed file's content, mode and path, and with nothing else, a commit's id above
    all, which a history rewrite changed for every commit while no file changed."""

    def setUp(self):
        SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
        self.root = Path(tempfile.mkdtemp(dir=SCRATCH_ROOT))
        self.addCleanup(shutil.rmtree, self.root)
        scratch_git(self.root, "init", "-q")
        scratch_git(self.root, "config", "gc.auto", "0")
        scratch_git(self.root, "config", "maintenance.auto", "false")
        for name in (*EXCLUDED_FILES, *KEYED_FILES):
            scratch_write(self.root, name, f"{name}\n")
        self.commit("the tree")
        original = prove.OUTPUT
        self.addCleanup(setattr, prove, "OUTPUT", original)
        prove.OUTPUT = self.root / "results" / "check-proofs.json"

    def commit(self, message):
        scratch_git(self.root, "add", "-A")
        scratch_git(self.root, "commit", "-q", "--allow-empty", "-m", message)
        return scratch_git(self.root, "rev-parse", "HEAD")

    def key(self, commit="HEAD"):
        return prove.content_key(self.root, commit)

    def test_the_key_is_sha256_in_hex(self):
        self.assertRegex(self.key(), r"\Asha256:[0-9a-f]{64}\Z")

    def test_a_keyed_files_content_changes_the_key(self):
        for name in KEYED_FILES:
            with self.subTest(name=name):
                before = self.key()
                scratch_write(self.root, name, "changed\n")
                self.commit(f"change {name}")
                self.assertNotEqual(self.key(), before)

    def test_a_keyed_files_mode_changes_the_key(self):
        before = self.key()
        scratch_git(self.root, "update-index", "--chmod=+x", "scripts/check_x.py")
        scratch_git(self.root, "commit", "-q", "-m", "executable")
        self.assertEqual(scratch_git(self.root, "diff", "--stat", "HEAD^", "HEAD",
                                     "--", "scripts/check_x.py").count("|"), 1)
        self.assertNotEqual(self.key(), before)

    def test_a_renamed_keyed_file_changes_the_key(self):
        before = self.key()
        scratch_git(self.root, "mv", "src/a.cpp", "src/b.cpp")
        self.commit("renamed")
        self.assertNotEqual(self.key(), before)

    def test_an_added_or_removed_keyed_file_changes_the_key(self):
        before = self.key()
        scratch_write(self.root, "src/new.cpp", "new\n")
        self.commit("added")
        added = self.key()
        self.assertNotEqual(added, before)
        scratch_git(self.root, "rm", "-q", "src/a.cpp")
        self.commit("removed")
        self.assertNotIn(self.key(), (before, added))

    def test_a_change_in_each_excluded_class_leaves_the_key(self):
        before = self.key()
        for name in EXCLUDED_FILES:
            with self.subTest(name=name):
                scratch_write(self.root, name, "changed\n")
                self.commit(f"change {name}")
                self.assertEqual(self.key(), before)
        scratch_write(self.root, "faults/another.patch", "new\n")
        scratch_write(self.root, "src/deep/more.md", "new\n")
        self.commit("excluded files added")
        self.assertEqual(self.key(), before)

    def test_a_path_that_only_resembles_an_exclusion_is_keyed(self):
        for name in RESEMBLING:
            with self.subTest(name=name):
                before = self.key()
                scratch_write(self.root, name, "new\n")
                self.commit(f"add {name}")
                self.assertNotEqual(self.key(), before)
                paths = [path.decode() for _, _, path in prove.keyed_files(self.root)]
                self.assertIn(name, paths)

    def test_the_key_is_read_from_the_tree_not_the_index_or_the_work_tree(self):
        before = self.key()
        scratch_write(self.root, "src/a.cpp", "staged\n")
        scratch_git(self.root, "add", "src/a.cpp")
        scratch_write(self.root, "include/a.hpp", "not staged\n")
        scratch_write(self.root, "src/untracked.cpp", "new\n")
        self.assertEqual(self.key(), before)

    def test_two_commits_of_one_tree_have_one_key_and_keep_one_record(self):
        first = scratch_git(self.root, "rev-parse", "HEAD")
        other = scratch_git(self.root, "commit-tree", "HEAD^{tree}", "-m",
                            "the same tree under another id")
        self.assertNotEqual(first, other)
        self.assertEqual(self.key(other), self.key(first))
        entry = {"fault_id": FAULT.id, "fingerprint": "f" * 12, "verdict": "PROVEN"}
        with unittest.mock.patch.object(prove, "FAULTS", (FAULT,)):
            prove.write_results(self.key(first), first[:12], {FAULT.id: entry})
        scratch_git(self.root, "checkout", "-q", "--detach", other)
        self.assertEqual(scratch_git(self.root, "rev-parse", "HEAD"), other)
        self.assertEqual(prove.load_results(self.key()), {FAULT.id: entry})

    def test_each_entry_s_end_keeps_two_trees_apart(self):
        # Without the NUL that ends each entry, the files x and y and the one file named
        # "x100644 <y's blob> y", holding x's bytes, run together into the same bytes.
        y_blob = subprocess.run(["git", "hash-object", "--stdin"], input="Y\n", text=True,
                                capture_output=True, check=True).stdout.strip()
        trees = []
        for name, files in (("apart", {"x": "X\n", "y": "Y\n"}),
                            ("together", {f"x100644 {y_blob} y": "X\n"})):
            root = Path(tempfile.mkdtemp(dir=SCRATCH_ROOT))
            self.addCleanup(shutil.rmtree, root)
            scratch_git(root, "init", "-q")
            scratch_git(root, "config", "gc.auto", "0")
            scratch_git(root, "config", "maintenance.auto", "false")
            for path, text in files.items():
                scratch_write(root, path, text)
            scratch_git(root, "add", "-A")
            scratch_git(root, "commit", "-q", "-m", name)
            trees.append(root)
        self.assertEqual([len(prove.keyed_files(root)) for root in trees], [2, 1])
        self.assertNotEqual(prove.content_key(trees[0]), prove.content_key(trees[1]))

    def test_a_git_failure_is_raised_not_keyed_as_nothing(self):
        with self.assertRaisesRegex(RuntimeError, "git diff-tree: "):
            prove.keyed_files(self.root, "no-such-commit")
        with self.assertRaisesRegex(RuntimeError, "git diff-tree: "):
            prove.content_key(self.root, "no-such-commit")

    def record(self, **fields):
        document = {"schema": prove.SCHEMA, "content_key": self.key(),
                    "source_commit": scratch_git(self.root, "rev-parse", "HEAD")[:12],
                    "faults": [{"fault_id": FAULT.id, "verdict": "PROVEN"}]}
        document.update(fields)
        prove.OUTPUT.write_text(json.dumps({key: value for key, value in document.items()
                                            if value is not None}))

    def test_a_record_of_this_key_and_schema_is_kept(self):
        self.record()
        self.assertEqual(list(prove.load_results(self.key())), [FAULT.id])

    def test_a_record_of_another_key_is_dropped(self):
        self.record(content_key="sha256:" + "0" * 64)
        self.assertEqual(prove.load_results(self.key()), {})

    def test_a_record_with_no_key_is_dropped(self):
        self.record(content_key=None)
        self.assertEqual(prove.load_results(self.key()), {})

    def test_a_record_of_the_old_schema_is_dropped(self):
        # The record as the prover wrote it before the key: kept by its source commit.
        self.record(schema="tick-store-check-proofs-1", content_key=None)
        self.assertEqual(prove.load_results(self.key()), {})
        self.record(schema="tick-store-check-proofs-1")
        self.assertEqual(prove.load_results(self.key()), {})


class CleanLog(unittest.TestCase):
    """ctest names the tests that pass as well as those that fail, so a fault that broke another
    test than its own was once PROVEN by its own test's name on a line that said Passed."""

    CLEAN = "1/2 Test #1: Suite.Named ....   Passed\n2/2 Test #2: Suite.Other ....   Passed\n"
    FAULTED = ("1/2 Test #1: Suite.Named ....   Passed\n2/2 Test #2: Suite.Other ....***Failed\n"
               "The following tests FAILED:\n\t  2 - Suite.Other (Failed)\n")

    def prove(self, expected_string, clean, faulted):
        fault = prove.Fault("example", "dev-test", "an example", 8, expected_string)
        runs = [run_of(0, "PASS", 0, clean), run_of(1, "FAIL", 8, faulted)]
        with unittest.mock.patch.multiple(
                prove, run_check=lambda *a: runs.pop(0), clean_tree=lambda: None,
                apply_fault=lambda fault: None, revert_fault=lambda fault: None,
                fingerprint=lambda fault: "f" * 12):
            return prove.prove(fault, Path("raw"))

    def test_an_expected_string_already_in_the_clean_log_proves_nothing(self):
        for expected in ("Suite.Named", "Suite.Other"):
            with self.subTest(expected=expected):
                entry = self.prove(expected, self.CLEAN, self.FAULTED)
                self.assertEqual(entry["verdict"], "WRONG REASON: the expected string is in the "
                                                   "clean run's log")
                self.assertIs(entry["in_clean_log"], True)

    def test_another_tests_failure_is_not_the_named_tests(self):
        entry = self.prove("Suite.Named (Failed)", self.CLEAN, self.FAULTED)
        self.assertIn("WRONG REASON", entry["verdict"])
        entry = self.prove("Suite.Other (Failed)", self.CLEAN, self.FAULTED)
        self.assertEqual((entry["verdict"], entry["in_clean_log"]), ("PROVEN", False))

    def test_a_ctest_fault_that_names_a_test_names_its_failure(self):
        bare = [fault.id for fault in prove.FAULTS if fault.check in prove.CTEST_STEPS
                and re.fullmatch(r"\w+\.\w+(/\w+)?", fault.expected_string)]
        self.assertEqual(bare, [])

    def test_a_fault_of_a_test_that_takes_a_value_fits_what_either_ctest_prints(self):
        # One ctest names it Suite.Test/value, another adds "  # GetParam() = 7". On Linux the
        # first form alone found no test, or not its failure.
        with_value = [fault for fault in prove.FAULTS if fault.check in prove.CTEST_STEPS
                      and re.search(r"\w\.\w+/\w+", fault.expected_string)]
        self.assertEqual(len(with_value), 9)
        for fault in with_value:
            with self.subTest(fault=fault.id):
                named = re.fullmatch(r"\[  FAILED  \] (\w+/\w+\.\w+/\w+), where GetParam\(\) = ",
                                     fault.expected_string)
                self.assertTrue(named, fault.expected_string)
                regex = fault.arguments[fault.arguments.index("--test-regex") + 1]
                for name in (named[1], f"{named[1]}  # GetParam() = 7"):
                    self.assertRegex(name, regex)

    def test_tests_run_at_once_only_where_asked_and_only_in_ctest_steps(self):
        for check, jobs, level in (("dev-test", 4, "4"), ("dev-test", 1, None),
                                   ("py-scripts", 4, None)):
            with self.subTest(check=check, jobs=jobs):
                seen = []

                def run(command, **options):
                    seen.append(options["env"].get("CTEST_PARALLEL_LEVEL"))
                    return subprocess.CompletedProcess(command, 0, "", "")
                raw = SCRATCH_ROOT / "raw"
                with unittest.mock.patch.multiple(prove, run=run, drop_bytecode=lambda: None,
                                                  read_summary=lambda folder: {}), \
                        unittest.mock.patch.dict(os.environ, {"CTEST_PARALLEL_LEVEL": "9"}):
                    prove.run_check(dataclasses.replace(FAULT, check=check), (), "clean", raw, jobs)
                self.assertEqual(seen, [level])


NARROWED = prove.Fault("narrowed", "py-scripts", "an example", 1,
                       "FAIL: test_the_expected_failure_is_proven (__main__.Verd")
THIS_FILE = "tests/scripts/test_prove_checks.py"


class Narrowing(unittest.TestCase):
    """--narrow runs one test file for a fault only where that file's failure is the whole
    step's, and judges it as any other."""

    def run_with(self, fault, *results, **options):
        """prove() on a fault with these runs of its step, and the arguments each was given."""
        given = []

        def run_check(fault, arguments, label, raw_folder, test_jobs=1):
            given.append(arguments)
            return results[len(given) - 1]
        with unittest.mock.patch.multiple(
                prove, run_check=run_check, clean_tree=lambda: None, apply_fault=lambda fault: None,
                revert_fault=lambda fault: None, fingerprint=lambda fault: "f" * 12):
            return prove.prove(fault, Path("raw"), **options), given

    def test_a_fault_that_names_one_test_is_narrowed_to_its_file(self):
        self.assertEqual(prove.narrowed_file(NARROWED), THIS_FILE)

    def test_any_other_fault_runs_the_whole_step(self):
        for change in ({"check": "py-compare"}, {"expected_string": "no test is named here"},
                       {"expected_string": "FAIL: test_no_such_test (__main__.Verdict"},
                       {"expected_string": "FAIL: test_the_expected_failure_is_proven "
                                           "(__main__.AnotherClass"},
                       {"arguments": ("--quick",)}, {"fault_arguments": ("--quick",)},
                       {"later_step": "hygiene"}, {"tolerated": True}, {"control": True}):
            with self.subTest(change=change):
                self.assertIsNone(prove.narrowed_file(dataclasses.replace(NARROWED, **change)))

    def test_the_files_are_those_the_step_runs(self):
        text = (REPO_ROOT / "scripts" / "check.sh").read_text(encoding="utf-8")
        self.assertIn(f"local all=({' '.join(prove.NARROWED_STEP_FILES)}) ", text)

    def test_both_runs_are_of_the_one_file_and_the_entry_says_so(self):
        failed = run_of(1, "FAIL", 1, NARROWED.expected_string + "ict")
        entry, given = self.run_with(NARROWED, run_of(0, "PASS", 0, ""), failed,
                                     narrowed_to=THIS_FILE, may_narrow=True)
        self.assertEqual(given, [("--py-files", THIS_FILE)] * 2)
        self.assertEqual((entry["verdict"], entry["narrowed_to"]), ("PROVEN", THIS_FILE))
        self.assertEqual((entry["arguments"], entry["whole_step"]),
                         (["--py-files", THIS_FILE], False))
        entry, given = self.run_with(NARROWED, run_of(0, "PASS", 0, ""), failed)
        self.assertEqual((given, entry["narrowed_to"]), ([(), ()], None))

    def test_a_narrowed_fault_needs_the_expected_text_and_a_failure(self):
        for result, verdict in ((run_of(0, "PASS", 0, ""), "UNDETECTED"),
                                (run_of(1, "FAIL", 1, "FAIL: test_another"), "WRONG REASON: the "
                                 "expected string is not in the log")):
            with self.subTest(verdict=verdict):
                entry, _ = self.run_with(NARROWED, run_of(0, "PASS", 0, ""), result,
                                         narrowed_to=THIS_FILE, may_narrow=True)
                self.assertEqual(entry["verdict"], verdict)

    def test_nothing_is_narrowed_before_the_whole_step_passed_clean(self):
        failed = run_of(1, "FAIL", 1, NARROWED.expected_string)
        entry, given = self.run_with(NARROWED, run_of(0, "PASS", 0, ""), failed,
                                     narrowed_to=THIS_FILE)
        self.assertEqual(given, [])
        self.assertFalse(prove.is_proven(entry), entry)

    def run_main(self, record, *arguments, whole_step=True, commit="0123456789ab",
                 actions="true"):
        """main() over FAULTS of one narrowed fault under two ids, with each step's run made up:
        its exit code, the times the whole step ran clean, and the record written."""
        faults = (NARROWED, dataclasses.replace(NARROWED, id="narrowed-too"))
        clean_runs = []

        def whole_step_passes(raw_root):
            clean_runs.append(raw_root)
            return whole_step

        def run_check(fault, arguments, label, raw_folder, test_jobs=1):
            return (run_of(0, "PASS", 0, "") if label == "baseline"
                    else run_of(1, "FAIL", 1, NARROWED.expected_string))
        nothing = dict.fromkeys(("clear_git_variables", "require_clean_tree", "prepare_tree",
                                 "clean_tree"), lambda *a: None)
        with unittest.mock.patch.multiple(
                prove, FAULTS=faults, whole_step_passes=whole_step_passes, run_check=run_check,
                apply_fault=lambda fault: None, revert_fault=lambda fault: None,
                compiler_name=lambda: "a compiler", content_key=lambda: "sha256:" + "a" * 64,
                source_commit=lambda: "0123456789ab", fingerprint=lambda fault: "f" * 12,
                git_in=lambda root, *arguments: commit + "0" * 28, OUTPUT=prove.OUTPUT,
                changed_beside_the_record=lambda at: "" if at == commit else "changed since: x",
                **nothing), \
                unittest.mock.patch.dict(os.environ, {"GITHUB_RUN_ID": "7",
                                                      "GITHUB_ACTIONS": actions}), \
                contextlib.redirect_stdout(io.StringIO()):
            code = prove.main(["--record", str(record), "--raw-logs", str(record.parent),
                               "--shard", "linux-01", *arguments])
        return code, len(clean_runs), json.loads(record.read_text())

    def scratch_record(self):
        SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
        root = Path(tempfile.mkdtemp(dir=SCRATCH_ROOT))
        self.addCleanup(shutil.rmtree, root)
        return root / "record.json"

    def test_the_whole_step_runs_clean_once_and_the_record_says_where(self):
        code, clean_runs, record = self.run_main(self.scratch_record(), "--narrow")
        self.assertEqual((code, clean_runs), (0, 1))
        where = {"commit": "0123456789ab",
                 "platform": f"{prove.platform.system()} {prove.platform.machine()}",
                 "compiler": "a compiler", "ci_run": "7", "shard": "linux-01"}
        self.assertEqual(record["whole_step_clean"],
                         [{"check": "py-scripts", "passed": True, **where}])
        for entry in record["faults"]:
            self.assertEqual({name: entry[name] for name in where}, where)
            self.assertEqual((entry["verdict"], entry["narrowed_to"]), ("PROVEN", THIS_FILE))

    def test_no_narrowed_fault_is_proven_where_the_whole_step_fails_clean(self):
        code, clean_runs, record = self.run_main(self.scratch_record(), "--narrow",
                                                 whole_step=False)
        self.assertEqual((code, clean_runs, record["whole_step_clean"]), (1, 1, []))
        self.assertEqual({entry["verdict"] for entry in record["faults"]},
                         {"WHOLE STEP NOT CLEAN"})

    def test_a_narrowed_proof_is_kept_only_where_a_narrowed_one_is_asked_for(self):
        path = self.scratch_record()
        _, _, first = self.run_main(path, "--narrow")
        code, clean_runs, again = self.run_main(path, "--narrow")
        self.assertEqual((code, clean_runs, again), (0, 0, first))
        code, clean_runs, whole = self.run_main(path)
        self.assertEqual((code, clean_runs), (0, 0))
        self.assertEqual([entry["narrowed_to"] for entry in whole["faults"]], [None, None])

    def test_a_narrowed_proof_of_another_commit_is_made_again_after_the_whole_step(self):
        # The whole step reads the faults and the prover, which the content key leaves out.
        path = self.scratch_record()
        self.run_main(path, "--narrow")
        code, clean_runs, record = self.run_main(path, "--narrow", commit="ba9876543210")
        self.assertEqual((code, clean_runs), (0, 1))
        self.assertEqual({entry["commit"] for entry in record["faults"]}, {"ba9876543210"})

    def test_a_run_of_some_faults_leaves_no_entry_that_does_not_stand(self):
        path = self.scratch_record()
        self.run_main(path, "--narrow")
        before = path.read_bytes()
        # At another commit whose tree differs by more than the record, then with a fault changed.
        with self.assertRaisesRegex(SystemExit, "narrowed-too: made at 0123456789ab, changed "):
            self.run_main(path, "--narrow", "--only", "narrowed", commit="ba9876543210")
        document = json.loads(before)
        document["faults"][1]["fingerprint"] = "e" * 12
        path.write_text(json.dumps(document), encoding="utf-8")
        with self.assertRaisesRegex(SystemExit, "narrowed-too: the fault, or what it edits, "):
            self.run_main(path, "--narrow", "--only", "narrowed")
        self.assertEqual(json.loads(path.read_text()), document)
        # The one that changed can be proven alone, for the other stands.
        self.assertEqual(self.run_main(path, "--narrow", "--only", "narrowed-too")[0], 0)

    def test_the_last_fault_is_not_added_to_a_record_here(self):
        path = self.scratch_record()
        self.run_main(path, "--narrow", "--only", "narrowed")
        with unittest.mock.patch.object(prove, "LEFT_FOR_LAST", ("narrowed-too",)), \
                self.assertRaisesRegex(SystemExit, "proof_shards.py last"):
            self.run_main(path, "--narrow", "--only", "narrowed-too")

    def test_a_run_id_outside_github_actions_is_not_recorded_as_ci(self):
        for actions in ("", "false"):
            with self.subTest(actions=actions):
                _, _, record = self.run_main(self.scratch_record(), "--narrow", actions=actions)
                self.assertEqual({entry["ci_run"] for entry in record["faults"]}, {None})

    def test_the_record_says_how_many_did_not_run_the_whole_step(self):
        # Counted from the entries the prover makes, one of each kind.
        filtered = [dataclasses.replace(FAULT, id=f"filtered{option}", arguments=(option, "One"))
                    for option in ("--test-regex", "--tidy-files")]
        filtered[1] = dataclasses.replace(filtered[1], fault_arguments=("--tidy-files", "Two"))
        faults, entries = (FAULT, NARROWED, *filtered), {}
        for fault in faults:
            only = THIS_FILE if fault is NARROWED else None
            entry, given = self.run_with(fault, run_of(0, "PASS", 0, ""), run_of(1, "FAIL", 1, ""),
                                         narrowed_to=only, may_narrow=True)
            self.assertEqual(given, [tuple(entry["arguments"]),
                                     (*entry["arguments"], *entry["fault_arguments"])])
            self.assertIs(entry["whole_step"], fault is FAULT, fault.id)
            entries[fault.id] = entry

        def said():
            return prove.record_of("key", "commit", entries, [])["statement"]
        with unittest.mock.patch.object(prove, "FAULTS", faults):
            self.assertIn("3 of these 4 runs did not run the whole step, clean or faulted", said())
            self.assertIn("In 1 of them both runs were of the one py-scripts test file", said())
            self.assertIn("In 2 of them the clean run was of the tests or source files alone",
                          said())
            self.assertIn("The faulted run was of the same ones, but in 1, where it was of what "
                          "their fault_arguments name.", said())
            del entries[NARROWED.id]
            self.assertIn("2 of these 3 runs did not run the whole step, clean or faulted", said())
            self.assertNotIn("py-scripts", said())
            for fault in filtered:
                del entries[fault.id]
            self.assertNotIn("the whole step", said())

    def test_the_record_says_where_tests_ran_at_once(self):
        entries = {FAULT.id: {"fault_id": FAULT.id, "test_jobs": 4},
                   NARROWED.id: {"fault_id": NARROWED.id, "test_jobs": None}}
        with unittest.mock.patch.object(prove, "FAULTS", (FAULT, NARROWED)):
            said = prove.record_of("key", "commit", entries, [])["statement"]
            self.assertIn("In 1 of these 2 runs ctest ran up to 4 tests at once", said)
            entries[FAULT.id]["test_jobs"] = 1
            said = prove.record_of("key", "commit", entries, [])["statement"]
            self.assertNotIn("at once", said)

    def test_the_record_says_how_many_runs_ci_did_not_make(self):
        entries = {FAULT.id: {"fault_id": FAULT.id, "ci_run": None},
                   NARROWED.id: {"fault_id": NARROWED.id, "ci_run": "7"}}
        with unittest.mock.patch.object(prove, "FAULTS", (FAULT, NARROWED)):
            said = prove.record_of("key", "commit", entries, [])["statement"]
            self.assertIn("1 of these 2 runs were made on a machine outside CI", said)
            entries[FAULT.id]["ci_run"] = "7"
            said = prove.record_of("key", "commit", entries, [])["statement"]
            self.assertNotIn("outside CI", said)

    def test_cached_bytecode_is_dropped_before_each_run(self):
        SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
        root = Path(tempfile.mkdtemp(dir=SCRATCH_ROOT))
        self.addCleanup(shutil.rmtree, root)
        scratch_git(root, "init", "-q")
        scratch_git(root, "config", "gc.auto", "0")
        scratch_git(root, "config", "maintenance.auto", "false")
        for name in (".gitignore", "scripts/a.py", "scripts/__pycache__/a.pyc", "build/kept"):
            scratch_write(root, name, "__pycache__/\nbuild/\n")
        with unittest.mock.patch.multiple(prove, TREE=root, WORK=root / "build" / "work",
                                          run=lambda *a, **k: subprocess.CompletedProcess(a, 0,
                                                                                          "", ""),
                                          git_in=scratch_git):
            prove.run_check(NARROWED, (), "clean", root / "build" / "raw")
        self.assertFalse((root / "scripts" / "__pycache__" / "a.pyc").exists())
        self.assertTrue((root / "build" / "kept").exists())


class BesideTheRecord(unittest.TestCase):
    """What may change between an entry's commit and HEAD: the record, and what the two pages make
    from it. Each page's script here makes it from the record, as the real ones do."""

    RESULTS = """import sys, pathlib
assert sys.argv[1:] == ["--check", "--pages-only"]
record, page = (pathlib.Path(name).read_text() for name in ("results/check-proofs.json", "README.md"))
sys.exit("the README is stale" if f"-->\\nIt holds {record}<!-- proofs:end -->" not in page else 0)
"""
    ESSAY = """import sys, pathlib
assert sys.argv[1:] == ["--check"]
record, page = (pathlib.Path(name).read_text() for name in ("results/check-proofs.json", "WRITEUP.md"))
sys.exit("the essay is stale" if page != f"The essay. {record}" else 0)
"""
    README = ("# A page\n\n<!-- proofs:begin, generated -->\nIt holds {record}<!-- proofs:end -->\n"
              "\nIts prose.\n")

    def setUp(self):
        SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
        self.root = Path(tempfile.mkdtemp(dir=SCRATCH_ROOT)).resolve()
        self.addCleanup(shutil.rmtree, self.root)
        scratch_git(self.root, "init", "-q")
        scratch_git(self.root, "config", "gc.auto", "0")
        scratch_git(self.root, "config", "maintenance.auto", "false")
        at_root = 'import os, pathlib\nos.chdir(pathlib.Path(__file__).parents[1])\n'
        scratch_write(self.root, "scripts/render_results.py", at_root + self.RESULTS)
        scratch_write(self.root, "scripts/render_writeup.py", at_root + self.ESSAY)
        scratch_write(self.root, "faults/one.patch", "a fault\n")
        self.proven_at = self.record("nothing\n")
        patch = unittest.mock.patch.object(prove, "REPO_ROOT", self.root)
        patch.start()
        self.addCleanup(patch.stop)
        prove.head_blobs.cache_clear()
        self.addCleanup(prove.head_blobs.cache_clear)

    def record(self, text):
        """A commit of the record and of both pages as they are made from it."""
        scratch_write(self.root, "results/check-proofs.json", text)
        scratch_write(self.root, "README.md", self.README.format(record=text))
        scratch_write(self.root, "WRITEUP.md", f"The essay. {text}")
        return self.commit()

    def commit(self):
        scratch_git(self.root, "add", "-A")
        scratch_git(self.root, "commit", "-q", "-m", "a commit")
        return scratch_git(self.root, "rev-parse", "HEAD")[:12]

    def edit(self, name, old, new):
        path = self.root / name
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new), encoding="utf-8")

    def why(self):
        return prove.changed_beside_the_record(self.proven_at)

    def test_the_record_and_what_the_pages_make_of_it_may_change(self):
        self.assertEqual(self.why(), "")
        self.record("809 runs\n")
        self.assertEqual(self.why(), "")
        self.record("810 runs\n")
        self.assertEqual(self.why(), "")

    def test_a_hand_edit_of_a_page_is_a_change(self):
        for name, old, new, said in (
                ("README.md", "Its prose.", "It is the fastest.",
                 "README.md, outside the paragraph made from the record"),
                ("README.md", "It holds 809", "It holds 900", "makes another page"),
                ("WRITEUP.md", "The essay.", "The essay. It is the fastest.", "makes another page")):
            with self.subTest(name=name, new=new):
                self.record("809 runs\n")
                self.edit(name, old, new)
                self.commit()
                self.assertIn(said, self.why())

    def test_any_other_file_is_a_change(self):
        for name in ("faults/one.patch", "scripts/prove_checks.py", "docs/checks.md"):
            with self.subTest(name=name):
                self.proven_at = self.record(f"before {name}\n")
                scratch_write(self.root, name, "another\n")
                self.record("809 runs\n")
                self.assertEqual(self.why(), f"changed since: {name}")

    def test_what_cannot_be_compared_is_no_stand(self):
        self.record("809 runs\n")
        for commit in (None, "", "HEAD", "--help", "0" * 12):
            with self.subTest(commit=commit):
                self.assertTrue(prove.changed_beside_the_record(commit))
        self.edit("README.md", "Its prose.", "Not committed.")
        self.assertIn("the work tree is not HEAD's", self.why())

    def test_committing_the_record_leaves_a_page_faults_fingerprint(self):
        def digest():
            prove.head_blobs.cache_clear()
            return prove.head_blobs()["README.md"]
        before = digest()
        self.record("809 runs\n")
        self.assertEqual(digest(), before)
        self.edit("README.md", "Its prose.", "Other prose.")
        self.commit()
        self.assertNotEqual(digest(), before)


@unittest.skipIf(EXPORTED, "an exported tree has no HEAD to read the key's paths from")
class ContentKeyOfTheRealTree(unittest.TestCase):
    def test_the_keyed_paths_are_those_git_lists_outside_the_five_classes(self):
        SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
        root = Path(tempfile.mkdtemp(dir=SCRATCH_ROOT))
        self.addCleanup(shutil.rmtree, root)
        tree = root / "tree"
        subprocess.run(["git", "clone", "--quiet", "--shared", str(REPO_ROOT), str(tree)],
                       check=True)
        scratch_git(tree, "config", "gc.auto", "0")
        scratch_git(tree, "config", "maintenance.auto", "false")
        listed = subprocess.run(["git", "-C", str(tree), "ls-files", "-z", "--", ".",
                                 *EXCLUDED], capture_output=True, check=True).stdout
        paths = [path for _, _, path in prove.keyed_files(tree)]
        self.assertEqual(paths, [path for path in listed.split(b"\0") if path])
        self.assertEqual(prove.content_key(tree), prove.content_key(REPO_ROOT))


@unittest.skipIf(EXPORTED, "an exported tree has no HEAD to key")
class ReadOnlyOptions(unittest.TestCase):
    """--key and --fingerprints give what the prover, run as a program, keeps a record by: a
    record written from their output is kept by its own run, which proves nothing again."""

    def setUp(self):
        SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
        self.root = Path(tempfile.mkdtemp(dir=SCRATCH_ROOT))
        self.addCleanup(shutil.rmtree, self.root)
        scratch_git(self.root, "init", "-q")
        scratch_git(self.root, "config", "gc.auto", "0")
        scratch_git(self.root, "config", "maintenance.auto", "false")
        self.script = self.root / "scripts" / "prove_checks.py"
        scratch_write(self.root, "scripts/prove_checks.py",
                      (REPO_ROOT / "scripts" / "prove_checks.py").read_text(encoding="utf-8"))
        scratch_write(self.root, ".gitignore", "build/\n")
        scratch_write(self.root, "src/a.cpp", "a\n")
        scratch_write(self.root, "results/check-proofs.json", "{}\n")
        scratch_git(self.root, "add", "-A")
        scratch_git(self.root, "commit", "-q", "-m", "the tree")
        # What prepare_tree copies into its clone: here empty stand-ins, as no check runs.
        for name in ("googletest", "hdrhistogram", "benchmark", "zstd"):
            (self.root / "build" / "_deps" / f"{name}-src").mkdir(parents=True)

    def run_prover(self, *arguments):
        return subprocess.run([sys.executable, "-I", str(self.script), *arguments],
                              capture_output=True, text=True, check=False,
                              env=dict(os.environ, CXX=sys.executable))

    def test_a_record_written_from_their_output_is_kept_by_the_prover(self):
        done = self.run_prover("--key")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertRegex(done.stdout, r"\Asha256:[0-9a-f]{64} [0-9a-f]{12}\n\Z")
        key, commit = done.stdout.split()
        self.assertEqual(key, prove.content_key(self.root))
        self.assertEqual(commit, scratch_git(self.root, "rev-parse", "HEAD")[:12])
        done = self.run_prover("--fingerprints")
        self.assertEqual(done.returncode, 0, done.stderr)
        fingerprints = json.loads(done.stdout)
        self.assertEqual(list(fingerprints), [fault.id for fault in prove.FAULTS])
        kept = ("prover-key-names-only", "control-comment-only")
        entries = [{"fault_id": fault, "fingerprint": fingerprints[fault],
                    "verdict": "UNDETECTED" if fault.startswith("control") else "PROVEN",
                    **({"control": True} if fault.startswith("control") else {})}
                   for fault in kept]
        (self.root / "results" / "check-proofs.json").write_text(json.dumps(
            {"schema": prove.SCHEMA, "content_key": key, "source_commit": commit,
             "faults": entries}))
        done = self.run_prover("--only", ",".join(kept))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(f"prover-key-names-only: already PROVEN at content key {key[7:19]}, "
                      f"source commit {commit}", done.stdout)
        self.assertIn(f"control-comment-only: already UNDETECTED at content key {key[7:19]}, "
                      f"source commit {commit}", done.stdout)
        self.assertIn("2 of 2 faults as expected", done.stdout)
        # Each entry of a record elsewhere, which --record names, is kept alike.
        record = self.root / "build" / "shard.json"
        shutil.copy(self.root / "results" / "check-proofs.json", record)
        scratch_git(self.root, "checkout", "-q", "results/check-proofs.json")
        done = self.run_prover("--only", ",".join(kept), "--record", str(record))
        self.assertIn("2 of 2 faults as expected", done.stdout, done.stderr)

    def test_they_need_no_clean_tree_and_prove_nothing(self):
        scratch_write(self.root, "src/a.cpp", "changed and not committed\n")
        for option in ("--key", "--fingerprints"):
            with self.subTest(option=option):
                done = self.run_prover(option)
                self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse((self.root / "build" / "fault-proofs").exists())


class MacosResults(unittest.TestCase):
    """The faults that edit a macOS results file find it by pattern, since its name carries the
    commit it was measured at and changes on every re-measure."""

    def setUp(self):
        SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
        self.root = Path(tempfile.mkdtemp(dir=SCRATCH_ROOT))
        self.addCleanup(shutil.rmtree, self.root)
        (self.root / "results" / "bench").mkdir(parents=True)

    def add(self, name):
        (self.root / "results" / "bench" / name).write_text("{}")

    def test_the_one_file_is_found_whatever_its_commit(self):
        self.add("macOS-itch_codec-0123456789ab.json")
        self.add("Linux-itch_codec-0123456789ab.json")
        found = prove.macos_results("bench", self.root)
        self.assertEqual(found.name, "macOS-itch_codec-0123456789ab.json")

    def test_no_file_is_a_clear_stop(self):
        self.add("Linux-itch_codec-0123456789ab.json")
        with self.assertRaisesRegex(SystemExit, "exactly one macOS-.*has 0"):
            prove.macos_results("bench", self.root)

    def test_two_files_are_a_clear_stop(self):
        self.add("macOS-itch_codec-0123456789ab.json")
        self.add("macOS-itch_codec-ba9876543210.json")
        with self.assertRaisesRegex(SystemExit, "exactly one macOS-.*has 2"):
            prove.macos_results("bench", self.root)

    def test_other_benchmarks_beside_it_do_not_count(self):
        self.add("macOS-itch_codec-0123456789ab.json")
        self.add("macOS-simd_kernel-0123456789ab.json")
        self.add("macOS-column_decode-0123456789ab.json")
        found = prove.macos_results("bench", self.root, benchmark="itch_codec")
        self.assertEqual(found.name, "macOS-itch_codec-0123456789ab.json")
        with self.assertRaisesRegex(SystemExit, "exactly one macOS-\\*.json.*has 3"):
            prove.macos_results("bench", self.root)

    def test_the_committed_tree_has_one_of_each(self):
        bench = prove.BENCH_FAULT_BENCHMARK
        self.assertTrue(prove.macos_results("bench", REPO_ROOT, bench).is_file())
        self.assertTrue(prove.linux_results("bench", REPO_ROOT, bench).is_file())
        self.assertTrue(prove.macos_results("compare", REPO_ROOT,
                                            prove.COMPARE_FAULT_SLICE).is_file())


if __name__ == "__main__":
    unittest.main()
