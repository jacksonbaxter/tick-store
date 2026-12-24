#!/usr/bin/env python3
"""Tests for scripts/proof_shards.py. Run with:

    python3 -I tests/scripts/test_proof_shards.py

A fault the split drops, or a record the joiner should have refused, would leave a hole in the
proof that no job reports. So the split is held to every listed fault, once each, and the joiner
is given each way a shard's record can be wrong, one at a time, beside one that is right.
"""

import contextlib
import copy
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRATCH_ROOT = REPO_ROOT / "build" / "test_proof_shards"
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import proof_shards as shards  # noqa: E402
import prove_checks as prove  # noqa: E402

WORKFLOW = REPO_ROOT / ".github" / "workflows" / "proof.yml"
KEY = "sha256:" + "a" * 64
CLEAN = {"commit": "0123456789ab", "platform": "Linux x86_64", "compiler": "a compiler",
         "ci_run": "1", "shard": "scripts-01"}
LOCAL = {"platform": "Darwin arm64", "ci_run": None, "shard": "macos-01"}

WHOLE = prove.Fault("whole", "py-scripts", "an example", 1, "a line of no one test")
NARROW = prove.Fault("narrow", "py-scripts", "an example", 1,
                     "FAIL: test_every_listed_fault_is_in_one_shard (__main__.Split")
CONTROL = prove.Fault("control", "py-scripts", "an example", 0, "", control=True)
FAULTS = (WHOLE, NARROW, CONTROL)
FINGERPRINTS = {fault.id: f"print-{fault.id}" for fault in FAULTS}


class Split(unittest.TestCase):
    def test_every_listed_fault_is_in_one_shard(self):
        placed = [fault for ids in shards.split(shards.chosen_faults(None)).values()
                  for fault in ids]
        self.assertEqual(sorted(placed), sorted({fault.id for fault in prove.FAULTS}
                                                - set(prove.LEFT_FOR_LAST)))

    def test_only_what_is_left_for_last_is_left_out(self):
        # Written out here, apart from the prover's list, so a fault added to it fails a test.
        self.assertEqual(prove.LEFT_FOR_LAST, ("ties-measured-code-changed",))
        self.assertEqual(shards.split(shards.chosen_faults("ties-measured-code-changed")),
                         {"linux-01": ["ties-measured-code-changed"]})

    def test_the_split_is_the_same_each_time_and_for_a_list_in_any_order(self):
        faults = shards.chosen_faults(None)
        first = shards.split(faults)
        self.assertEqual(shards.split(faults), first)
        self.assertEqual({name: sorted(ids) for name, ids in shards.split(faults[::-1]).items()},
                         {name: sorted(ids) for name, ids in first.items()})

    def test_an_arm64_fault_goes_to_macos_and_no_other_does(self):
        # Every patch to a source only arm64 compiles, found here by the patches' own headers.
        arm64 = {patch.stem for patch in prove.FAULTS_DIR.glob("*.patch")
                 if re.search(r"^diff --git a/src/\S*(neon|armv8)", patch.read_text(), re.M)}
        self.assertEqual(len(arm64), 6)
        placed = {fault for name, ids in shards.split(shards.chosen_faults(None)).items()
                  if name.startswith("macos") for fault in ids}
        self.assertEqual(placed, arm64)

    def test_no_shard_is_much_longer_than_the_longest_fault_needs(self):
        by_id = {fault.id: fault for fault in prove.FAULTS}
        split = shards.split(shards.chosen_faults(None))
        longest = max(shards.seconds_of(fault) + sum(shards.setups_of(fault).values())
                      for fault in by_id.values())
        for name, ids in split.items():
            (shard,) = shards.fill([by_id[fault] for fault in ids], 1)
            self.assertLessEqual(shard["seconds"], max(longest, shards.SHARD_SECONDS), name)
        self.assertLessEqual(sum(shards.MOST_SHARDS.values()), 20)
        self.assertLessEqual(shards.MOST_SHARDS["macos"], 5)

    def test_each_parts_shards_are_the_same_planned_alone_or_together(self):
        together = shards.split(shards.chosen_faults(None))
        apart = {part: shards.split(shards.chosen_faults(None, part)) for part in shards.RUNNERS}
        for part, alone in apart.items():
            self.assertTrue(alone and all(name.startswith(part) for name in alone), part)
        self.assertEqual({**apart["linux"], **apart["scripts"], **apart["macos"]}, together)

    def test_each_part_holds_its_own_steps(self):
        by_id = {fault.id: fault for fault in prove.FAULTS}
        for name, ids in shards.split(shards.chosen_faults(None)).items():
            steps = {by_id[fault].check for fault in ids}
            self.assertEqual("py-scripts" in steps, name.startswith("scripts"), name)

    def test_a_plan_with_no_shard_is_an_error(self):
        with self.assertRaisesRegex(SystemExit, "none of these faults is in part linux"):
            shards.main(["plan", "--only", "crc32c-armv8-last-byte", "--part", "linux"])

    def test_an_unknown_fault_is_refused(self):
        with self.assertRaisesRegex(SystemExit, "unknown faults: .'no-such-fault'"):
            shards.chosen_faults("no-such-fault")


NARROW_FILE = "tests/scripts/test_proof_shards.py"


def entry_of(fault, **changes):
    entry = {"fault_id": fault.id, "check": fault.check, "what": fault.what, "kind": "mutation",
             "fingerprint": FINGERPRINTS[fault.id], "test_jobs": None, "in_clean_log": False,
             "expected_exit": fault.expected_exit, "expected_string": fault.expected_string,
             "narrowed_to": NARROW_FILE if fault is NARROW else None,
             "arguments": ["--py-files", NARROW_FILE] if fault is NARROW else [*fault.arguments],
             "fault_arguments": [], "whole_step": fault in (WHOLE, CONTROL),
             "actual_exit": fault.expected_exit, "matched_string": fault.expected_string or None,
             "baseline_passed": True, "verdict": "UNDETECTED" if fault.control else "PROVEN",
             **({"control": True} if fault.control else {}), **CLEAN}
    entry.update(changes)
    return {name: value for name, value in entry.items() if value != "dropped"}


def record_of(*entries, **changes):
    document = {"schema": prove.SCHEMA, "content_key": KEY,
                "whole_step_clean": [{"check": "py-scripts", "passed": True, **CLEAN}],
                "faults": list(entries)}
    document.update(changes)
    return document


def at_head(commit):
    """prove_checks.changed_beside_the_record, whose own tests are test_prove_checks.py's."""
    return "" if commit == CLEAN["commit"] else "changed since: faults/one.patch"


class Join(unittest.TestCase):
    def setUp(self):
        patch = unittest.mock.patch.object(prove, "changed_beside_the_record", at_head)
        patch.start()
        self.addCleanup(patch.stop)

    def join(self, *documents):
        return shards.join([(f"{index}.json", document) for index, document in
                            enumerate(documents)], FAULTS, KEY, FINGERPRINTS)

    def whole_on_macos(self):
        return unittest.mock.patch.object(
            shards, "part_of", lambda fault: "macos" if fault is WHOLE else "scripts")

    def assert_refused(self, said, *documents):
        _, _, problems = self.join(*documents)
        self.assertTrue(any(said in problem for problem in problems), problems)

    def test_shards_that_prove_every_fault_are_joined(self):
        whole = entry_of(WHOLE, **dict(LOCAL, ci_run="2"))
        with self.whole_on_macos():
            entries, clean, problems = self.join(record_of(entry_of(NARROW), entry_of(CONTROL)),
                                                 record_of(whole, whole_step_clean=[]))
        self.assertEqual(problems, [])
        self.assertEqual(set(entries), {"whole", "narrow", "control"})
        # Each keeps where it was made.
        self.assertEqual(entries["whole"], whole)
        self.assertEqual(entries["narrow"]["ci_run"], "1")
        self.assertEqual(clean, [{"check": "py-scripts", "passed": True, **CLEAN}])

    def test_parts_run_apart_at_one_commit_are_joined(self):
        # Three runs, as in a staged proof: each has its own run id, or none on a local Mac.
        parts = {"whole": "macos", "narrow": "scripts", "control": "linux"}
        made = {"whole": LOCAL, "narrow": {"ci_run": "3"},
                "control": {"ci_run": "2", "shard": "linux-01"}}
        clean = {"check": "py-scripts", "passed": True, **CLEAN, "ci_run": "3"}
        with unittest.mock.patch.object(shards, "part_of", lambda fault: parts[fault.id]):
            entries, _, problems = self.join(*(
                record_of(entry_of(fault, **made[fault.id]),
                          whole_step_clean=[clean] if fault is NARROW else [])
                for fault in FAULTS))
        self.assertEqual((problems, sorted(entries)), ([], ["control", "narrow", "whole"]))

    def test_another_content_key_is_refused(self):
        self.assert_refused("made at content key", record_of(
            *map(entry_of, FAULTS), content_key="sha256:" + "b" * 64))

    def test_a_shard_run_outside_ci_is_joined_only_at_this_key_and_these_fingerprints(self):
        ci = record_of(entry_of(NARROW), entry_of(CONTROL))
        local = record_of(entry_of(WHOLE, **LOCAL), whole_step_clean=[])
        with self.whole_on_macos():
            entries, _, problems = self.join(ci, local)
            self.assertEqual(problems, [])
            self.assertEqual((entries["whole"]["ci_run"], entries["narrow"]["ci_run"]),
                             (None, "1"))
            self.assert_refused("made at content key", ci, dict(local, content_key="sha256:0"))
            self.assert_refused("whole: its fingerprint is 'old'", ci, record_of(
                entry_of(WHOLE, **LOCAL, fingerprint="old"), whole_step_clean=[]))

    def test_an_entry_of_another_shard_or_platform_than_its_faults_is_refused(self):
        rest = (entry_of(NARROW), entry_of(CONTROL))
        self.assert_refused("whole: it was made in shard 'scripts-02', not in 'scripts-01'",
                            record_of(entry_of(WHOLE, shard="scripts-02"), *rest))
        self.assert_refused("whole: it was made on 'Darwin arm64', not on 'Linux x86_64'",
                            record_of(entry_of(WHOLE, platform="Darwin arm64"), *rest))
        with self.whole_on_macos():
            self.assert_refused("whole: it was made on 'Linux x86_64', not on 'Darwin arm64'",
                                record_of(entry_of(WHOLE, shard="macos-01"), *rest))

    def test_a_ci_run_that_is_no_run_id_is_refused(self):
        for run in ("", " ", "0", "latest", 7, False):
            with self.subTest(run=run):
                self.assert_refused("whole: its ci_run is", record_of(
                    entry_of(WHOLE, ci_run=run), entry_of(NARROW), entry_of(CONTROL)))

    def test_entries_of_different_commits_are_refused(self):
        # The faults, the prover and the pages, which the whole step reads, are outside the key.
        other = dict(CLEAN, commit="ba9876543210")
        clean = [{"check": "py-scripts", "passed": True, **place} for place in (CLEAN, other)]
        self.assert_refused("entries made at commit ba9876543210, not HEAD's: changed since: "
                            "faults/one.patch",
                            record_of(
            entry_of(WHOLE), entry_of(NARROW, **other), entry_of(CONTROL),
            whole_step_clean=clean))

    def test_entries_all_of_another_commit_than_head_are_refused(self):
        # They agree with one another, and the content key is HEAD's.
        other = dict(CLEAN, commit="ba9876543210")
        self.assert_refused("entries made at commit ba9876543210, not HEAD's: changed since: "
                            "faults/one.patch",
                            record_of(*(entry_of(fault, **other) for fault in FAULTS),
                                      whole_step_clean=[{"check": "py-scripts", "passed": True,
                                                         **other}]))

    def test_an_entry_that_hides_what_it_ran_is_refused(self):
        for fault, field, value in ((NARROW, "whole_step", True), (NARROW, "arguments", []),
                                    (WHOLE, "whole_step", False), (WHOLE, "whole_step", "dropped"),
                                    (WHOLE, "arguments", ["--test-regex", "One"]),
                                    (WHOLE, "fault_arguments", ["--test-regex", "None"])):
            with self.subTest(fault=fault.id, field=field, value=value):
                self.assert_refused(f"{fault.id}: its {field} is", record_of(*(
                    entry_of(one, **({field: value} if one is fault else {})) for one in FAULTS)))

    def test_another_schema_is_refused(self):
        self.assert_refused("not a record of the schema", record_of(
            *map(entry_of, FAULTS), schema="tick-store-check-proofs-2"))

    def test_a_stale_fingerprint_is_refused(self):
        self.assert_refused("whole: its fingerprint is 'old'", record_of(
            entry_of(WHOLE, fingerprint="old"), entry_of(NARROW), entry_of(CONTROL)))

    def test_a_fault_in_two_records_is_refused(self):
        self.assert_refused("whole is in more than one place", record_of(*map(entry_of, FAULTS)),
                            record_of(entry_of(WHOLE)))

    def test_a_missing_fault_is_refused(self):
        self.assert_refused("1 faults have no entry: whole",
                            record_of(entry_of(NARROW), entry_of(CONTROL)))

    def test_a_fault_not_asked_for_is_refused(self):
        self.assert_refused("'gone' is not a fault asked for", record_of(
            *map(entry_of, FAULTS), entry_of(WHOLE, fault_id="gone")))

    def test_an_unproven_fault_is_refused_whatever_its_verdict_says(self):
        for change in ({"verdict": "UNDETECTED"}, {"verdict": "WRONG REASON: x"},
                       {"baseline_passed": False}, {"actual_exit": 0}, {"matched_string": None},
                       {"in_clean_log": True}, {"in_clean_log": None}, {"in_clean_log": "dropped"},
                       {"control": True, "verdict": "UNDETECTED"}):
            with self.subTest(change=change):
                self.assert_refused("whole: not proven", record_of(
                    entry_of(WHOLE, **change), entry_of(NARROW), entry_of(CONTROL)))
        self.assert_refused("control: not proven", record_of(
            entry_of(WHOLE), entry_of(NARROW), entry_of(CONTROL, verdict="CONTROL FAILED")))

    def test_an_entry_that_expected_something_else_is_refused(self):
        for field, value in (("expected_string", "a"), ("expected_exit", 2), ("check", "hygiene"),
                             ("what", "another fault"), ("kind", "patch")):
            with self.subTest(field=field):
                self.assert_refused(f"whole: its {field} is", record_of(
                    entry_of(WHOLE, **{field: value}), entry_of(NARROW), entry_of(CONTROL)))

    def test_an_entry_that_does_not_say_where_it_was_made_is_refused(self):
        for field in CLEAN:
            with self.subTest(field=field):
                self.assert_refused("whole: it does not say at what commit", record_of(
                    entry_of(WHOLE, **{field: "dropped"}), entry_of(NARROW), entry_of(CONTROL)))

    def test_a_narrowed_fault_needs_the_whole_steps_clean_run_in_its_shard(self):
        said = "narrow: it was narrowed, and its record has no clean run of the whole step"
        run = {"check": "py-scripts", "passed": True, **CLEAN}
        for clean in ([], [dict(run, passed=False)], [dict(run, shard="scripts-02")],
                      [dict(run, ci_run="2")], [dict(run, check="hygiene")],
                      [dict(run, commit="ba9876543210")]):
            with self.subTest(clean=clean):
                self.assert_refused(said, record_of(*map(entry_of, FAULTS),
                                                    whole_step_clean=clean))

    def test_a_fault_narrowed_to_another_file_or_silently_is_refused(self):
        self.assert_refused("narrow: it was narrowed to 'tests/x.py'", record_of(
            entry_of(WHOLE), entry_of(NARROW, narrowed_to="tests/x.py"), entry_of(CONTROL)))
        self.assert_refused("whole: it was narrowed to", record_of(
            entry_of(WHOLE, narrowed_to="tests/x.py"), entry_of(NARROW), entry_of(CONTROL)))
        self.assert_refused("narrow: it was narrowed to None, not to", record_of(
            entry_of(WHOLE), entry_of(NARROW, narrowed_to=None), entry_of(CONTROL)))
        self.assert_refused("narrow: it does not say whether it ran the whole step", record_of(
            entry_of(WHOLE), entry_of(NARROW, narrowed_to="dropped"), entry_of(CONTROL)))


class JoinFiles(unittest.TestCase):
    """The joiner as the workflow runs it: exit code, and what is written."""

    def setUp(self):
        SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
        self.root = Path(tempfile.mkdtemp(dir=SCRATCH_ROOT))
        self.addCleanup(shutil.rmtree, self.root)
        self.output = self.root / "check-proofs.json"
        self.changed, self.last = {}, None
        for patch in (unittest.mock.patch.multiple(
                          prove, FAULTS=FAULTS, OUTPUT=self.output, LEFT_FOR_LAST=("whole",),
                          content_key=lambda: KEY, source_commit=lambda: "0123456789ab"),
                      unittest.mock.patch.object(shards, "run_prover", self.run_prover),
                      unittest.mock.patch.object(prove, "changed_beside_the_record",
                                                 lambda commit: self.changed.get(commit, ""))):
            patch.start()
            self.addCleanup(patch.stop)

    def run_prover(self, *arguments, **options):
        """The prover as a program: its fingerprints, or its proof of the last fault."""
        if arguments == ("--fingerprints",):
            return subprocess.CompletedProcess([], 0, json.dumps(FINGERPRINTS), "")
        self.assertEqual((arguments[0], arguments[2:]), ("--record", ("--only", "whole")))
        self.assertFalse(Path(arguments[1]).exists())
        Path(arguments[1]).write_text(json.dumps(self.last), encoding="utf-8")
        proven = all(entry["verdict"] == "PROVEN" for entry in self.last["faults"])
        return subprocess.CompletedProcess([], 0 if proven else 1, "", "")

    def said_by(self, function, *arguments):
        self.said = io.StringIO()
        with contextlib.redirect_stderr(self.said), contextlib.redirect_stdout(self.said):
            return function(*arguments)

    def join(self, *documents, only=None, output=None, part=None):
        paths = []
        for index, document in enumerate(documents):
            paths.append(self.root / f"{index}.json")
            paths[-1].write_text(json.dumps(document), encoding="utf-8")
        self.said = io.StringIO()
        with contextlib.redirect_stderr(self.said), contextlib.redirect_stdout(self.said):
            return shards.join_files(paths, output or self.output, only, part)

    def test_a_refusal_exits_1_and_writes_nothing(self):
        self.assertEqual(self.join(record_of(entry_of(CONTROL))), 1)
        self.assertIn("1 faults have no entry: narrow", self.said.getvalue())
        self.assertFalse(self.output.exists())

    def test_the_last_fault_is_named_until_a_second_join_adds_it(self):
        self.assertEqual(self.join(record_of(entry_of(NARROW), entry_of(CONTROL))), 0)
        joined = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(joined["left_for_last"], ["whole"])
        self.assertIn("1 of these 2 runs did not run the whole step", joined["statement"])
        # Proven at a later commit, which holds the joined record, and in no shard.
        self.last = record_of(entry_of(WHOLE, ci_run="2", commit="ba9876543210", shard=None),
                              whole_step_clean=[])
        before = self.output.read_bytes()
        scratch = self.root / "last.json"
        scratch.write_text("a stale one", encoding="utf-8")
        self.changed = {CLEAN["commit"]: "changed since: faults/narrow.patch"}
        self.assertEqual(self.said_by(shards.prove_last, scratch), 1)
        self.assertIn("not HEAD's: changed since: faults/narrow.patch", self.said.getvalue())
        self.assertEqual(self.output.read_bytes(), before)
        self.changed = {}
        self.assertEqual(self.said_by(shards.prove_last, scratch), 0, self.said.getvalue())
        joined = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual([entry["ci_run"] for entry in joined["faults"]], ["2", "1", "1"])
        self.assertEqual(joined["left_for_last"], [])

    def test_a_fault_changed_after_the_join_stops_the_last_step(self):
        self.assertEqual(self.join(record_of(entry_of(NARROW), entry_of(CONTROL))), 0)
        before = self.output.read_bytes()
        self.last = record_of(entry_of(WHOLE, shard=None), whole_step_clean=[])
        with unittest.mock.patch.dict(FINGERPRINTS, narrow="another"):
            self.assertEqual(self.said_by(shards.prove_last, self.root / "last.json"), 1)
        self.assertIn("narrow: its fingerprint is 'print-narrow'", self.said.getvalue())
        self.assertEqual(self.output.read_bytes(), before)

    def test_an_unproven_last_fault_is_not_joined(self):
        self.assertEqual(self.join(record_of(entry_of(NARROW), entry_of(CONTROL))), 0)
        before = self.output.read_bytes()
        self.last = record_of(entry_of(WHOLE, verdict="UNDETECTED"), whole_step_clean=[])
        self.assertEqual(self.said_by(shards.prove_last, self.root / "last.json"), 1)
        self.assertEqual(self.output.read_bytes(), before)

    def test_the_committed_record_is_checked_as_the_whole_proof(self):
        whole = record_of(*(entry_of(fault) for fault in FAULTS))
        self.assertEqual(self.join(whole), 0, self.said.getvalue())
        document = json.loads(self.output.read_text(encoding="utf-8"))

        def check(**changes):
            self.output.write_text(json.dumps({**document, **changes}), encoding="utf-8")
            return self.said_by(shards.check_committed)
        self.assertEqual(check(), 0, self.said.getvalue())
        self.assertIn("holds all 3 listed", self.said.getvalue())
        self.assertEqual(check(statement="Every fault ran its whole step."), 1)
        self.assertIn("is not what its entries make", self.said.getvalue())
        self.assertEqual(check(faults=document["faults"][1:]), 1)
        self.assertIn("1 faults have no entry: whole", self.said.getvalue())
        self.changed = {CLEAN["commit"]: "changed since: README.md, outside the paragraph"}
        self.assertEqual(check(), 1)
        self.assertIn("changed since: README.md", self.said.getvalue())

    def test_some_faults_alone_never_become_the_committed_record(self):
        document = record_of(entry_of(NARROW))
        with self.assertRaisesRegex(SystemExit, "some faults alone are not the proof"):
            self.join(document, only="narrow")
        self.assertEqual(self.join(document, only="narrow", output=self.root / "some.json"), 0)


    def test_one_parts_faults_are_joined_apart_and_then_with_the_rest(self):
        ci = record_of(entry_of(CONTROL), whole_step_clean=[])
        local = record_of(entry_of(NARROW, **LOCAL), whole_step_clean=[
            {"check": "py-scripts", "passed": True, **CLEAN, **LOCAL}])
        with unittest.mock.patch.object(shards, "part_of", lambda fault: "macos" if fault is NARROW
                                        else "scripts"):
            with self.assertRaisesRegex(SystemExit, "some faults alone are not the proof"):
                self.join(ci, part="scripts")
            some = self.root / "scripts.json"
            self.assertEqual(self.join(ci, part="scripts", output=some), 0, self.said.getvalue())
            self.assertEqual(self.join(ci), 1)
            scripts = json.loads(some.read_text(encoding="utf-8"))
            self.assertEqual(self.join(scripts, local), 0, self.said.getvalue())
        joined = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual([entry["fault_id"] for entry in joined["faults"]], ["narrow", "control"])


class Workflow(unittest.TestCase):
    """The workflow file read as text, since the standard library has no YAML parser."""

    TEXT = WORKFLOW.read_text(encoding="utf-8")

    def test_it_starts_only_by_hand_with_no_secret_and_read_only(self):
        head = self.TEXT[self.TEXT.index("\non:\n"):self.TEXT.index("\njobs:\n")]
        triggers = head[len("\non:\n"):head.index("\npermissions:")]
        self.assertEqual(re.findall(r"^  (\w+):", triggers, re.M), ["workflow_dispatch"])
        self.assertIn("\npermissions:\n  contents: read\n\n", head)
        self.assertEqual(self.TEXT.count("permissions:"), 1)
        self.assertNotIn("secrets", self.TEXT)

    def test_a_run_of_one_part_does_not_wait_for_another_parts(self):
        self.assertIn("  group: proof-${{ github.ref }}-${{ inputs.part }}\n", self.TEXT)

    def test_its_jobs_stay_within_the_limits(self):
        self.assertIn("max-parallel: 20\n", self.TEXT)
        limits = [int(minutes) for minutes in re.findall(r"timeout-minutes: (\d+)", self.TEXT)]
        self.assertLessEqual(max(limits), 330)
        # The same step has taken 1.7 times as long on one hosted runner as on another.
        by_id = {fault.id: fault for fault in prove.FAULTS}
        for name, ids in shards.split(shards.chosen_faults(None)).items():
            (shard,) = shards.fill([by_id[fault] for fault in ids], 1)
            self.assertLessEqual(2 * shard["seconds"], 60 * max(limits), name)
        self.assertEqual(self.TEXT.count("runs-on:"), self.TEXT.count("timeout-minutes:"))


if __name__ == "__main__":
    unittest.main()
