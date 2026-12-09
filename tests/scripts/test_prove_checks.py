#!/usr/bin/env python3
"""Tests for scripts/prove_checks.py. Run with:

    python3 -I tests/scripts/test_prove_checks.py

The verdict is what stands between a fault proof and a false claim, so these give it each way
a detection can be wrong, a build error above all. The rest ties the fault list to the checks:
every check has a fault, and every patch in faults/ is used.
"""

import dataclasses
import importlib.util
import json
import os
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
            prove.write_results(self.key(first), first[:12], "a compiler", {FAULT.id: entry})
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
