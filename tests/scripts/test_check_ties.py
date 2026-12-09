#!/usr/bin/env python3
"""Tests for scripts/check_ties.py. Run with:

    python3 -I tests/scripts/test_check_ties.py

Each test runs the check on a small git repository of its own, under the repo's gitignored
build/ folder: one file in every place a kind of results file measures, and one results file
of each kind naming the commit it was measured at. The paths each kind must measure are written
out here, apart from the script's table, so a kind or a path dropped from the table fails a
test: a change in each measured path fails the files of every kind that measures it and names
it, a change elsewhere passes, a pinned file is reported and not judged, and a file that names
no commit, a commit the clone lacks and a tree with no history each get their own verdict. A
refusal's exit code is shown on a tree whose proofs are brought up to date, so that it is the
refusal's own and not the proofs file's, which any uncommitted results file unties.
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
SCRIPT = REPO_ROOT / "scripts" / "check_ties.py"
SCRATCH_ROOT = REPO_ROOT / "build" / "test_check_ties"

sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "tests" / "scripts"))
import check_ties  # noqa: E402
import prove_checks  # noqa: E402
import render_results  # noqa: E402
import store_estimate  # noqa: E402
import test_store_results as store_fixture  # noqa: E402

# One file for each path a kind measures or is assembled by, and some no kind does.
FILE_OF = {
    "src": "src/codec/pfor.cpp", "include": "include/tick_store/pfor.hpp",
    "cmake": "cmake/Warnings.cmake", "CMakeLists.txt": "CMakeLists.txt",
    "CMakePresets.json": "CMakePresets.json", "tools": "tools/tick_roundtrip.cpp",
    "bench": "bench/itch_codec_bench.cpp", "compare": "compare/run.py",
    "tests/unit": "tests/unit/pfor_test.cpp", "fuzz": "fuzz/fuzz_pfor.cpp",
    "scripts/run_bench.py": "scripts/run_bench.py",
    "scripts/store_results.py": "scripts/store_results.py",
    "scripts/build_preset.py": "scripts/build_preset.py",
    "scripts/coverage.sh": "scripts/coverage.sh",
    "scripts/coverage_report.py": "scripts/coverage_report.py",
    "scripts/fuzz_g3.py": "scripts/fuzz_g3.py",
    "scripts/codec_eval_results.py": "scripts/codec_eval_results.py",
    "scripts/store_estimate.py": "scripts/store_estimate.py",
    "scripts/diag_summary.py": "scripts/diag_summary.py",
    "scripts/fuzz_results.py": "scripts/fuzz_results.py",
    "scripts/fuzz_host.py": "scripts/fuzz_host.py",
    "scripts/check_fuzz.py": "scripts/check_fuzz.py",
    "scripts/gate_results.py": "scripts/gate_results.py",
}
# Files no kind measures: prose, faults, the prover, and what prove_checks.py leaves out of its
# key; then scripts and tests that are code to the prover alone.
PROSE = ("docs/NOTES.md", "compare/README.md", "fuzz/README.md", "tools/README.md",
         "faults/a-fault.patch", "scripts/prove_checks.py")
PROVER_ONLY = ("scripts/g2_plan.py", "scripts/check_results.py", "scripts/check_ties.py",
               "scripts/fetch_data.py", "scripts/render_results.py", "tests/scripts/test_x.py",
               "tests/cmake/flags_test.cmake", ".github/workflows/ci.yml")
PINS = "scripts/data_pins.json"
WORDS = "tests/scripts/fixture_words.txt"
INPUT_PINS = {"days": {"12302019": {"message_count": 268744780}},
              "slices": {"12302019-open": {"sha256": "6ef6"}}}

BUILT = {"src", "include", "cmake", "CMakeLists.txt", "CMakePresets.json"}
# What each kind measures, from what its producing scripts build, run and read; and "pins" for
# the input pins of the pins file. Written out here, not read from the script.
MEASURED = {
    "bench": BUILT | {"bench", "scripts/run_bench.py", "pins"},
    "compare": BUILT | {"tools", "compare", "scripts/run_bench.py", "scripts/store_results.py",
                        "scripts/build_preset.py", "pins"},
    "capacity": BUILT | {"tools", "compare", "pins"},
    "census": BUILT | {"tools", "pins"},
    "codec-eval": BUILT | {"tools", "pins"},
    "roundtrip": BUILT | {"tools", "pins"},
    "store-size": BUILT | {"tools", "pins"},
    "store-estimate": BUILT | {"tools", "pins"},
    "coverage": BUILT | {"tests/unit", "fuzz", "scripts/coverage.sh",
                         "scripts/coverage_report.py"},
    "diag": BUILT | {"tools", "bench", "scripts/run_bench.py", "pins"},
    "fuzz": BUILT | {"fuzz", "scripts/fuzz_g3.py"},
    # The gate ran the same binaries by the runs' own runner, not by the G-3 launcher.
    "fuzz-gate": BUILT | {"fuzz"},
    "disturbances": set(),
}
ASSEMBLED = {
    "codec-eval": {"scripts/codec_eval_results.py", "scripts/build_preset.py",
                   "scripts/store_results.py"},
    "roundtrip": {"scripts/store_results.py", "scripts/build_preset.py"},
    "store-size": {"scripts/store_results.py", "scripts/build_preset.py"},
    "store-estimate": {"scripts/store_estimate.py", "results/codec-eval-12302019.json"},
    "diag": {"scripts/diag_summary.py"},
    "fuzz": {"scripts/fuzz_results.py", "scripts/fuzz_host.py", "scripts/build_preset.py",
             "scripts/check_fuzz.py"},
    "fuzz-gate": {"scripts/gate_results.py"},
}
# The exact paths under results/ each validator's pin may name, written out here, apart from the
# script's PIN_NAMES. G-3's file from before the tie, the last file a validator's pin let
# through, was replaced at 8616263, and its key went with it.
PIN_NAMES = {
    "protocol_1_comparison_files": (),
}
# So no kind declares a validator's pin, and the pin rules are shown on a stand-in: the fuzz
# kind declaring this key, and PIN_NAMES letting it pin the fixture's G-3 file alone.
STAND_IN_PIN = "a_validators_pin"


def results_of(commit):
    """One results file of each kind, by its path under results/, naming the commit as files
    of that kind do, in their names too where a kind's files are named by it."""
    return {
        "bench": ("bench/macOS-itch_codec-x.json", {"header": {"commit": commit}}),
        "compare": (f"compare/Linux-12302019-full-{commit[:12]}.json",
                    {"header": {"commit": commit}, "variant_selection": {
                        "source_commit": commit}}),
        "capacity": ("fullday-capacity-12302019.json",
                     {"label": "a capacity check", "day": "12302019", "systems": {
                         name: {"commit": commit, "variant": f"{name}-v", "stored_bytes": size,
                                "outcome": "finished", "wall_seconds": {"whole_run": 1}}
                         for name, size in (("parquet", 3000), ("arcticdb", 6000),
                                            ("questdb", 20000), ("questdb_class_a", 21000))}}),
        "census": ("census-12302019.json", {"commit": commit[:7]}),
        "codec-eval": ("codec-eval-12302019.json", {"commit": commit[:12]}),
        "roundtrip": ("roundtrip-10302019.json", {"commit": commit[:7]}),
        "store-size": ("store-size-12302019.json", {"commit": commit[:7], "day": "12302019"}),
        "store-estimate": ("store-estimate.json", {"days": [
            {"commit": commit[:12], "day": "12302019"},
            {"commit": commit[:12], "day": "10302019"}]}),
        "coverage": ("coverage.json", {"commit": commit[:12]}),
        "diag": ("diag/writer-profile-12302019-x.json", {"commit": commit}),
        "fuzz-gate": (f"fuzz-gate-{commit[:12]}.json", {"header": {"commit": commit}}),
        "fuzz": (f"fuzz-g3-{commit[:12]}.json", {"header": {"commit": commit},
                                              "runs": [{"commit": commit}]}),
        "disturbances": (f"disturbances-{commit[:12]}.json", {"commit": commit[:12]}),
    }


def git(repo, *arguments):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=test", "-c",
                           "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
                           *arguments], capture_output=True, text=True, check=True).stdout.strip()


def write(root, name, text):
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text, encoding="utf-8")


def write_json(root, name, document):
    write(root, name, json.dumps(document, indent=1) + "\n")


def hold_objects_still(root):
    """No automatic repack in a repository the tests make: a commit can start a detached `git
    maintenance run --auto`, which may pack and prune loose objects while a test copies the
    repository or removes one of them, so whether a test passed would turn on that race. A copy
    takes these settings with the rest of .git."""
    git(root, "config", "gc.auto", "0")
    git(root, "config", "maintenance.auto", "false")


def proofs_of(root, commit):
    """The proofs as prove_checks.py writes them at the tree's HEAD: its schema, the content key
    of HEAD's tree, and the last commit that changed a keyed file, which it names."""
    return {"schema": prove_checks.SCHEMA, "content_key": prove_checks.content_key(root),
            "source_commit": commit[:12]}


def make_repo(root):
    """The code at CODE; the results naming it at RESULTS; the proofs made at RESULTS, the last
    commit that changed a keyed file, kept by the content key of its tree, committed last."""
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    git(root, "init", "-q")
    hold_objects_still(root)
    for name in (*FILE_OF.values(), *PROSE, *PROVER_ONLY):
        write(root, name, "first\n")
    write_json(root, PINS, INPUT_PINS)
    # The words check_ties.py lists as no commit id, held as this repository's scripts and tests
    # hold them, so that the list is the tree's own here too.
    write(root, WORDS, "".join(f"{word}\n" for word, _ in check_ties.NOT_IDS))
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "the code measured")
    code = git(root, "rev-parse", "HEAD")
    for name, document in results_of(code).values():
        write_json(root, f"results/{name}", document)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "the results")
    results = git(root, "rev-parse", "HEAD")
    write_json(root, "results/check-proofs.json", proofs_of(root, results))
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "the proofs")
    return code, results, git(root, "rev-parse", "HEAD")


SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
SCRATCH = Path(tempfile.mkdtemp(dir=SCRATCH_ROOT))
REPO = SCRATCH / "repo"
CODE, RESULTS, PROOFS = make_repo(REPO)
FILES = {kind: f"results/{name}" for kind, (name, _) in results_of(CODE).items()}
FILES["proofs"] = "results/check-proofs.json"


def tearDownModule():
    shutil.rmtree(SCRATCH, ignore_errors=True)


class Run:
    def __init__(self, code, out, err):
        self.code, self.out, self.err = code, out, err

    def lines_of(self, name):
        """What the check said of one file, by its path under results/."""
        prefix = name.removeprefix("results/") + ": "
        return [line for line in (self.out + self.err).splitlines() if line.startswith(prefix)]

    def said(self, name):
        return "\n".join(self.lines_of(name))


def run_check(repo=REPO, *arguments):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = check_ties.main(["--repo", str(repo), *arguments])
    return Run(code, out.getvalue(), err.getvalue())


class TieTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(dir=SCRATCH))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.addCleanup(self.restore)

    def restore(self):
        git(REPO, "reset", "-q", "--hard", PROOFS)
        git(REPO, "clean", "-q", "-fdx")

    def change(self, name, commit=True):
        with (REPO / name).open("a", encoding="utf-8") as file:
            file.write("changed\n")
        if commit:
            git(REPO, "commit", "-q", "-am", f"change {name}")

    def change_pins(self, key, value):
        document = json.loads((REPO / PINS).read_text(encoding="utf-8"))
        document[key] = value
        write_json(REPO, PINS, document)
        git(REPO, "commit", "-q", "-am", f"change the pins' {key}")

    def assert_same(self, result, kind):
        said = result.said(FILES[kind])
        if kind == "proofs":
            self.assertIn("ok, made at content key", said, kind)
        elif MEASURED.get(kind) == set() and kind not in ASSEMBLED:
            self.assertIn("ok, names", said, kind)
        else:
            self.assertIn("ok, nothing it measures changed since", said, kind)

    def commit_with_proofs(self, message):
        """Commits the tree, then the proofs made at that commit, as prove_checks.py writes
        them, so that only the file under test can untie anything."""
        git(REPO, "add", "-A")
        git(REPO, "commit", "-q", "-m", message)
        head = git(REPO, "rev-parse", "HEAD")
        write_json(REPO, "results/check-proofs.json", proofs_of(REPO, head))
        git(REPO, "commit", "-q", "-am", "the proofs again")

    def assert_proofs_of_another_key(self, result):
        """The proofs, kept by the content key of HEAD's tree, differ for a committed change of
        anything they key, which the key cannot name."""
        said = result.said(FILES["proofs"])
        self.assertIn("another key, so what it proves changed since", said)
        self.assertIn("(proofs)", said)

    def assert_measured_change(self, result, kind, path):
        said = result.said(FILES[kind])
        self.assertIn("what it measures changed since", said, kind)
        self.assertIn(path, said, kind)


class SameContent(TieTest):
    def test_unchanged_code_passes_for_every_kind(self):
        result = run_check()
        self.assertEqual(result.code, check_ties.EXIT_OK, result.err)
        for kind in FILES:
            with self.subTest(kind=kind):
                self.assert_same(result, kind)
        self.assertIn("check_ties: 14 files: 14 same, 0 pinned, 0 differs", result.out)

    def test_a_short_commit_is_resolved(self):
        result = run_check()
        self.assertIn(f"changed since {CODE[:7]} (census)", result.said(FILES["census"]))

    def test_the_command_line_exits_with_the_verdict(self):
        done = subprocess.run([sys.executable, "-I", str(SCRIPT), "--repo", str(REPO)],
                              capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.change(FILE_OF["src"])
        done = subprocess.run([sys.executable, "-I", str(SCRIPT), "--repo", str(REPO)],
                              capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, check_ties.EXIT_REFUSED, done.stdout)
        self.assertIn(FILE_OF["src"], done.stderr)


class MeasuredChange(TieTest):
    def test_a_change_in_each_measured_path_fails_every_kind_that_measures_it(self):
        paths = sorted(set().union(*MEASURED.values()) - {"pins"})
        for path in paths:
            with self.subTest(path=path):
                self.change(FILE_OF[path])
                result = run_check()
                self.restore()
                self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)
                for kind, measured in MEASURED.items():
                    said = result.said(FILES[kind])
                    if path in measured:
                        self.assert_measured_change(result, kind, FILE_OF[path])
                        self.assertIn(f"measured at {CODE[:7]}", said)
                    else:
                        # A script one kind runs may assemble another: that is the other tier.
                        self.assertNotIn("what it measures changed", said, kind)
                # The prover's key is all code: every change of code is one.
                self.assert_proofs_of_another_key(result)

    def test_a_change_in_the_input_pins_fails_every_kind_on_real_data(self):
        for key in ("days", "slices"):
            with self.subTest(key=key):
                self.change_pins(key, {"another": {"sha256": "0000"}})
                result = run_check()
                self.restore()
                self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)
                for kind, measured in MEASURED.items():
                    if "pins" in measured:
                        self.assert_measured_change(result, kind, f"{PINS} ({key})")
                    else:
                        self.assert_same(result, kind)

    def test_an_uncommitted_or_new_measured_file_fails(self):
        self.change(FILE_OF["src"], commit=False)
        result = run_check()
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)
        self.assert_measured_change(result, "bench", FILE_OF["src"])
        self.restore()
        write(REPO, "tools/tick_new.cpp", "int h();\n")
        result = run_check()
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)
        self.assert_measured_change(result, "census", "tools/tick_new.cpp")
        self.assert_same(result, "bench")

    def test_the_file_the_commit_and_the_paths_are_named(self):
        self.change(FILE_OF["bench"])
        result = run_check()
        self.assertIn(f"bench/macOS-itch_codec-x.json: measured at {CODE[:12]}, and what it "
                      f"measures changed since: {FILE_OF['bench']}. Measure it again at this "
                      "code (bench)", result.err)

    def test_every_commit_a_file_names_is_judged(self):
        other = git(REPO, "rev-parse", "HEAD")
        name, document = results_of(CODE)["capacity"]
        document["systems"]["questdb"]["commit"] = other
        write_json(REPO, f"results/{name}", document)
        git(REPO, "commit", "-q", "-am", "a second system measured later")
        self.change(FILE_OF["compare"])
        result = run_check()
        said = result.said(FILES["capacity"])
        self.assertIn(f"measured at {CODE[:12]}", said)
        self.assertIn(f"measured at {other[:12]}", said)


class AssembledChange(TieTest):
    def test_a_change_to_what_assembled_a_file_after_it_was_written_fails_it(self):
        for path in sorted(set().union(*ASSEMBLED.values())):
            with self.subTest(path=path):
                if path.startswith("results/"):
                    document = json.loads((REPO / path).read_text(encoding="utf-8"))
                    document["measured_again"] = True
                    write_json(REPO, path, document)
                    git(REPO, "commit", "-q", "-am", f"change {path}")
                else:
                    self.change(FILE_OF[path])
                result = run_check()
                self.restore()
                self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)
                for kind, assembled in ASSEMBLED.items():
                    said = result.said(FILES[kind])
                    if path in assembled:
                        self.assertIn(f"written at {RESULTS[:12]}, and what assembled it "
                                      f"changed since: {path}", said, kind)
                    else:
                        self.assertNotIn("what assembled it changed", said, kind)

    def test_an_assembler_changed_before_the_file_was_written_passes(self):
        # diag_summary.py did not exist at the freeze commit the diagnostic files name.
        git(REPO, "reset", "-q", "--hard", CODE)
        self.change(FILE_OF["scripts/diag_summary.py"])
        name, document = results_of(CODE)["diag"]
        write_json(REPO, f"results/{name}", document)
        git(REPO, "add", "-A")
        git(REPO, "commit", "-q", "-m", "the diagnostic file")
        result = run_check()
        self.assert_same(result, "diag")

    def test_a_file_not_committed_as_it_is_is_not_judged_against_what_assembled_it(self):
        # Review TD-2: no commit wrote it as it is, so there is nothing to compare from.
        self.change(FILE_OF["scripts/diag_summary.py"], commit=False)
        name, document = results_of(CODE)["diag"]
        document["again"] = True
        write_json(REPO, f"results/{name}", document)
        write_json(REPO, "results/store-size-20202020.json", {"commit": CODE[:7]})
        result = run_check()
        for said in (result.said(FILES["diag"]),
                     result.said("results/store-size-20202020.json")):
            self.assertIn("not judged against what assembled it: commit it first", said)
            self.assertNotIn("ok", said)
        self.assertIn("2 unjudged", result.out)
        # A kind with nothing assembled is judged as it is.
        write_json(REPO, "results/census-20202020.json", {"commit": CODE[:7]})
        self.assertIn("ok, nothing it measures changed since",
                      run_check().said("results/census-20202020.json"))

    def test_an_uncommitted_results_file_is_no_pass(self):
        # Not judged itself, and it unties the proofs, whose key holds every results file but
        # the proofs and the coverage summary: the step fails, as it already did.
        path = REPO / FILES["roundtrip"]
        path.write_text(path.read_text(encoding="utf-8") + " ", encoding="utf-8")
        result = run_check()
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out + result.err)
        self.assertIn("not judged against what assembled it: commit it first",
                      result.said(FILES["roundtrip"]))
        self.assertIn(f"what it keys differs from HEAD, or is not committed: "
                      f"{FILES['roundtrip']}", result.said(FILES["proofs"]))


class ChangeElsewhere(TieTest):
    def test_prose_faults_and_the_prover_change_no_figure(self):
        for name in PROSE:
            self.change(name)
        result = run_check()
        self.assertEqual(result.code, check_ties.EXIT_OK, result.err)
        for kind in FILES:
            self.assert_same(result, kind)

    def test_scripts_and_tests_no_measurement_runs_untie_only_the_proofs(self):
        for name in PROVER_ONLY:
            with self.subTest(name=name):
                self.change(name)
                result = run_check()
                self.restore()
                self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)
                for kind in MEASURED:
                    self.assert_same(result, kind)
                self.assert_proofs_of_another_key(result)

    def test_the_g2_planner_does_not_untie_the_round_trip_file(self):
        self.change("scripts/g2_plan.py")
        result = run_check()
        self.assert_same(result, "roundtrip")
        self.assert_same(result, "store-size")

    def test_the_exemption_pins_change_no_input(self):
        self.change_pins("replaced_comparison_files", {"Linux-12302019-full-0.json": "00"})
        result = run_check()
        for kind in MEASURED:
            self.assert_same(result, kind)


class ProofsByContent(TieTest):
    """The proofs are the same only as a record of prove_checks.py's schema whose content key is
    HEAD's tree's, by the prover's own function, with nothing keyed left uncommitted; the commit
    they name is held in the history, and decides nothing."""

    def commit_proofs(self, document):
        write_json(REPO, FILES["proofs"], document)
        git(REPO, "commit", "-q", "-am", "the proofs")

    def test_a_record_made_at_this_tree_is_the_same(self):
        result = run_check()
        self.assertEqual(result.code, check_ties.EXIT_OK, result.err)
        self.assertIn(f"ok, made at content key "
                      f"{prove_checks.short_key(prove_checks.content_key(REPO))}, that of HEAD's "
                      f"tree, and nothing it keys differs from HEAD; it names {RESULTS[:12]}",
                      result.said(FILES["proofs"]))

    def test_the_same_tree_under_another_commit_id_is_the_same(self):
        other = git(REPO, "commit-tree", "HEAD^{tree}", "-p", "HEAD^", "-m", "the same tree")
        self.assertNotEqual(other, PROOFS)
        git(REPO, "reset", "-q", "--hard", other)
        result = run_check()
        self.assertEqual(result.code, check_ties.EXIT_OK, result.err)
        self.assert_same(result, "proofs")

    def test_a_record_of_the_old_schema_differs(self):
        # As the prover wrote it before its record was kept by content, at the code it names.
        self.commit_proofs({"schema": check_ties.OLD_PROOFS_SCHEMA,
                            "source_commit": prove_checks.source_commit(REPO)})
        result = run_check()
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)
        self.assertIn("check-proofs.json: a record of the old schema tick-store-check-proofs-1, "
                      "kept by the id of the commit it names, not by the content key of what it "
                      "proves: prove the checks again at this code (proofs)", result.err)
        self.assertIn("1 differs", result.out)

    def test_a_record_with_no_key_differs(self):
        document = proofs_of(REPO, prove_checks.source_commit(REPO))
        del document["content_key"]
        self.commit_proofs(document)
        result = run_check()
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)
        self.assertIn("a record with no content key", result.said(FILES["proofs"]))
        self.commit_proofs(dict(document, content_key="sha256:abc"))
        self.assertIn("its content_key is 'sha256:abc', not sha256: and 64 hex digits",
                      run_check().said(FILES["proofs"]))

    def test_a_record_of_another_key_differs_even_at_its_commit(self):
        # Kept by its commit, as before, it would pass: it names the last commit that changed a
        # keyed file. Its key is the tree's before that commit.
        before = prove_checks.content_key(REPO)
        self.change("scripts/check_results.py")
        self.commit_proofs(dict(proofs_of(REPO, prove_checks.source_commit(REPO)),
                                content_key=before))
        self.assertEqual(json.loads((REPO / FILES["proofs"]).read_text())["source_commit"],
                         git(REPO, "rev-parse", "HEAD^")[:12])
        result = run_check()
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)
        self.assertIn(f"made at content key {prove_checks.short_key(before)}, and HEAD's tree "
                      f"gives {prove_checks.short_key(prove_checks.content_key(REPO))}: another "
                      "key", result.said(FILES["proofs"]))

    def test_a_keyed_file_not_committed_differs_and_is_named(self):
        self.change("scripts/check_results.py", commit=False)
        write(REPO, "tests/scripts/test_new.py", "new\n")
        result = run_check()
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)
        self.assertIn("what it keys differs from HEAD, or is not committed: "
                      "scripts/check_results.py, tests/scripts/test_new.py. Commit it, then prove "
                      "the checks again (proofs)", result.err)
        # Prose and the faults are not keyed, committed or not.
        self.restore()
        self.change("docs/NOTES.md", commit=False)
        write(REPO, "faults/new.patch", "new\n")
        self.assertEqual(run_check().code, check_ties.EXIT_OK)

    def test_a_key_git_cannot_read_is_a_refusal(self):
        def unreadable(repo):
            raise RuntimeError("git diff-tree: a failure for the test")
        kinds = tuple(dataclasses.replace(kind, content_key=unreadable)
                      if kind.content_key is not None else kind for kind in check_ties.KINDS)
        with mock.patch.object(check_ties, "KINDS", kinds):
            result = run_check()
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)
        self.assertIn("cannot read the content key of HEAD's tree: git diff-tree: a failure for "
                      "the test", result.said(FILES["proofs"]))

    def test_the_commit_a_record_names_decides_nothing(self):
        # A record of HEAD's key that names a commit of the history at which keyed content
        # differs is the same: the commit is for its reader.
        named = git(REPO, "rev-parse", "HEAD")
        self.change("scripts/check_results.py")
        self.commit_proofs(proofs_of(REPO, named))
        self.assertNotEqual(git(REPO, "diff", "--name-only", named, "HEAD", "--",
                                "scripts/check_results.py"), "")
        result = run_check()
        self.assertEqual(result.code, check_ties.EXIT_OK, result.err)
        self.assertIn(f"ok, made at content key "
                      f"{prove_checks.short_key(prove_checks.content_key(REPO))}, that of HEAD's "
                      f"tree, and nothing it keys differs from HEAD; it names {named[:12]}",
                      result.said(FILES["proofs"]))

    def test_the_command_line_gives_the_old_schema_exit_1_and_no_traceback(self):
        self.commit_proofs({"schema": check_ties.OLD_PROOFS_SCHEMA,
                            "source_commit": RESULTS[:12]})
        done = subprocess.run([sys.executable, "-I", str(SCRIPT), "--repo", str(REPO)],
                              capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, check_ties.EXIT_REFUSED, done.stdout)
        self.assertIn("a record of the old schema", done.stderr)
        self.assertNotIn("Traceback", done.stderr)


def stand_in_pin(test):
    """For the rest of the test, the fuzz kind declares STAND_IN_PIN, and PIN_NAMES lets it pin
    the fixture's G-3 file alone."""
    kinds = tuple(dataclasses.replace(kind, pin=STAND_IN_PIN) if kind.name == "fuzz" else kind
                  for kind in check_ties.KINDS)
    for patcher in (mock.patch.object(check_ties, "KINDS", kinds),
                    mock.patch.dict(check_ties.PIN_NAMES,
                                    {STAND_IN_PIN: (Path(FILES["fuzz"]).name,)})):
        patcher.start()
        test.addCleanup(patcher.stop)


class Pinned(TieTest):
    def setUp(self):
        super().setUp()
        stand_in_pin(self)

    def pins_for(self, *kinds, names=None):
        pins = {}
        keys = {"compare": "protocol_1_comparison_files", "fuzz": STAND_IN_PIN}
        for kind in kinds:
            path = REPO / FILES[kind]
            name = (names or {}).get(kind, path.name)
            pins.setdefault(keys[kind], {})[name] = hashlib.sha256(
                path.read_bytes()).hexdigest()
        target = self.dir / "pins.json"
        write_json(self.dir, "pins.json", pins)
        return target

    def test_a_pinned_file_is_reported_and_not_judged(self):
        pins = self.pins_for("fuzz")
        self.change(FILE_OF["src"])
        result = run_check(REPO, "--pins", str(pins))
        for kind, key in (("fuzz", STAND_IN_PIN),):
            with self.subTest(kind=kind):
                said = result.said(FILES[kind])
                self.assertIn(f"pinned under {key} in the pins file: measured at", said)
                self.assertIn("1 measured paths changed since; not judged", said)
                self.assertIn(said, result.out)
        # The others are judged, and refused.
        self.assertEqual(result.code, check_ties.EXIT_REFUSED)
        self.assert_measured_change(result, "store-size", FILE_OF["src"])
        self.assertIn("12 differs", result.out)
        self.assertIn("1 pinned", result.out)

    def test_pinned_files_alone_pass(self):
        pins = self.pins_for("fuzz")
        result = run_check(REPO, "--pins", str(pins))
        self.assertEqual(result.code, check_ties.EXIT_OK, result.err)

    def test_a_pin_of_other_bytes_does_not_hold(self):
        pins = self.pins_for("fuzz")
        document = json.loads((REPO / FILES["fuzz"]).read_text(encoding="utf-8"))
        document["edited"] = True
        write_json(REPO, FILES["fuzz"], document)
        self.change(FILE_OF["src"])
        result = run_check(REPO, "--pins", str(pins))
        self.assertNotIn("pinned", result.said(FILES["fuzz"]))
        self.assert_measured_change(result, "fuzz", FILE_OF["src"])

    def test_another_file_is_no_pin_and_its_line_is_refused(self):
        # Review TD-4: a validator's key takes any SHA-256 under it, whatever the name, so only
        # the exact paths PIN_NAMES holds may be pinned there.
        source = REPO / FILES["fuzz"]
        # Named by a commit of the fixture's history, so the name's own id is no reason to
        # refuse it and the pin's line is.
        other = REPO / f"results/fuzz-g3-{RESULTS[:12]}.json"
        other.write_bytes(source.read_bytes() + b" ")
        self.commit_with_proofs("another fuzz file")
        pins = self.pins_for("fuzz")
        document = json.loads(pins.read_text(encoding="utf-8"))
        document[STAND_IN_PIN][other.name] = hashlib.sha256(
            other.read_bytes()).hexdigest()
        write_json(self.dir, "pins.json", document)
        result = run_check(REPO, "--pins", str(pins))
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)
        self.assertIn(f"check_ties: {STAND_IN_PIN} in the pins file pins "
                      f"{other.name}, and check_ties.py lets only "
                      f"{Path(FILES['fuzz']).name}", result.err)
        self.assertNotIn("pinned", result.said("results/" + other.name))
        self.assertIn("pinned under", result.said(FILES["fuzz"]))

    def test_no_file_may_be_pinned_as_protocol_1(self):
        # The freeze replaced every protocol 1 comparison file, so a line under the comparison
        # validator's key, even for a comparison file's own name and bytes, is refused and pins
        # nothing.
        result = run_check(REPO, "--pins", str(self.pins_for("compare")))
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)
        self.assertIn("check_ties: protocol_1_comparison_files in the pins file pins "
                      f"{Path(FILES['compare']).name}, and check_ties.py lets no file be "
                      "pinned there", result.err)
        self.assertNotIn("pinned", result.said(FILES["compare"]))

    def test_a_pin_names_its_file_by_its_path_under_results(self):
        # The same bytes under the same name in another folder are no pinned file.
        copy = REPO / "results/old" / Path(FILES["fuzz"]).name
        copy.parent.mkdir()
        copy.write_bytes((REPO / FILES["fuzz"]).read_bytes())
        self.commit_with_proofs("a copy elsewhere")
        result = run_check(REPO, "--pins", str(self.pins_for("fuzz")))
        self.assertIn("pinned under", result.said(FILES["fuzz"]))
        self.assertNotIn("pinned under", result.said("results/old/" + copy.name))

    def test_the_names_that_may_be_pinned_are_fixed(self):
        self.assertEqual({key: names for key, names in check_ties.PIN_NAMES.items()
                          if key != STAND_IN_PIN}, PIN_NAMES)
        self.assertEqual(check_ties.REPLACED_KEPT, (
            ("compare/replaced/Linux-12302019-full-67ae574f5666.json",
             "e8d447073c29d83c2341357df8ca01fa9afaa50d4f235590d5506e0d10a41a25"),))
        # One key for a replaced file, the one render_results.py reads it by.
        self.assertEqual(check_ties.REPLACED_PINS, render_results.REPLACED_PINS)
        self.assertEqual(check_ties.REPLACED_FOLDER,
                         f"compare/{render_results.REPLACED}")
        self.assertEqual(check_ties.NOT_RESULTS, ())

    def replaced(self, kept_at, code_digest=None, pinned_digest=None, listed=None):
        """A comparison file kept for the record at results/<kept_at>, REPLACED_KEPT naming it
        with `code_digest`, and the pins file naming `listed` with `pinned_digest`, each by
        default the path and the SHA-256 of its bytes."""
        kept = REPO / "results" / kept_at
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_bytes((REPO / FILES["compare"]).read_bytes() + b" ")
        self.commit_with_proofs("a replaced file kept")
        digest = hashlib.sha256(kept.read_bytes()).hexdigest()
        write_json(self.dir, "pins.json", {"replaced_comparison_files": {
            Path(listed or kept_at).name: pinned_digest or digest}})
        self.change(FILE_OF["compare"])
        with mock.patch.object(check_ties, "REPLACED_KEPT", ((kept_at, code_digest or digest),)):
            result = run_check(REPO, "--pins", str(self.dir / "pins.json"))
        return result, f"results/{kept_at}"

    KEPT = f"compare/replaced/Linux-12302019-full-{CODE[:12]}.json"

    def test_a_replaced_file_kept_for_the_record_is_pinned_by_path_and_sha256(self):
        result, kept = self.replaced(self.KEPT)
        self.assertIn("pinned under replaced_comparison_files in the pins file",
                      result.said(kept))
        self.assertNotIn("check_ties: replaced", result.err)

    def test_a_replaced_file_is_pinned_only_with_its_own_sha256_in_both_places(self):
        for digests in ({"pinned_digest": "0" * 64}, {"code_digest": "0" * 64}):
            with self.subTest(**digests):
                result, kept = self.replaced(self.KEPT, **digests)
                self.restore()
                self.assertNotIn("pinned", result.said(kept))
                self.assertIn("what it measures changed since", result.said(kept))

    def test_a_replaced_file_outside_a_replaced_folder_is_refused(self):
        result, kept = self.replaced(f"compare/kept/Linux-12302019-full-{CODE[:12]}.json")
        self.assertEqual(result.code, check_ties.EXIT_REFUSED)
        self.assertIn("check_ties: REPLACED_KEPT holds compare/kept/Linux-12302019-full-"
                      f"{CODE[:12]}.json: a file kept for the record lives in compare/replaced/",
                      result.err)
        self.assertNotIn("pinned", result.said(kept))
        self.assertIn("what it measures changed since", result.said(kept))

    def test_a_replaced_pin_no_code_names_is_refused(self):
        result, kept = self.replaced(self.KEPT, listed="compare/replaced/another.json")
        self.assertEqual(result.code, check_ties.EXIT_REFUSED)
        self.assertIn("check_ties: replaced_comparison_files in the pins file pins "
                      "another.json", result.err)
        self.assertNotIn("pinned", result.said(kept))

    def test_a_round_trip_file_is_never_pinned(self):
        # The round-trip files from before the exit codes were replaced at the freeze, and
        # their key went with them: a line under it for a file's own name and bytes pins nothing.
        pins = self.dir / "pins.json"
        write_json(self.dir, "pins.json", {"roundtrip_files_before_exit_codes": {
            Path(FILES["roundtrip"]).name: hashlib.sha256(
                (REPO / FILES["roundtrip"]).read_bytes()).hexdigest()}})
        self.change(FILE_OF["src"])
        result = run_check(REPO, "--pins", str(pins))
        self.assertNotIn("pinned", result.said(FILES["roundtrip"]))
        self.assert_measured_change(result, "roundtrip", FILE_OF["src"])

    def test_a_g3_file_is_never_pinned_under_the_key_from_before_the_tie(self):
        # G-3's file from before the tie was replaced at 8616263, and its key went with it: a
        # line under it for the G-3 file's own name and bytes pins nothing.
        pins = self.dir / "pins.json"
        write_json(self.dir, "pins.json", {"fuzz_g3_file_before_the_tie": {
            Path(FILES["fuzz"]).name: hashlib.sha256(
                (REPO / FILES["fuzz"]).read_bytes()).hexdigest()}})
        self.change(FILE_OF["src"])
        result = run_check(REPO, "--pins", str(pins))
        self.assertNotIn("pinned", result.said(FILES["fuzz"]))
        self.assert_measured_change(result, "fuzz", FILE_OF["src"])

    def test_a_pin_holds_only_for_its_own_kind(self):
        pins = self.dir / "pins.json"
        write_json(self.dir, "pins.json", {STAND_IN_PIN: {
            "store-size-12302019.json": hashlib.sha256(
                (REPO / FILES["store-size"]).read_bytes()).hexdigest()}})
        self.change(FILE_OF["src"])
        result = run_check(REPO, "--pins", str(pins))
        self.assertNotIn("pinned", result.said(FILES["store-size"]))


class NoCommit(TieTest):
    # Review TD-8: each file is committed with the proofs brought up to date, so the exit code
    # is the refusal's own.
    def assert_alone(self, result, outcome):
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)
        self.assertIn(f"0 differs", result.out)
        self.assertIn(f"1 {outcome}", result.out)

    def test_a_file_that_names_no_commit_fails(self):
        write_json(REPO, "results/census-10302019.json", {"day": "10302019"})
        self.commit_with_proofs("a file naming no commit")
        result = run_check()
        self.assert_alone(result, "no commit")
        self.assertIn("census-10302019.json: names no commit it was measured at", result.err)

    def test_a_commit_git_cannot_read_fails(self):
        for value in ("unknown", "abcd", "0123ab", 7):
            with self.subTest(value=value):
                write_json(REPO, "results/census-10302019.json", {"commit": value})
                self.commit_with_proofs("a file naming no readable commit")
                result = run_check()
                self.restore()
                self.assert_alone(result, "refused")
                self.assertIn(f"census-10302019.json: commit is {value!r}, not a commit",
                              result.err)

    def test_a_file_of_no_kind_fails(self):
        write_json(REPO, "results/latency-12302019.json", {"commit": CODE})
        self.commit_with_proofs("a file of no kind")
        result = run_check()
        self.assert_alone(result, "no kind")
        self.assertIn("latency-12302019.json: no kind in check_ties.py's KINDS", result.err)

    def test_every_file_under_results_is_examined(self):
        # Review TD-3: a results format that is not JSON meets "no kind" too.
        write(REPO, "results/latency-1.csv", f"commit,{'0' * 40}\n")
        write(REPO, "results/census-2.json.gz", "not even gzip")
        write(REPO, "results/notes/whatever.txt", "x")
        self.commit_with_proofs("files that are not JSON")
        result = run_check()
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)
        for name in ("latency-1.csv", "census-2.json.gz", "notes/whatever.txt"):
            self.assertIn(f"{name}: no kind in check_ties.py's KINDS", result.err)
        self.assertIn("17 files:", result.out)
        self.assertIn("3 no kind", result.out)

    def test_a_file_not_results_lists_is_named_and_not_judged(self):
        write(REPO, "results/notes/whatever.txt", "x")
        self.commit_with_proofs("a listed file")
        with mock.patch.object(check_ties, "NOT_RESULTS",
                               (("notes/*.txt", "a stand-in for a listed kind of file"),)):
            result = run_check()
        self.assertEqual(result.code, check_ties.EXIT_OK, result.err)
        self.assertIn("notes/whatever.txt: not a results file: a stand-in for a listed kind of "
                      "file", result.out)
        self.assertIn("14 files:", result.out)

    def test_a_file_that_cannot_be_read_fails(self):
        for content in (b"{not json", b'{"commit": "\xff"}'):
            with self.subTest(content=content):
                (REPO / "results/census-10302019.json").write_bytes(content)
                self.commit_with_proofs("an unreadable file")
                result = run_check()
                self.restore()
                self.assert_alone(result, "refused")
                self.assertIn("census-10302019.json: cannot read it:", result.err)

    def test_a_kind_with_no_paths_holds_only_its_commit(self):
        result = run_check()
        self.assertIn("ok, names " + CODE[:12] + ", which HEAD's history holds; nothing "
                      "tracked builds, runs or writes it (disturbances)",
                      result.said(FILES["disturbances"]))
        write_json(REPO, FILES["disturbances"], {"commit": MissingCommit.MADE_UP})
        self.commit_with_proofs("a disturbances file naming a made-up commit")
        self.assert_alone(run_check(), "refused")


class MissingCommit(TieTest):
    MADE_UP = "0123456789ab" + "0" * 28

    def test_a_commit_a_full_clone_lacks_fails(self):
        write_json(REPO, FILES["bench"], {"header": {"commit": self.MADE_UP}})
        result = run_check()
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)
        self.assertIn(f"{self.MADE_UP[:12]} is in no commit of this checkout's full history",
                      result.said(FILES["bench"]))

    def test_a_commit_a_shallow_clone_lacks_is_not_judged(self):
        shallow = self.dir / "shallow"
        subprocess.run(["git", "clone", "-q", "--depth", "1", REPO.as_uri(), str(shallow)],
                       check=True, capture_output=True)
        git(shallow, "config", "gc.auto", "0")
        git(shallow, "config", "maintenance.auto", "false")
        result = run_check(shallow)
        self.assertEqual(result.code, check_ties.EXIT_UNJUDGED, result.out + result.err)
        self.assertIn(f"not judged: {CODE[:12]} is not in this checkout's history, as in a "
                      "shallow clone", result.said(FILES["bench"]))
        self.assertNotIn("ok", result.said(FILES["bench"]))

    def test_a_difference_beside_a_commit_a_shallow_clone_lacks_fails(self):
        # Review TD-8: one commit differs and one the clone lacks; the difference decides.
        shallow = self.dir / "shallow"
        subprocess.run(["git", "clone", "-q", "--depth", "1", REPO.as_uri(), str(shallow)],
                       check=True, capture_output=True)
        git(shallow, "config", "gc.auto", "0")
        git(shallow, "config", "maintenance.auto", "false")
        head = git(shallow, "rev-parse", "HEAD")
        name, document = results_of(CODE)["capacity"]
        document["systems"]["questdb"]["commit"] = head
        write_json(shallow, f"results/{name}", document)
        with (shallow / FILE_OF["src"]).open("a", encoding="utf-8") as file:
            file.write("changed\n")
        result = run_check(shallow)
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out + result.err)
        said = result.said(FILES["capacity"])
        self.assertIn(f"measured at {head[:12]}, and what it measures changed since", said)
        self.assertNotIn("not judged", said)

    def test_a_commit_not_in_heads_history_fails(self):
        # Review TD-5: a commit of another branch, or one rebased away that this clone still
        # holds, which CI's fresh clone would not.
        git(REPO, "checkout", "-q", "-b", "side")
        self.addCleanup(git, REPO, "branch", "-q", "-D", "side")
        self.change("docs/NOTES.md")
        side = git(REPO, "rev-parse", "HEAD")
        git(REPO, "checkout", "-q", "-")
        write_json(REPO, "results/census-10302019.json", {"commit": side})
        self.commit_with_proofs("a file naming a commit of another branch")
        result = run_check()
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)
        self.assertIn(f"census-10302019.json: {side[:12]} is not in HEAD's history", result.err)
        self.assertIn("1 refused", result.out)

    def test_a_refusal_beside_a_shallow_clone_still_fails(self):
        shallow = self.dir / "shallow"
        subprocess.run(["git", "clone", "-q", "--depth", "1", REPO.as_uri(), str(shallow)],
                       check=True, capture_output=True)
        git(shallow, "config", "gc.auto", "0")
        git(shallow, "config", "maintenance.auto", "false")
        write_json(shallow, "results/census-10302019.json", {"day": "10302019"})
        result = run_check(shallow)
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)


class NoHistory(TieTest):
    def exported(self):
        exported = self.dir / "exported"
        shutil.copytree(REPO, exported, ignore=shutil.ignore_patterns(".git"))
        (exported / "COMMIT").write_text(PROOFS + "\n", encoding="utf-8")
        return exported

    def test_an_exported_tree_is_not_judged_and_says_so(self):
        result = run_check(self.exported())
        self.assertEqual(result.code, check_ties.EXIT_UNJUDGED, result.out + result.err)
        for kind in FILES:
            with self.subTest(kind=kind):
                said = result.said(FILES[kind])
                self.assertIn("not judged: no history here: measured at", said)
                self.assertNotIn("ok", said)
        self.assertIn("check_ties: not judged: no history here: exported is not a git checkout",
                      result.err)
        self.assertIn("14 unjudged", result.out)

    def test_a_pinned_file_is_still_reported_pinned(self):
        stand_in_pin(self)
        tree = self.exported()
        pins = tree / "exemptions.json"
        write_json(tree, "exemptions.json", {STAND_IN_PIN: {
            Path(FILES["fuzz"]).name: hashlib.sha256(
                (tree / FILES["fuzz"]).read_bytes()).hexdigest()}})
        result = run_check(tree, "--pins", str(pins))
        self.assertIn(f"pinned under {STAND_IN_PIN}", result.said(FILES["fuzz"]))

    def test_a_file_with_no_commit_fails_there_too(self):
        tree = self.exported()
        write_json(tree, "results/census-10302019.json", {"day": "10302019"})
        result = run_check(tree)
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)


class GitErrors(TieTest):
    """Review TD-1 and TD-7: a git command that fails is a refusal naming it, never "nothing
    changed"; only a tree with no repository at all is not judged."""

    def copy(self):
        copy = self.dir / "copy"
        shutil.copytree(REPO, copy, symlinks=True)
        hold_objects_still(copy)
        return copy

    def test_a_missing_object_is_a_refusal_naming_the_command(self):
        copy = self.copy()
        with (copy / FILE_OF["scripts/store_results.py"]).open("a", encoding="utf-8") as file:
            file.write("changed\n")
        git(copy, "commit", "-q", "-am", "the assembler changed")
        lost = git(copy, "rev-parse", "HEAD")
        with (copy / "docs/NOTES.md").open("a", encoding="utf-8") as file:
            file.write("later\n")
        git(copy, "commit", "-q", "-am", "later")
        self.assertIn("what assembled it changed since",
                      run_check(copy).said(FILES["roundtrip"]))
        # First the commit's own tree, which `git log` of the file reads and the list of
        # HEAD's history, which the commit ids are resolved through, does not; then the commit.
        for lost_object in (git(copy, "rev-parse", f"{lost}^{{tree}}"), lost):
            loose = copy / ".git" / "objects" / lost_object[:2] / lost_object[2:]
            if not loose.is_file():
                self.fail(f"the object {lost_object} is not loose at {loose}, so this test "
                          "cannot remove it: git packed it, though the copy's gc.auto is 0 and "
                          "its maintenance.auto false (git count-objects -v: "
                          f"{' '.join(git(copy, 'count-objects', '-v').split())})")
            loose.unlink()
            result = run_check(copy)
            self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)
            said = result.said(FILES["roundtrip"])
            self.assertIn("cannot compare: git ", said)
            self.assertIn("exited 128", said)
            self.assertNotIn("ok", said)

    def test_a_git_command_git_refuses_is_a_refusal(self):
        census = next(kind for kind in check_ties.KINDS if kind.name == "census")
        broken = check_ties.Kind(census.name, census.files, (("src", "x"), (":(bogus)x", "y")))
        kinds = tuple(broken if kind is census else kind for kind in check_ties.KINDS)
        with mock.patch.object(check_ties, "KINDS", kinds):
            result = run_check()
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)
        self.assertIn("cannot compare: git diff --name-only", result.said(FILES["census"]))
        self.assert_same(result, "bench")

    def test_a_git_dir_git_cannot_read_is_refused(self):
        copy = self.copy()
        (copy / ".git" / "HEAD").write_text("garbage\n", encoding="utf-8")
        result = run_check(copy)
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out + result.err)
        self.assertIn("check_ties: cannot judge: copy holds a .git that git does not read",
                      result.err)

    def test_the_tree_given_as_repo_dot_is_named_by_its_folder(self):
        # Review R9-5: `--repo .` gave the refusal an empty name, "cannot judge:  holds a .git".
        copy = self.copy()
        (copy / ".git" / "HEAD").write_text("garbage\n", encoding="utf-8")
        done = subprocess.run([sys.executable, "-I", str(SCRIPT), "--repo", "."], cwd=copy,
                              capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, check_ties.EXIT_REFUSED, done.stdout + done.stderr)
        self.assertIn("check_ties: cannot judge: copy holds a .git that git does not read",
                      done.stderr)
        done = subprocess.run([sys.executable, "-I", str(SCRIPT), "--repo", ".", "--results",
                               ".", "--pins", str(REPO / PINS)], cwd=REPO / "results",
                              capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, check_ties.EXIT_REFUSED, done.stdout + done.stderr)
        self.assertIn("check_ties: cannot judge: results is a folder inside the checkout repo",
                      done.stderr)

    def test_a_git_dir_git_cannot_read_in_no_checkout_is_refused_alike(self):
        # Review R7-5: in a folder no checkout holds, as an exported tree on the Linux host,
        # git finds no repository above the one it cannot read and exits 128; that is the same
        # refusal. Here git is answered as it answers there, wherever this tree is.
        copy = self.copy()
        (copy / ".git" / "HEAD").write_text("garbage\n", encoding="utf-8")
        real = check_ties.git

        def git(repo, *arguments):
            if arguments == ("rev-parse", "--show-toplevel"):
                return subprocess.CompletedProcess(
                    ["git", *arguments], 128, "", "fatal: not a git repository (or any of the "
                    "parent directories): .git\n")
            return real(repo, *arguments)
        with mock.patch.object(check_ties, "git", git):
            result = run_check(copy)
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out + result.err)
        self.assertIn("check_ties: cannot judge: copy holds a .git that git does not read as its "
                      "own repository: git rev-parse --show-toplevel exited 128: fatal: not a git "
                      "repository", result.err)

    def test_a_folder_inside_a_checkout_is_refused(self):
        result = run_check(REPO / "results", "--results", str(REPO / "results"), "--pins",
                           str(REPO / PINS))
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out + result.err)
        self.assertIn("check_ties: cannot judge: results is a folder inside the checkout repo",
                      result.err)

    def test_a_results_folder_outside_the_checkout_is_refused(self):
        outside = self.dir / "results"
        shutil.copytree(REPO / "results", outside)
        result = run_check(REPO, "--results", str(outside))
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out + result.err)
        self.assertIn("is outside the checkout repo, so git cannot say which commit wrote its "
                      "files", result.err)

    def test_git_that_cannot_be_run_is_a_refusal(self):
        done = subprocess.run([sys.executable, "-I", str(SCRIPT), "--repo", str(REPO)],
                              capture_output=True, text=True, check=False,
                              env={"PATH": str(self.dir)})
        self.assertEqual(done.returncode, check_ties.EXIT_REFUSED, done.stdout)
        self.assertIn("check_ties: cannot judge: git cannot be run", done.stderr)
        self.assertNotIn("Traceback", done.stderr)

    def test_a_symbolic_link_in_a_measured_path_is_refused(self):
        # Review TD-6: the comparison sees the link, not what it points at.
        (REPO / "src/shared.hpp").symlink_to("../docs/NOTES.md")
        git(REPO, "add", "-A")
        git(REPO, "commit", "-q", "-m", "a link")
        write_json(REPO, "results/census-10302019.json", {"commit": git(REPO, "rev-parse",
                                                                         "HEAD")})
        self.commit_with_proofs("a census at the link")
        result = run_check()
        self.assertIn("census-10302019.json: src/shared.hpp: a symbolic link git tracks in what "
                      "it measures", result.err)
        self.assertNotIn("ok", result.said("results/census-10302019.json"))


class Writer(TieTest):
    """The last commit that wrote a file, on what git answers: each rule shown on git's
    answer itself, since a real clone gives these answers only with merges or grafts."""

    def test_a_writer_where_a_shallow_clone_is_cut_is_not_taken(self):
        writer = git(REPO, "log", "-1", "--format=%H", "--", FILES["roundtrip"])
        self.assertEqual(check_ties.written_at(REPO, REPO / FILES["roundtrip"]), (writer, None))
        with mock.patch.object(check_ties, "shallow_cuts", lambda repo: frozenset({writer})):
            base, why = check_ties.written_at(REPO, REPO / FILES["roundtrip"])
        self.assertIsNone(base)
        self.assertIn(f"may be past this shallow clone's history, which is cut at "
                      f"{writer[:12]}; fetch it whole", why)

    def test_no_writer_for_a_tracked_unchanged_file_is_a_refusal(self):
        real = check_ties.git

        def no_log(repo, *arguments):
            done = real(repo, *arguments)
            if arguments[:1] == ("log",):
                done.stdout = ""
            return done
        with mock.patch.object(check_ties, "git", no_log):
            with self.assertRaisesRegex(check_ties.Refusal, "names no commit that wrote it"):
                check_ties.written_at(REPO, REPO / FILES["roundtrip"])


class Usage(TieTest):
    def test_an_empty_or_missing_results_folder_is_a_usage_error(self):
        (self.dir / "empty").mkdir()
        for folder in (self.dir / "empty", self.dir / "missing"):
            with self.subTest(folder=folder.name):
                result = run_check(REPO, "--results", str(folder))
                self.assertEqual(result.code, check_ties.EXIT_USAGE, result.out + result.err)
                self.assertIn("check_ties: no results files in", result.err)

    def test_an_unreadable_pins_file_is_a_usage_error(self):
        write(self.dir, "pins.json", "{not json")
        for pins in (self.dir / "pins.json", self.dir / "missing.json"):
            with self.subTest(pins=pins.name):
                result = run_check(REPO, "--pins", str(pins))
                self.assertEqual(result.code, check_ties.EXIT_USAGE, result.out + result.err)
                self.assertIn("check_ties: cannot read the pins:", result.err)

    def test_an_input_pins_key_missing_fails(self):
        # Removed since the commit, and missing at the commit and now alike: a run on real data
        # verifies its input against a pin that is not there.
        document = json.loads((REPO / PINS).read_text(encoding="utf-8"))
        del document["slices"]
        write_json(REPO, PINS, document)
        git(REPO, "commit", "-q", "-am", "the slices' pins removed")
        result = run_check()
        self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)
        self.assert_measured_change(result, "census", f"{PINS} (slices)")
        write_json(REPO, "results/census-10302019.json", {"commit": git(REPO, "rev-parse",
                                                                         "HEAD")})
        self.commit_with_proofs("a census with no slices' pins")
        said = run_check().said("results/census-10302019.json")
        self.assertIn(f"what it measures changed since: {PINS} (slices)", said)


CAPACITY = "results/fullday-capacity-12302019.json"
SECOND_DAY = "results/store-size-10302019.json"


class ReadFields(TieTest):
    """The capacity file ties the store-size files and the store estimate through the fields
    their assemblers read of it, compared by value, not through its bytes."""

    def setUp(self):
        super().setUp()
        write_json(REPO, SECOND_DAY, {"commit": CODE[:7], "day": "10302019"})
        self.commit_with_proofs("the second day's store-size file")
        self.base = git(REPO, "rev-parse", "HEAD")

    def move(self, *changes):
        """Commits the capacity file with each (path, value) set, then runs the check."""
        document = json.loads((REPO / CAPACITY).read_text(encoding="utf-8"))
        for path, value in changes:
            here = document
            for key in path[:-1]:
                here = here[key]
            here[path[-1]] = value
        write_json(REPO, CAPACITY, document)
        self.commit_with_proofs("the capacity file measured again")
        return run_check()

    def assert_tied(self, result, *names):
        for name in names:
            self.assertIn("ok, nothing it measures changed since", result.said(name), name)

    def assert_moved(self, result, name, field):
        said = result.said(name)
        self.assertIn(f"what assembled it changed since: {CAPACITY} (", said, name)
        self.assertIn(field, said.split(f"{CAPACITY} (", 1)[1].split(")", 1)[0], name)

    def test_fields_nothing_reads_may_move(self):
        result = self.move((("label",), "measured again"),
                           (("systems", "parquet", "wall_seconds"), {"whole_run": 2}),
                           (("systems", "questdb_class_a", "stored_bytes"), 1))
        self.assertEqual(result.code, check_ties.EXIT_OK, result.err)
        self.assert_tied(result, FILES["store-size"], SECOND_DAY, FILES["store-estimate"],
                         FILES["capacity"])

    def test_each_read_field_that_moves_unties_the_files_that_read_it(self):
        size, estimate = check_ties.STORE_RESULTS_READS, check_ties.STORE_ESTIMATE_READS
        for path in dict.fromkeys(size.fields + estimate.fields):
            with self.subTest(field=".".join(path)):
                result = self.move((path, "moved"))
                git(REPO, "reset", "-q", "--hard", self.base)
                self.assertEqual(result.code, check_ties.EXIT_REFUSED, result.out)
                self.assert_moved(result, FILES["store-size"], ".".join(path))
                if path in estimate.fields:
                    self.assert_moved(result, FILES["store-estimate"], ".".join(path))
                else:
                    self.assert_tied(result, FILES["store-estimate"])
                # The second day's file reads no system: its day is not the capacity file's.
                self.assert_tied(result, SECOND_DAY)

    def test_a_moved_day_unties_every_file_that_compares_it(self):
        result = self.move((("day",), "10302019"))
        for name in (FILES["store-size"], SECOND_DAY, FILES["store-estimate"]):
            self.assert_moved(result, name, "day")

    def test_a_number_of_another_type_is_a_move(self):
        result = self.move((("systems", "questdb", "stored_bytes"), 20000.0))
        self.assert_moved(result, FILES["store-size"], "systems.questdb.stored_bytes")

    def test_the_files_assembled_again_after_a_move_are_tied(self):
        self.move((("systems", "parquet", "stored_bytes"), 3001))
        for name in (FILES["store-size"], FILES["store-estimate"]):
            document = json.loads((REPO / name).read_text(encoding="utf-8"))
            document["assembled_again"] = True
            write_json(REPO, name, document)
        self.commit_with_proofs("assembled again")
        result = run_check()
        self.assertEqual(result.code, check_ties.EXIT_OK, result.err)
        self.assert_tied(result, FILES["store-size"], SECOND_DAY, FILES["store-estimate"])

    def test_a_removed_capacity_file_unties_them(self):
        git(REPO, "rm", "-q", CAPACITY)
        self.commit_with_proofs("the capacity file removed")
        said = run_check().said(FILES["store-size"])
        self.assertIn(f"{CAPACITY} (removed)", said)


class Recording(dict):
    """A probe document that notes each key path its reader takes; iterating a table notes
    "*" under it, a read of all of it."""

    def __init__(self, document, log, path=()):
        super().__init__({key: Recording(value, log, path + (key,))
                          if isinstance(value, dict) else value
                          for key, value in document.items()})
        self.log, self.path = log, path

    def __getitem__(self, key):
        self.log.add(self.path + (key,))
        return super().__getitem__(key)

    def get(self, key, default=None):
        self.log.add(self.path + (key,))
        return super().get(key, default)

    def __contains__(self, key):
        self.log.add(self.path + (key,))
        return super().__contains__(key)

    def every(self):
        self.log.add(self.path + ("*",))

    def __iter__(self):
        self.every()
        return super().__iter__()

    def keys(self):
        self.every()
        return super().keys()

    def values(self):
        self.every()
        return super().values()

    def items(self):
        self.every()
        return super().items()


def probe_capacity(log):
    """A capacity file with every field the committed one has a kind of, and more systems than
    CR-2 compares."""
    return Recording({"measurement": "probe", "label": "probe", "day": "12302019",
                      "host": {"cpu": "probe", "mem_total_bytes": 1},
                      "method": {"guard": {"sample_seconds": 2}}, "export": {"records": 1},
                      "questdb_heap_verdict": {"verdict": "adequate"},
                      "systems": {name: {"variant": f"{name}-v", "stored_bytes": 10 ** 12,
                                         "outcome": "finished", "commit": "0" * 40,
                                         "rows": {"expected": 1}}
                                  for name in ("parquet", "arcticdb", "questdb",
                                               "questdb_class_a")}}, log)


def read_paths(log):
    """The paths read to their end: each path no other read path goes on from."""
    return {path for path in log
            if not any(len(other) > len(path) and other[:len(path)] == path for other in log)}


class ReadsAreWhatTheAssemblersRead(unittest.TestCase):
    """Each assembler's own reading runs on a probe capacity file that notes every key it
    takes: store_results.assemble on the store-size tests' raw folder, store_estimate.judge
    as estimate() calls it. What it reads must be exactly what check_ties.py lists, on the
    capacity file's day and on another, so a field an assembler starts reading, or stops
    reading, fails here."""

    def expected(self, reads, its_day):
        return {reads.select, *reads.fields} if its_day else {reads.select}

    def test_store_results_reads_the_fields_the_store_size_kind_lists(self):
        fixture = store_fixture.StoreResults("test_sizes_ratio_and_verdicts")
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        reads = check_ties.STORE_RESULTS_READS
        for day in ("12302019", "10302019"):
            with self.subTest(day=day):
                log = set()
                _, size = store_fixture.results.assemble(fixture.dir, day, "abc1234", "macOS",
                                                         probe_capacity(log), fixture.build)
                self.assertEqual(read_paths(log), self.expected(reads, day == "12302019"))
                self.assertEqual(check_ties.values_of(size, reads.own), [day])

    def test_store_estimate_reads_the_fields_the_store_estimate_kind_lists(self):
        reads = check_ties.STORE_ESTIMATE_READS
        for day in ("12302019", "10302019"):
            with self.subTest(day=day):
                log = set()
                store_estimate.judge(day, 1000, {"days": {}}, probe_capacity(log))
                self.assertEqual(read_paths(log), self.expected(reads, day == "12302019"))

    def test_the_committed_files_state_their_days_where_the_lists_say(self):
        for name, reads in (("store-size-12302019.json", check_ties.STORE_RESULTS_READS),
                            ("store-size-10302019.json", check_ties.STORE_RESULTS_READS),
                            ("store-estimate.json", check_ties.STORE_ESTIMATE_READS)):
            with self.subTest(name=name):
                document = json.loads((REPO_ROOT / "results" / name).read_text(
                    encoding="utf-8"))
                self.assertTrue(check_ties.values_of(document, reads.own))

    def test_the_capacity_file_ties_by_its_fields_and_never_by_its_bytes(self):
        kinds = {kind.name: kind for kind in check_ties.KINDS}
        self.assertEqual(kinds["store-size"].reads, (check_ties.STORE_RESULTS_READS,))
        self.assertEqual(kinds["store-estimate"].reads, (check_ties.STORE_ESTIMATE_READS,))
        for kind in check_ties.KINDS:
            self.assertNotIn(CAPACITY, [path for path, _ in kind.assembled], kind.name)


class Repository(unittest.TestCase):
    def test_every_committed_results_file_has_a_kind_and_names_a_commit(self):
        for path in sorted(p for p in (REPO_ROOT / "results").rglob("*") if p.is_file()):
            name = path.relative_to(REPO_ROOT / "results").as_posix()
            with self.subTest(name=name):
                self.assertIsNotNone(check_ties.kind_of(name))
                self.assertTrue(check_ties.commits_named(
                    json.loads(path.read_text(encoding="utf-8"))))

    def test_a_disturbance_file_and_a_replaced_comparison_file_have_kinds(self):
        # Group 3: the record of what else ran is its own kind, measuring no code, and a
        # comparison file a later run replaced, kept under compare/replaced/, is a comparison
        # file, so its protocol 1 pin still holds it.
        kind = check_ties.kind_of("disturbances-ede0176b10bb.json")
        self.assertEqual(getattr(kind, "name", None), "disturbances")
        self.assertEqual(getattr(kind, "measured", None), ())
        self.assertEqual(check_ties.kind_of(
            "compare/replaced/Linux-12302019-full-67ae574f5666.json").name, "compare")

    def test_the_table_has_a_reason_for_every_path(self):
        for kind in check_ties.KINDS:
            for path, why in (*kind.measured, *kind.assembled, *kind.excluded, *kind.left_out):
                with self.subTest(kind=kind.name, path=path):
                    self.assertTrue(path and len(why) > 20)
            for reads in kind.reads:
                with self.subTest(kind=kind.name, path=reads.input):
                    self.assertTrue(len(reads.reason) > 20 and reads.fields)

    def test_the_gate_kind_is_the_fuzz_tie_but_the_launcher_and_its_own_assembler(self):
        # Review P1-6: G-3's bound-seed gate ran the fuzz binaries of the fuzz kind's commit,
        # by the runs' own runner, so it measures what they are built from but the launcher,
        # and the script written after the runs that assembled it.
        import check_fuzz
        kind = check_ties.kind_of("fuzz-gate-8616263b7561.json")
        self.assertEqual(getattr(kind, "name", None), "fuzz-gate")
        self.assertEqual(check_ties.pathspecs(kind.measured, kind.excluded),
                         (*(path for path in check_fuzz.TIED_PATHS
                            if path != "scripts/fuzz_g3.py"), *check_fuzz.NOT_TIED))
        self.assertEqual([path for path, _ in kind.assembled], ["scripts/gate_results.py"])
        self.assertEqual(check_ties.kind_of("fuzz-g3-8616263b7561.json").name, "fuzz")

    def test_the_fuzz_kind_is_check_fuzz_s_tie(self):
        import check_fuzz
        fuzz = next(kind for kind in check_ties.KINDS if kind.name == "fuzz")
        self.assertEqual(check_ties.pathspecs(fuzz.measured, fuzz.excluded),
                         (*check_fuzz.TIED_PATHS, *check_fuzz.NOT_TIED))


if __name__ == "__main__":
    unittest.main()
