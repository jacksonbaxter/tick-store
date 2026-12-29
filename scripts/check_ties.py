#!/usr/bin/env python3
"""Tie every results file to the code it was measured at. Exits 1 and names every file whose
measured code changed since its commit.

    python3 -I scripts/check_ties.py [--repo DIR] [--results DIR] [--pins FILE] [--table]

A figure holds for the code it was measured at and no later. Every file under results/, whatever
its name, is examined: one that is no kind in KINDS and is not in NOT_RESULTS is refused, so a
new kind of results file, a CSV or a compressed file included, must be given its paths here.
Every results file names the commit it was measured at: each value of a key `commit` or
`source_commit`, anywhere in the file, is one. KINDS below says, for each kind of file, by its
name, what was built and run when its figure was taken, each path with its reason, and what was
deliberately left out, with its reason. For each file and each commit it names, this compares
git's tree content:

  - its MEASURED paths, what was built and run when the figure was taken, between that commit
    and the working tree: HEAD and anything not yet committed, new files included, as
    check_fuzz.py ties G-3's file, whose tie this shares (its TIED_PATHS are the fuzz kind's);
  - its ASSEMBLED paths, what turned the run's raw output into the file afterwards, between
    the last commit that wrote the file and the tree: an assembler may run after the commit
    the file names, as scripts/diag_summary.py, which did not exist at the freeze commit, does
    for the diagnostic runs made there;
  - the committed results it copies figures from, READS, between the same two: not their
    bytes but the fields its assembler reads of them, each a JSON path written out below
    beside the assembler's lines, compared by value. A reassembly that reads the same values
    writes the same bytes, which cannot be committed again, so a tie on the input's bytes
    could never be met once the input changed in a field nothing reads. A file reads the
    fields past the selecting one only where the input's selecting value is the file's own,
    as a store-size file reads the capacity file's systems only on the capacity file's day;
  - the input pins of scripts/data_pins.json, its `days` and `slices`, which every run on real
    data verifies its input against, member by member, so the exemption pins beside them, which
    change nothing that runs, do not count.

The fault proof record, results/check-proofs.json, is kept by content, not by a commit: it is
the same only if it is of prove_checks.py's schema and its content_key equals the key that
script's own function computes from HEAD's tree, and no keyed path differs from what HEAD holds
or is new; otherwise it differs, and the line says which: a record of another schema, no key,
another key, or the uncommitted paths. Its source_commit is still a commit it names, held as
every other, but no longer decides whether it is the same: a new id for the same tree would.

What the assembled comparison cannot show. It compares the assembled paths with the last commit
that wrote the file, so any later commit of the file, by hand or not, a reformat, one field
edited or a merge resolution, resets the comparison: it trusts that whoever last committed the
file assembled it from that commit's tree, and it does not show that the file's bytes are what
the assembler wrote. A file that differs from its committed blob, or is not committed, is not
judged against what assembled it: "commit it first", EXIT_UNJUDGED, a skip under
scripts/check.sh and a failure under --no-skips. CI only ever sees committed files.

It refuses, exit 1, a file whose measured or assembled paths differ, naming the file, the
commit and the paths; a file that names no commit, or a value that is not a commit; a file of no
kind in KINDS; a commit this clone does not hold although it is not shallow, one made up or
rebased away and gone; a commit that is not in HEAD's history, on another branch or rebased away
but still held here, which CI's fresh clone would not hold; and a symbolic link that git tracks
inside a compared path, whose target's content the comparison does not see. A git command that
fails is a refusal that names the command and what git said, never "nothing changed": an object
missing from a corrupt or partial clone, a .git git cannot read, a --repo that is a folder inside
a checkout and not its top, a --results folder outside the checkout, and git that cannot be run.

What it does not see: a new file inside a compared path that this checkout's own ignore rules
hide, .git/info/exclude or a global excludes file (CI has neither, and the repository's
.gitignore patterns match nothing a measured path builds); and the working tree is what it
compares, so locally it judges what would be built now, not what is committed, which CI's clean
checkout makes the same.

A file that an existing pin declares is reported as pinned, with its commit and how many of
its measured paths changed since, and is not judged: each validator's own key in the pins file,
and only the exact paths under results/ that PIN_NAMES below lets be pinned under that key, each
known by the SHA-256 of its bytes, never by anything the file says of itself; a line in the pins
file under one of those keys for any other name is refused, so a line added there exempts no
new file. The comparison validator's key may pin no file: the freeze replaced every protocol 1
comparison file, so any line under it is refused. A comparison file replaced by a later measurement and kept, unchanged, for the
record is pinned under REPLACED_PINS, the key render_results.py reads it by, only if it lives in
compare/replaced/, REPLACED_KEPT below names its exact path and the SHA-256 of its bytes, frozen
for good, and the pins file gives its name the same SHA-256; a line under that key for any other
name is refused too. This script
adds no other pin and no exemption: once the validators' pins are removed, it judges those
files with no change here.

Commit ids written before the rewrite. I rewrote this repository's history in December 2026, so
an id a results file, a pin or the code wrote before then names a commit of the earlier history,
which a clone of this one does not hold, and every id already written stays as written. So every
id here goes to git through scripts/commit_ids.py: it resolves where it names a commit in HEAD's
history, or is a form of exactly one row of scripts/commit_ids.csv whose commit is in HEAD's
history and has the row's tree, and the comparisons use the commit it resolves to; anything else
is refused as a missing commit was before, a commit that is merely an object in this clone's
store included. Messages name each id as the file carries it.

The same step holds the map and every place an id must resolve. The map is well formed (its
header, three columns, the hex lengths, sorted, no id twice); each row's commit is in HEAD's
history and has the row's tree; no row's id is a form of a commit of HEAD's history, which the
row would send elsewhere (in a shallow clone, of the history it holds); each row's id stands as a
whole hex word in a tracked file other than the map, so the list cannot grow by itself; and no
cited form is a form of two rows, neither a hex word in a tracked text file nor a row's own id.
An id must resolve, in HEAD's history or
through exactly one row, as every value of a commit key anywhere in a results file; as the id in
the name of a results file whose kind names its files by their commit, NAME_CARRIES_COMMIT; as
the id in the name of every file a line of the pins file pins (REPLACED_KEPT and PIN_NAMES are
this script's text, which the next rule holds); and as every hex word of 7 to 40 characters that holds a letter and a digit and does not
follow 0x in the tracked text files under STRICT_FOLDERS, but *.md files, the map and a patch's
index lines. A word there that is no id is listed in NOT_IDS with its reason, and an entry no
scanned file but this one holds is refused. An id written in digits alone, or a word in prose,
cannot be told from a number or a word in a clone of this history, so those are held by their
rows only. Nor does the scan hold, in those folders, an id glued to a letter g to z or to an
upper-case letter before or after it, which is then no whole hex word; an id in upper case; an
id of the letters a to f alone; a run of more than 40 hex characters; or an id in a tracked
file's name, since it reads the files' text and not their names. Those too are held by their
rows only. In a shallow clone, a row or a word whose commit the
clone lacks is not judged. A checkout with no map at all, where any id is refused, says so in a
line of its own.

Where git has no history to compare with, a tree exported with git archive as a sync to the
Linux host makes, with no .git of its own and in no checkout that tracks it, it judges no file's
code and says "not judged: no history here", and exits EXIT_UNJUDGED, which scripts/check.sh
reports as a skip, a failure under --no-skips. So does a file whose commit a shallow clone
lacks, or whose writer is the commit a shallow clone is cut at. A full clone that lacks it
refuses the file.

Exit 0 if every file's measured code is unchanged or the file is pinned, 1 if any file is
refused, 2 on a usage error, 3 if nothing was refused but some file could not be judged for
want of history, or is not committed as it is.

Standard library only. tests/scripts/test_check_ties.py shows each rule failing on a small git
repository of its own.
"""

import argparse
import fnmatch
import functools
import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import check_compare  # noqa: E402
import check_fuzz  # noqa: E402
import commit_ids  # noqa: E402
import prove_checks  # noqa: E402

DEFAULT_RESULTS = REPO_ROOT / "results"
DEFAULT_PINS = REPO_ROOT / "scripts" / "data_pins.json"

EXIT_OK = 0
EXIT_REFUSED = 1
EXIT_USAGE = 2
# Nothing was refused, but some file's code could not be compared for want of git history.
EXIT_UNJUDGED = check_fuzz.EXIT_UNJUDGED

COMMIT_KEYS = ("commit", "source_commit")
COMMIT = re.compile(r"[0-9a-f]{7,40}")
NO_HISTORY = "not judged: no history here"
COMMIT_IT_FIRST = "commit it first"


@dataclass(frozen=True)
class Reads:
    """A committed results file an assembler copies figures from, and what it reads of it, each
    a JSON path: `select`, the field every assembly reads to decide whether it reads more;
    `own`, where the assembled file states the value that decides it ("*" for every item of a
    list); and `fields`, the fields read where the input's `select` value is one of the file's
    own. A path that names a table or a list stands for all of it."""
    input: str
    reason: str
    select: tuple
    own: tuple
    fields: tuple


@dataclass(frozen=True)
class Kind:
    """One kind of results file: the files, by pattern relative to results/; the paths that
    were built and run when its figure was taken, compared with the commit it names, and those
    that assembled it, compared with the last commit that wrote it, as (pathspec, reason); the
    committed results it copies figures from, as Reads, compared by the fields read with that
    same commit; the data_pins.json members its runs read; what is excluded from the paths,
    and what is left out of them, as (path, reason); and the pins file's key that may declare
    one. A kind kept by content names the function that gives the content key of a checkout's
    HEAD and the schema its files hold that key in: its files are judged by the key, and its
    measured paths, less the excluded, against HEAD for what is not committed."""
    name: str
    files: tuple
    measured: tuple
    assembled: tuple = ()
    pin_members: tuple = ()
    excluded: tuple = ()
    left_out: tuple = ()
    pin: str = None
    reads: tuple = ()
    content_key: object = None
    schema: str = None


PINS_FILE = "scripts/data_pins.json"

# What may sit under results/ and is not a results file, by pattern relative to results/, with
# its reason. Every other file there must be a results file of a kind below. None today.
NOT_RESULTS = ()

# The pins each validator keeps in the pins file, by key, and the exact paths under results/
# that each may pin, fixed here: a line added to the pins file under one of these keys for any
# other name exempts nothing and is refused. check_compare.py still takes a file that states no
# protocol by a line under its key, its name and SHA-256 together, and the freeze replaced every
# such file, so that key may pin none: any line there is refused. The protocol 1 Linux day kept
# for the record is held by REPLACED_KEPT below, at its exact path and SHA-256.
PIN_NAMES = {
    check_compare.PROTOCOL_1_FILES: (),
}
# A comparison file replaced by a later measurement and kept, unchanged, for the record: its
# exact path under results/, which must be in REPLACED_FOLDER, and the SHA-256 of its bytes,
# frozen for good. The pins file names it under REPLACED_PINS, the key render_results.py reads
# it by (render_results.REPLACED_PINS, by name, as it looks it up), with the same SHA-256. The
# freeze's rerun replaced the Linux full day measured at 67ae574; the results commit moved it
# into the folder and pinned it there.
REPLACED_PINS = "replaced_comparison_files"
REPLACED_FOLDER = "compare/replaced"
REPLACED_KEPT = (("compare/replaced/Linux-12302019-full-67ae574f5666.json",
                  "e8d447073c29d83c2341357df8ca01fa9afaa50d4f235590d5506e0d10a41a25"),)
SHA256 = re.compile(r"[0-9a-f]{64}")

# The kinds whose files are named by the commit they were measured at, its first twelve hex
# digits before .json; the id in such a name must resolve as the file's own commit does.
NAME_CARRIES_COMMIT = ("bench", "compare", "diag", "disturbances", "fuzz", "fuzz-gate")
NAME_ID = re.compile(r"-([0-9a-f]{7,40})\.json$")

# Where an id in a tracked text file must resolve: code, configuration, test fixtures and fault
# patches, by folder, but *.md files, the map and a patch's index lines, which hold blob ids.
STRICT_FOLDERS = ("scripts/", "tests/", "faults/", ".github/", "compare/", "fuzz/", "bench/",
                  "src/", "include/", "cmake/")
HEX_WORD = re.compile(r"(?<![0-9A-Za-z])[0-9a-f]{7,40}(?![0-9A-Za-z])")
# Every hex word of 7 to 40 characters with a letter and a digit in those files that is no
# commit id of this repository, with what it is. An entry no scanned file but this one holds is
# refused, so the list cannot outlive its words.
NOT_IDS = (
    ("0123456789ab", "a made-up commit, or its first twelve digits, in the script tests' "
                     "fixtures"),
    ("0123456789abcdef", "a made-up commit in a unit test's provenance fixture"),
    ("0123456789abcdef0123", "a made-up commit in a unit test's provenance fixture"),
    ("0123456789abcdef0123456789abcdef01234567", "a made-up full commit in the script tests' "
                                                 "fixtures"),
    ("15149303b", "a byte count, 15149303 bytes, in a fixture's libFuzzer log line"),
    ("1882fc1", "a blob id on an index line of the patch that "
                "faults/prover-patch-stale.patch carries inside it"),
    ("192ef10025eb2c4cdd392bc502f0c852196baa48", "the benchmark library's commit, pinned by its "
                                                 "source archive's address in "
                                                 "cmake/Dependencies.cmake"),
    ("30e9ce6ef5dcdc60f9270e1ca03c0966eaaf71d0", "the histogram library's commit, pinned by its "
                                                 "source archive's address in "
                                                 "cmake/Dependencies.cmake"),
    ("3d3c42e5aac5ba805825da76410c181273ba90b1", "the checkout action's commit, pinned in the "
                                                 "workflow and in a fault patch of it"),
    ("4d27414", "a blob id on an index line of the patch that "
                "faults/prover-patch-stale.patch carries inside it"),
    ("55cc8345863c7cc4c66a329aec7e433d2d1c52a9", "the cache action's commit, pinned in the "
                                                 "toolchain action"),
    ("5a238ec", "a blob id on an index line of the patch that "
                "faults/prover-patch-stale.patch carries inside it"),
    ("64b3281599bfd51", "the data host's entity tag for the reference day's file, in "
                        "scripts/data_pins.json"),
    ("6d4fd22b20465ccc0f7354476588e8df7c9ca0e0", "the Python setup action's commit, pinned in "
                                                 "the workflow and in a fault patch of it"),
    ("7aa1a2a3", "the text of a column file in a unit test's fixture"),
    ("9000827ccba6bdab643e8b6fd33ac0654aef8333", "the artifact download action's commit, pinned "
                                                 "in the proof's workflow"),
    ("abc1234", "a made-up commit in the store results' fixtures"),
    ("aefe859", "a blob id on an index line of the patch that "
                "faults/prover-patch-stale.patch carries inside it"),
    ("ba9876543210", "a made-up commit in a fixture file's name in test_prove_checks.py"),
    ("cf430e030ddbb5b0abf93d22962f4752f3646cd9", "the artifact upload action's commit, pinned in "
                                                 "the workflow"),
    ("e11c837f8a169b533540bd6fa57ef3d520b68ad9", "the comparison database's own commit, in a "
                                                 "fixture of the build line its server prints"),
    ("fedcba987654", "a made-up commit in test_render_writeup.py's fixture names"),
)
THIS_FILE = "scripts/check_ties.py"

# What every binary that takes a figure is built from: the bench preset's build, or the coverage
# preset's for coverage.
BUILT = (
    ("src", "the library and the harness every tool and benchmark links; "
            "src/bench_support/build_info.cpp.in is the build facts each file records"),
    ("include", "the library's headers"),
    ("cmake", "the CMake modules: warnings, flags, sanitisers, the build facts, and "
              "Dependencies.cmake, which pins Google Benchmark, zstd, HdrHistogram and "
              "GoogleTest by commit"),
    ("CMakeLists.txt", "the top-level build, which defines the library, harness and "
                       "bench-support targets"),
    ("CMakePresets.json", "the presets, which set each build's type and flags, the bench "
                          "preset's -O3 -DNDEBUG among them"),
)
TOOLS = ("tools", "the data tools a run calls: tick_roundtrip, tick_codec_eval, tick_census, "
                  "tick_export, tick_query, tick_coldcache, and tools/CMakeLists.txt; the "
                  "whole folder, since one CMakeLists.txt builds them all")
BENCH = ("bench", "the benchmark binaries and bench/CMakeLists.txt, which reads the slice's "
                  "pin at configure time")
RUN_BENCH = ("scripts/run_bench.py", "runs each benchmark case under the wrapper, reads the "
                                     "commit, compiler, load, boost state and the sibling's "
                                     "busy share, and writes the file; compare/run.py and "
                                     "diag_summary.py import its readings")
BUILD_PRESET = ("scripts/build_preset.py", "names the preset that configured the build folder "
                                           "the tools ran from")
STORE_RESULTS = ("scripts/store_results.py", "assembles the round-trip and store-size files "
                                             "from the runs' raw output and exit statuses")
CAPACITY_FILE = "results/fullday-capacity-12302019.json"
# What scripts/store_results.py reads of the capacity file, in assemble()'s CR-2 block
# (store_results.py:303-314): `capacity.get("day") == day`, the day it assembles, which the
# store-size file states as "day"; then, on that day only, for each of CR2_SYSTEMS,
# capacity["systems"][name]'s "variant", "stored_bytes" and "outcome". On any other day it reads
# nothing more, so the second day's file, CR-2 "no comparison", is tied to the day alone.
STORE_RESULTS_READS = Reads(
    CAPACITY_FILE, "store_results.py copies CR-2's stored bytes, with each system's variant and "
                   "outcome, into the file of the capacity file's day",
    select=("day",), own=("day",),
    fields=(("systems", "parquet", "variant"), ("systems", "parquet", "stored_bytes"),
            ("systems", "parquet", "outcome"),
            ("systems", "arcticdb", "variant"), ("systems", "arcticdb", "stored_bytes"),
            ("systems", "arcticdb", "outcome"),
            ("systems", "questdb", "variant"), ("systems", "questdb", "stored_bytes"),
            ("systems", "questdb", "outcome")))
# What scripts/store_estimate.py reads of it, in judge() (store_estimate.py:215-218):
# `capacity["day"] == day` for each day the estimate costs, which it states as "day" in each
# item of "days"; then, on that day only, capacity["systems"][name]["stored_bytes"] for each of
# CR2_SYSTEMS.
STORE_ESTIMATE_READS = Reads(
    CAPACITY_FILE, "store_estimate.py judges the estimate of the capacity file's day against "
                   "each system's stored bytes",
    select=("day",), own=("days", "*", "day"),
    fields=(("systems", "parquet", "stored_bytes"), ("systems", "arcticdb", "stored_bytes"),
            ("systems", "questdb", "stored_bytes")))
# The input pins a run on real data verifies its input against, read by bench/CMakeLists.txt,
# run_bench.py, compare/layout.py and fetch_data.py. The pins file's other keys exempt
# committed files from validator rules, and change nothing that runs.
INPUT_PINS = ("days", "slices")

VALIDATORS = ("scripts/check_results.py, check_compare.py, check_roundtrip.py, check_fuzz.py, "
              "check_oracle.py", "they judge the file as committed, at HEAD, on every run of "
              "check.sh, and make no figure; a run's own call of one only refuses to write")
RENDER = ("scripts/render_results.py, scripts/targets.json, BENCHMARKS.md", "turn the figures "
          "into the pages and verdicts, at HEAD, under render-check; they measure nothing")
PROSE = ("*.md, docs/, faults/, tests/scripts/, .github/", "prose, fault patches, the scripts' "
         "own tests and CI: nothing a measurement builds or runs")
TESTS_UNIT = ("tests/unit, tests/cmake", "the unit tests' own binary and a CMake script test: "
              "built beside the tools in a build folder, but nothing in them is linked into a "
              "tool or benchmark, and tests/unit/CMakeLists.txt sets nothing on the library's "
              "targets")
OTHER_BUILDS = ("fuzz", "built only by the fuzz preset; no tool or benchmark links it")
FETCH = ("scripts/fetch_data.py", "fetches a day and verifies it against its pin, which the input "
                                  "pins above hold; each file records its input's SHA-256")
PROSE_IN_PATHS = (("*.md", "prose inside the paths, such as compare/README.md: nothing builds "
                           "or runs it"),)

KINDS = (
    Kind("bench", ("bench/*.json",),
         measured=(*BUILT, BENCH, RUN_BENCH),
         pin_members=INPUT_PINS,
         excluded=PROSE_IN_PATHS,
         left_out=(TOOLS[:1] + ("built by the same preset, but no benchmark runs or links a "
                                "tool",), VALIDATORS, RENDER, PROSE, TESTS_UNIT, OTHER_BUILDS,
                   FETCH)),
    Kind("compare", ("compare/*.json",),
         measured=(*BUILT, TOOLS,
                   ("compare", "the whole harness: its runner, workers, guard, systems, "
                               "queries, settings, the Java commit-mode probe, and "
                               "requirements.lock, which pins every comparison system's wheel "
                               "by hash"),
                   RUN_BENCH, STORE_RESULTS, BUILD_PRESET),
         pin_members=INPUT_PINS,
         excluded=PROSE_IN_PATHS,
         left_out=(("results/fullday-capacity-12302019.json", "read by check_compare.py, the "
                    "validator, not by the harness"), BENCH[:1] + ("built by the same preset, "
                    "never run by the harness",), VALIDATORS, RENDER, PROSE, TESTS_UNIT,
                   OTHER_BUILDS, FETCH)),
    Kind("capacity", ("fullday-capacity-*.json",),
         measured=(*BUILT, TOOLS,
                   ("compare", "compare/fullday.py ran each system through the whole day, on "
                               "the harness's workers, systems and wheels")),
         pin_members=INPUT_PINS,
         excluded=PROSE_IN_PATHS,
         left_out=(VALIDATORS, RENDER, PROSE, TESTS_UNIT, OTHER_BUILDS, FETCH)),
    Kind("census", ("census-*.json",),
         measured=(*BUILT, TOOLS),
         pin_members=INPUT_PINS,
         excluded=PROSE_IN_PATHS,
         left_out=(("its host, build_preset, commit and memory fields", "added beside "
                    "tick_census's own output by hand, at 0e9c9de: no tracked script writes "
                    "them"), VALIDATORS, PROSE, TESTS_UNIT, OTHER_BUILDS, FETCH)),
    Kind("codec-eval", ("codec-eval-*.json",),
         measured=(*BUILT, TOOLS),
         assembled=(("scripts/codec_eval_results.py", "writes the file from tick_codec_eval's "
                                                     "output, its time file and the build "
                                                     "folder"),
                    BUILD_PRESET, ("scripts/store_results.py", "codec_eval_results.py imports "
                                                               "its readers")),
         pin_members=INPUT_PINS,
         excluded=PROSE_IN_PATHS,
         left_out=(VALIDATORS, RENDER, PROSE, TESTS_UNIT, OTHER_BUILDS, FETCH)),
    Kind("roundtrip", ("roundtrip-*.json",),
         measured=(*BUILT, TOOLS),
         assembled=(STORE_RESULTS, BUILD_PRESET),
         pin_members=INPUT_PINS,
         excluded=PROSE_IN_PATHS,
         left_out=(("scripts/g2_plan.py", "chooses which bytes G-2 flips; the flips and their "
                    "seed are recorded in the round-trip file itself, and "
                    "tests/scripts/test_g2_plan.py's CommittedPlans recomputes every committed "
                    "round-trip file's flips and seed with it from what that file and its "
                    "day's store-size file record, so it is not a measured path: 7a352ad and "
                    "1d234ee changed it after the freeze, and the second day's rerun at the "
                    "freeze commit used the changed planner"),
                   VALIDATORS, RENDER, PROSE, TESTS_UNIT, OTHER_BUILDS, FETCH)),
    Kind("store-size", ("store-size-*.json",),
         measured=(*BUILT, TOOLS),
         assembled=(STORE_RESULTS, BUILD_PRESET),
         reads=(STORE_RESULTS_READS,),
         pin_members=INPUT_PINS,
         excluded=PROSE_IN_PATHS,
         left_out=(("scripts/g2_plan.py", "G-2's planner, which the store-size figures do not "
                    "read"), VALIDATORS, RENDER, PROSE, TESTS_UNIT, OTHER_BUILDS, FETCH)),
    # Its commits are the codec evaluation files' it costs, so it measures what they do.
    Kind("store-estimate", ("store-estimate.json",),
         measured=(*BUILT, TOOLS),
         assembled=(("scripts/store_estimate.py", "computes the estimate from the codec "
                                                  "evaluation files"),
                    ("results/codec-eval-*.json", "the committed results it costs, so a "
                                                  "re-measured evaluation makes it stale")),
         reads=(STORE_ESTIMATE_READS,),
         pin_members=INPUT_PINS,
         excluded=PROSE_IN_PATHS,
         left_out=(VALIDATORS, RENDER, PROSE, TESTS_UNIT, OTHER_BUILDS, FETCH)),
    Kind("coverage", ("coverage.json",),
         measured=(*BUILT,
                   ("tests/unit", "the unit tests whose run is measured, and their "
                                  "CMakeLists.txt"),
                   ("fuzz", "the fuzz oracles' headers, which the unit tests include and the "
                            "gate requires, and the regression inputs they replay"),
                   ("scripts/coverage.sh", "builds the coverage preset, runs the tests, merges "
                                           "and exports the profile"),
                   ("scripts/coverage_report.py", "writes the summary and holds the gate's "
                                                  "required list")),
         excluded=PROSE_IN_PATHS,
         left_out=(("scripts/check.sh", "its coverage step calls coverage.sh into build/; the "
                    "published file comes from coverage.sh --output itself"), VALIDATORS,
                   RENDER, PROSE)),
    Kind("diag", ("diag/*.json",),
         measured=(*BUILT, TOOLS, BENCH, RUN_BENCH),
         assembled=(("scripts/diag_summary.py", "turns the run's raw perf reports into the "
                                                "file and holds the groups its shares are "
                                                "summed by; written after the freeze, so it is "
                                                "compared from the commit that wrote the file"),),
         pin_members=INPUT_PINS,
         excluded=PROSE_IN_PATHS,
         left_out=(("the freeze runner's diagnostic steps", "an untracked script on the Linux "
                    "host; facts.txt in each run's folder records its commands"), VALIDATORS,
                   RENDER, PROSE, TESTS_UNIT, OTHER_BUILDS)),
    # check_fuzz.py's own tie, shared, so the two cannot drift.
    Kind("fuzz", ("fuzz-g3-*.json",),
         measured=tuple((path, "what a fuzz binary is built from or launched with: "
                               "check_fuzz.py's TIED_PATHS") for path in check_fuzz.TIED_PATHS),
         assembled=(("scripts/fuzz_results.py", "assembles the file from the runs' logs"),
                    ("scripts/fuzz_host.py", "writes each host's facts, which the header "
                                             "holds, on that host after its launch"),
                    ("scripts/build_preset.py", "fuzz_host.py reads the build's preset and "
                                                "build type from its cache with it"),
                    ("scripts/check_fuzz.py", "fuzz_results.py reads each log's status by its "
                                              "STATUS pattern, and moves a run's commit on only "
                                              "where its TIED_PATHS are unchanged")),
         excluded=tuple((spec.split(")", 1)[1], "check_fuzz.py's NOT_TIED: fuzz/'s prose")
                        for spec in check_fuzz.NOT_TIED),
         left_out=(("scripts/check.sh", "check_fuzz.py's reason: its fuzz steps read "
                    "fuzz/launch.txt"),
                   ("scripts/check_results.py, check_compare.py, check_roundtrip.py, "
                    "check_oracle.py", VALIDATORS[1]), RENDER, PROSE)),
    # G-3's bound-seed gate: the same fuzz binaries at the same commit, built as the fuzz kind's
    # are, each named seed run alone by the runs' own runner before their fuzzing, not by the
    # G-3 launcher. Its assembler was written after the runs, so it is compared from the commit
    # that wrote the file, as the diagnostics' is.
    Kind("fuzz-gate", ("fuzz-gate-*.json",),
         measured=tuple((path, "what the gate's runs built and ran: the fuzz binaries, their "
                               "oracles, the named seeds' builders and list, and "
                               "fuzz/launch.txt's flags; check_fuzz.py's TIED_PATHS but the "
                               "launcher")
                        for path in check_fuzz.TIED_PATHS if path != "scripts/fuzz_g3.py"),
         assembled=(("scripts/gate_results.py", "assembles the file from the gate's raw records "
                                                "on each host; written after the runs"),),
         excluded=tuple((spec.split(")", 1)[1], "check_fuzz.py's NOT_TIED: fuzz/'s prose")
                        for spec in check_fuzz.NOT_TIED),
         left_out=(("scripts/fuzz_g3.py", "the G-3 launcher, which ran the fuzzing runs and not "
                    "the gate: the runs' own runner ran each named seed with -runs=1"),
                   ("the runs' own runner and its seed-timing helper", "untracked scripts on "
                    "each host; the step log in each host's records gives every command they ran"),
                   ("scripts/check_gate.py, check_fuzz.py, check_results.py", VALIDATORS[1]),
                   RENDER, PROSE)),
    # The record of what else ran on the host during a campaign's timed steps: made by hand
    # from the host's logs and the project's session records, so no code makes its entries.
    Kind("disturbances", ("disturbances-*.json",),
         measured=(),
         left_out=(("the host's window log, its backup job's log and this project's session "
                    "records", "the list is made by hand from them after the campaign; nothing "
                    "in the tree writes or measures it, and render_results.py checks its shape "
                    "and that every document it places an entry in was measured at its commit"),
                   ("src, include, tools, bench, compare, scripts", "nothing tracked builds, "
                    "runs or writes it, so only the commit it names is held, in HEAD's "
                    "history"), RENDER, PROSE)),
    # prove_checks.py keeps its proofs by the content key of HEAD's tree, every file outside
    # NOT_CODE, and each fault's fingerprint holds what of NOT_CODE made its verdict.
    Kind("proofs", ("check-proofs.json",),
         measured=((".", "every check and what it checks: the files prove_checks.py's content "
                         "key holds, everything outside its NOT_CODE"),),
         excluded=tuple((spec.split(")", 1)[1], "prove_checks.py's NOT_CODE: each fault's "
                         "fingerprint holds what of it made its verdict")
                        for spec in prove_checks.NOT_CODE),
         content_key=prove_checks.content_key, schema=prove_checks.SCHEMA),
)


def kind_of(name):
    """The kind of a file by its path relative to results/, or None."""
    for kind in KINDS:
        if any(fnmatch.fnmatchcase(name, pattern) for pattern in kind.files):
            return kind
    return None


def commits_named(document, where=""):
    """Every (where, value) of a key COMMIT_KEYS names, anywhere in the document."""
    found = []
    if isinstance(document, dict):
        for key, value in document.items():
            here = f"{where}.{key}" if where else key
            if key in COMMIT_KEYS and not isinstance(value, (dict, list)):
                found.append((here, value))
            else:
                found += commits_named(value, here)
    elif isinstance(document, list):
        for index, value in enumerate(document):
            found += commits_named(value, f"{where}[{index}]")
    return found


class Refusal(Exception):
    """What stops a comparison: a git command that failed, named with what git said, or a
    checkout that cannot be judged. Never read as "nothing changed"."""


def git(repo, *arguments):
    return check_fuzz.git(repo, *arguments)


def run_git(repo, *arguments, ok=(0,)):
    """git's answer, or a Refusal naming the command and its exit code if it exited otherwise
    than `ok` or could not be run."""
    try:
        done = git(repo, *arguments)
    except OSError as error:
        raise Refusal(f"git cannot be run: {error}") from error
    if done.returncode not in ok:
        said = done.stderr.strip().replace("\n", "; ") or "nothing on stderr"
        raise Refusal(f"git {' '.join(arguments)} exited {done.returncode}: {said}")
    return done


def history_of(repo):
    """True for the top of a checkout git can read; False for a tree with no history: no .git
    of its own, and in no checkout that tracks files in it, as a tree exported with git archive
    is. Anything else is a Refusal: a .git git cannot read, or a folder inside a checkout."""
    repo = Path(repo)
    # The tree's own folder name: `--repo .` has none of its own (review R9-5).
    name = repo.resolve().name
    if (repo / ".git").exists():
        # git passes over a .git it cannot read and looks in the folders above: it finds the
        # checkout around the tree, or, in a folder no checkout holds, none (review R7-5).
        top = run_git(repo, "rev-parse", "--show-toplevel", ok=(0, 128))
        if top.returncode != 0:
            said = top.stderr.strip().replace("\n", "; ") or "nothing on stderr"
            raise Refusal(f"{name} holds a .git that git does not read as its own "
                          f"repository: git rev-parse --show-toplevel exited 128: {said}")
        top = top.stdout.strip()
        if Path(top).resolve() != repo.resolve():
            raise Refusal(f"{name} holds a .git that git does not read as its own "
                          f"repository: git rev-parse --show-toplevel gives {top}")
        return True
    try:
        top = git(repo, "rev-parse", "--show-toplevel")
    except OSError as error:
        raise Refusal(f"git cannot be run: {error}") from error
    if top.returncode != 0:
        return False
    top = Path(top.stdout.strip())
    inside = repo.resolve().relative_to(top.resolve()).as_posix()
    if run_git(top, "ls-files", "--", inside).stdout.strip():
        raise Refusal(f"{name} is a folder inside the checkout {top.name}, which tracks "
                      "files in it, not a checkout's top: give the checkout's top as --repo")
    return False


@functools.cache
def shallow_cuts(repo):
    """The commits a shallow clone's history is cut at, or None for a full clone."""
    if run_git(repo, "rev-parse", "--is-shallow-repository").stdout.strip() == "false":
        return None
    where = Path(run_git(repo, "rev-parse", "--git-path", "shallow").stdout.strip())
    where = where if where.is_absolute() else Path(repo) / where
    return frozenset(where.read_text(encoding="utf-8").split()) if where.exists() else frozenset()


@functools.cache
def resolver_of(repo):
    """scripts/commit_ids.py's resolver for the checkout: its map and HEAD's history."""
    return commit_ids.Resolver(repo)


@functools.cache
def resolve(repo, commit):
    """What a stored id names here, as scripts/commit_ids.py resolves it: its Answer, whose
    commit, where it is resolved, is the one every git command below is handed."""
    return resolver_of(repo).resolve(commit)


def unresolved(repo, form, answer, what=""):
    """None where a stored id resolves; else (outcome, line), the outcome "refused", or
    "unjudged" where a shallow clone may merely lack what it names."""
    if answer.state == commit_ids.RESOLVED:
        return None
    if answer.state in (commit_ids.ABSENT, commit_ids.OUTSIDE) and \
            shallow_cuts(repo) is not None:
        return "unjudged", (f"not judged: {what}{form[:12]} is not in this checkout's history, "
                            "as in a shallow clone; fetch it whole")
    return "refused", f"{what}{form[:12]} {answer.reason}"


def name_id(kind, name):
    """The id in a results file's name, for a kind whose files are named by their commit."""
    found = NAME_ID.search(name) if kind.name in NAME_CARRIES_COMMIT else None
    return found.group(1) if found else None


def pathspecs(paths, excluded):
    return (*(path for path, _ in paths), *(f":(exclude){path}" for path, _ in excluded))


@functools.cache
def changed_paths(repo, base, specs):
    """Every file under specs that differs between base and the tree, committed or not, or is
    new: check_fuzz.py's tied_changes, for any paths."""
    if not specs:
        return []
    changed = run_git(repo, "diff", "--name-only", base, "--", *specs)
    new = run_git(repo, "ls-files", "--others", "--exclude-standard", "--", *specs)
    return sorted(set(changed.stdout.split()) | set(new.stdout.split()))


@functools.cache
def links_in(repo, specs):
    """Every symbolic link git tracks under specs: the comparison sees the link, not the
    content of what it points at."""
    if not specs:
        return []
    listed = run_git(repo, "ls-files", "--stage", "--", *specs).stdout
    return sorted(line.split("\t", 1)[1] for line in listed.splitlines()
                  if line.startswith("120000 "))


def changed_members(repo, base, keys):
    """The input pins, by member, that differ between base and the tree."""
    if not keys:
        return []
    old = {}
    if run_git(repo, "ls-tree", "--name-only", base, "--", PINS_FILE).stdout.strip():
        shown_old = run_git(repo, "show", f"{base}:{PINS_FILE}")
        try:
            old = json.loads(shown_old.stdout)
        except json.JSONDecodeError:
            old = {}
    try:
        new = json.loads((Path(repo) / PINS_FILE).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        new = {}
    return [f"{PINS_FILE} ({key})" for key in keys
            if not isinstance(old, dict) or not isinstance(new, dict)
            or old.get(key) != new.get(key) or key not in new]


def measured_changes(repo, commit, kind):
    """What the kind measures that differs between the commit and the tree. A kind kept by
    content is judged by its key and against HEAD (key_problems), never against the commit it
    names, which is held in the history as every other and decides nothing."""
    if kind.content_key is not None:
        return []
    return (changed_paths(repo, commit, pathspecs(kind.measured, kind.excluded))
            + changed_members(repo, commit, kind.pin_members))


def written_at(repo, path):
    """(commit, None): the last commit that wrote the file as it is now; or (None, why) when
    that cannot be said: the file differs from its committed blob or is not committed, or the
    commit found is where a shallow clone's history is cut."""
    name = Path(path).resolve().relative_to(Path(repo).resolve()).as_posix()
    if run_git(repo, "status", "--porcelain", "--ignored", "--", name).stdout.strip():
        return None, (f"{COMMIT_IT_FIRST}: it differs from what is committed, or is not "
                      "committed, so no commit wrote it as it is")
    commit = run_git(repo, "log", "-1", "--format=%H", "--", name).stdout.strip()
    if not commit:
        raise Refusal(f"git log -1 -- {name} names no commit that wrote it, though git tracks "
                      "it unchanged")
    cuts = shallow_cuts(repo)
    if cuts is not None and commit in cuts:
        return None, (f"the commit that wrote it may be past this shallow clone's history, "
                      f"which is cut at {commit[:12]}; fetch it whole")
    return commit, None


# A key a document does not have, which equals only itself.
MISSING = object()


def field_of(document, path):
    """The value at a JSON path of keys, or MISSING."""
    for key in path:
        if not isinstance(document, dict) or key not in document:
            return MISSING
        document = document[key]
    return document


def values_of(document, path):
    """Every value at a JSON path in which "*" stands for each item of a list."""
    found = [document]
    for key in path:
        found = [item for value in found for item in
                 (value if key == "*" and isinstance(value, list) else
                  [value[key]] if key != "*" and isinstance(value, dict) and key in value
                  else [])]
    return found


def same_value(first, second):
    """Equal as JSON, a number's type included; a missing key equals only a missing key."""
    if first is MISSING or second is MISSING:
        return first is second
    return json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


def dotted(path):
    return ".".join(path)


def document_at(repo, commit, name):
    """A committed results file as of a commit, or MISSING if that commit has none."""
    if not run_git(repo, "ls-tree", "--name-only", commit, "--", name).stdout.strip():
        return MISSING
    shown = run_git(repo, "show", f"{commit}:{name}").stdout
    try:
        return json.loads(shown)
    except json.JSONDecodeError as error:
        raise Refusal(f"{name} at {commit[:12]} is not JSON: {error}") from None


def read_changes(repo, base, document, kind):
    """Each committed result the kind's assembler copies figures from, with the fields it reads
    whose value differs between base, the commit that last wrote the file, and the tree."""
    changed = []
    for reads in kind.reads:
        before = document_at(repo, base, reads.input)
        try:
            now = json.loads((Path(repo) / reads.input).read_text(encoding="utf-8"))
        except FileNotFoundError:
            now = MISSING
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise Refusal(f"cannot read {reads.input}: {error}") from None
        if before is MISSING or now is MISSING:
            if before is not now:
                changed.append(f"{reads.input} ({'added' if before is MISSING else 'removed'})")
            continue
        selected = field_of(before, reads.select)
        if not same_value(selected, field_of(now, reads.select)):
            moved = [dotted(reads.select)]
        elif selected is not MISSING and any(same_value(selected, own) for own in
                                             values_of(document, reads.own)):
            moved = [dotted(path) for path in reads.fields
                     if not same_value(field_of(before, path), field_of(now, path))]
        else:
            moved = []
        if moved:
            changed.append(f"{reads.input} ({', '.join(moved)})")
    return changed


def assembled_changes(repo, path, kind, document):
    """(base, changed, why): what assembled the file that differs since the commit that wrote
    it, its assemblers' paths and the fields they read of the results it copies, or why that
    cannot be compared."""
    if not kind.assembled and not kind.reads:
        return None, [], None
    base, why = written_at(repo, path)
    if base is None:
        return None, [], why
    return base, (changed_paths(repo, base, pathspecs(kind.assembled, ()))
                  + read_changes(repo, base, document, kind)), None


# The schema prove_checks.py wrote before its record was kept by content, when a record was kept
# by the id of the commit it names.
OLD_PROOFS_SCHEMA = "tick-store-check-proofs-1"
CONTENT_KEY = re.compile(r"sha256:[0-9a-f]{64}")


def key_problems(repo, document, kind, specs):
    """(key, problems) for a file of a kind kept by content: the key it holds where that is
    HEAD's tree's, else None; and why it is not of the code HEAD holds: a record of another
    schema, no key, another key than HEAD's tree's, by the kind's own function, and the keyed
    paths that differ from HEAD or are new. The commit it names decides none of these."""
    problems, matched = [], None
    schema = document.get("schema") if isinstance(document, dict) else None
    stored = document.get("content_key") if isinstance(document, dict) else None
    if schema != kind.schema:
        if schema == OLD_PROOFS_SCHEMA:
            problems.append(f"a record of the old schema {OLD_PROOFS_SCHEMA}, kept by the id of "
                            "the commit it names, not by the content key of what it proves: "
                            "prove the checks again at this code")
        else:
            problems.append(f"a record of the schema {schema!r}, not {kind.schema}: prove the "
                            "checks again at this code")
    elif stored is None:
        problems.append("a record with no content key, so nothing says what code it proves: "
                        "prove the checks again at this code")
    elif not isinstance(stored, str) or not CONTENT_KEY.fullmatch(stored):
        problems.append(f"its content_key is {stored!r}, not sha256: and 64 hex digits: prove "
                        "the checks again at this code")
    else:
        try:
            now = kind.content_key(repo)
        except RuntimeError as error:
            raise Refusal(f"cannot read the content key of HEAD's tree: {error}") from None
        if stored == now:
            matched = stored
        else:
            problems.append(f"made at content key {prove_checks.short_key(stored)}, and HEAD's "
                            f"tree gives {prove_checks.short_key(now)}: another key, so what it "
                            "proves changed since. Prove the checks again at this code")
    uncommitted = changed_paths(repo, "HEAD", specs)
    if uncommitted:
        problems.append(f"what it keys differs from HEAD, or is not committed: "
                        f"{shown(uncommitted)}. Commit it, then prove the checks again")
    return matched, problems


def pinned(kind, name, data, pins):
    """The pins key that declares this file, by its exact path under results/ and the SHA-256
    of its bytes, or None."""
    digest = hashlib.sha256(data).hexdigest()
    key = kind.pin
    entries = pins.get(key) if key is not None else None
    if (isinstance(entries, dict) and name in PIN_NAMES.get(key, ())
            and entries.get(Path(name).name) == digest):
        return key
    kept = dict(REPLACED_KEPT)
    entries = pins.get(REPLACED_PINS)
    if (isinstance(entries, dict) and Path(name).parent.as_posix() == REPLACED_FOLDER
            and kept.get(name) == digest and entries.get(Path(name).name) == digest):
        return REPLACED_PINS
    return None


def pin_problems(pins):
    """Every line of the pins file, under a key this check reads, that names a file it does not
    let be pinned there; and every replaced file kept for the record not held to its rule."""
    problems = []
    for key, names in (*PIN_NAMES.items(), (REPLACED_PINS, tuple(p for p, _ in REPLACED_KEPT))):
        entries = pins.get(key, {})
        if not isinstance(entries, dict):
            problems.append(f"{key} in the pins file is not a table of names and SHA-256s")
            continue
        allowed = tuple(Path(name).name for name in names)
        for name in sorted(entries):
            if name not in allowed:
                problems.append(f"{key} in the pins file pins {name}, and check_ties.py lets "
                                + (f"only {', '.join(allowed)}" if allowed else "no file")
                                + " be pinned there")
    for path, digest in REPLACED_KEPT:
        if (Path(path).parent.as_posix() != REPLACED_FOLDER
                or not SHA256.fullmatch(str(digest))):
            problems.append(f"REPLACED_KEPT holds {path}: a file kept for the record lives in "
                            f"{REPLACED_FOLDER}/ and is known by the SHA-256 of its bytes")
    return problems


def shown(paths):
    return ", ".join(paths[:8]) + (f" and {len(paths) - 8} more" if len(paths) > 8 else "")


@dataclass
class Verdict:
    outcome: str
    lines: list


def judge(repo, path, name, pins, history):
    """One file's verdict: same, pinned, differs, no commit, no kind, refused or unjudged."""
    kind = kind_of(name)
    if kind is None:
        return Verdict("no kind", ["no kind in check_ties.py's KINDS matches it, and "
                                   "NOT_RESULTS does not list it, so nothing says what its "
                                   "figures measure: give its kind its paths"])
    try:
        data = Path(path).read_bytes()
        document = json.loads(data.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        return Verdict("refused", [f"cannot read it: {error}"])
    named = commits_named(document)
    if not named:
        return Verdict("no commit", [f"names no commit it was measured at, so nothing ties "
                                     f"its figures to code ({kind.name})"])
    unreadable = [f"{where} is {value!r}, not a commit" for where, value in named
                  if not isinstance(value, str) or not COMMIT.fullmatch(value)]
    if unreadable:
        return Verdict("refused", unreadable)
    commits = sorted({value for _, value in named})
    key = pinned(kind, name, data, pins)
    if key is not None:
        counts, held_up = [], []
        for commit in commits:
            full = None
            if history:
                answer = resolve(repo, commit)
                full = answer.commit
                held_up.append(unresolved(repo, commit, answer))
            counted = (f"; {len(measured_changes(repo, full, kind))} measured paths changed "
                       "since" if full else "")
            counts.append(f"{commit[:12]}{counted}")
        label = name_id(kind, name) if history else None
        if label is not None:
            held_up.append(unresolved(repo, label, resolve(repo, label), "its name's "))
        refused = [line for outcome, line in filter(None, held_up) if outcome == "refused"]
        if refused:
            return Verdict("refused", [f"{line} ({kind.name})" for line in refused])
        return Verdict("pinned", [f"pinned under {key} in the pins file: measured at "
                                  f"{', '.join(counts)}; not judged ({kind.name})"])
    if not history:
        return Verdict("unjudged", [f"{NO_HISTORY}: measured at "
                                    f"{', '.join(commit[:12] for commit in commits)}, and "
                                    f"{Path(repo).name} is not a git checkout, as an exported "
                                    f"tree is not ({kind.name})"])
    refusals, problems, unjudged, same = [], [], [], []
    cuts = shallow_cuts(repo)
    specs = pathspecs(kind.measured, kind.excluded)
    label = name_id(kind, name)
    if label is not None:
        held_up = unresolved(repo, label, resolve(repo, label), "its name's ")
        if held_up:
            (refusals if held_up[0] == "refused" else unjudged).append(held_up[1])
    for commit in commits:
        answer = resolve(repo, commit)
        full = answer.held
        if answer.state == commit_ids.ABSENT:
            if cuts is None:
                refusals.append(f"{commit[:12]} is in no commit of this checkout's full "
                                "history: made up, or rebased away; a file names the commit "
                                f"it was made at{answer.note}")
            else:
                unjudged.append(f"not judged: {commit[:12]} is not in this checkout's history, "
                                "as in a shallow clone; fetch it whole")
            continue
        if answer.state == commit_ids.OUTSIDE:
            if cuts is None:
                refusals.append(f"{commit[:12]} is not in HEAD's history: a commit of another "
                                "branch, or one rebased away that this clone still holds, "
                                f"which a fresh clone would not{answer.note}")
            else:
                unjudged.append(f"not judged: {commit[:12]} is not in HEAD's history as this "
                                "shallow clone holds it; fetch it whole")
            continue
        if answer.state == commit_ids.REFUSED:
            refusals.append(f"{commit[:12]} {answer.reason}")
            continue
        changed = measured_changes(repo, full, kind)
        if changed:
            problems.append(f"measured at {commit[:12]}, and what it measures changed since: "
                            f"{shown(changed)}. Measure it again at this code")
        else:
            same.append(commit[:12])
    links = links_in(repo, specs) + links_in(repo, pathspecs(
        (*kind.assembled, *((reads.input, reads.reason) for reads in kind.reads)), ()))
    if links:
        refusals.append(f"{shown(links)}: a symbolic link git tracks in what it measures, "
                        "whose target's content the comparison does not see")
    base, changed, why = assembled_changes(repo, path, kind, document)
    if why:
        unjudged.append(f"not judged against what assembled it: {why}")
    elif changed:
        problems.append(f"written at {base[:12]}, and what assembled it changed since: "
                        f"{shown(changed)}. Assemble it again")
    key = None
    if kind.content_key is not None:
        key, held = key_problems(repo, document, kind, specs)
        problems += held
    if refusals:
        return Verdict("refused", [f"{line} ({kind.name})" for line in refusals + problems])
    if problems:
        return Verdict("differs", [f"{problem} ({kind.name})" for problem in problems])
    if unjudged:
        return Verdict("unjudged", [f"{line} ({kind.name})" for line in unjudged])
    if not kind.measured and not kind.assembled and not kind.reads:
        return Verdict("same", [f"ok, names {', '.join(same)}, which HEAD's history holds; "
                                f"nothing tracked builds, runs or writes it ({kind.name})"])
    if key is not None:
        return Verdict("same", [f"ok, made at content key {prove_checks.short_key(key)}, that "
                                "of HEAD's tree, and nothing it keys differs from HEAD; it names "
                                f"{', '.join(same)}, which HEAD's history holds ({kind.name})"])
    return Verdict("same", [f"ok, nothing it measures changed since {', '.join(same)} "
                            f"({kind.name})"])


def results_files(results):
    """(results, not results): every file under the folder, whatever its name, and those of
    them NOT_RESULTS lists, with its reason."""
    found, others = [], []
    for path in sorted(results.rglob("*")):
        if not (path.is_file() or path.is_symlink()):
            continue
        name = path.relative_to(results).as_posix()
        why = next((why for pattern, why in NOT_RESULTS
                    if fnmatch.fnmatchcase(name, pattern)), None)
        (found if why is None else others).append((path, why))
    return [path for path, _ in found], others


def table():
    lines = []
    for kind in KINDS:
        lines.append(f"{kind.name}: results/{', results/'.join(kind.files)}")
        for path, why in kind.measured:
            lines.append(f"  measured   {path}: {why}")
        if kind.content_key is not None:
            lines.append(f"  kept by    content_key, schema {kind.schema}: the key of HEAD's "
                         "tree over the measured paths, less the excluded, by "
                         f"{kind.content_key.__module__}.{kind.content_key.__name__}; the "
                         "commit it names does not decide")
        if kind.pin_members:
            lines.append(f"  measured   {PINS_FILE} {', '.join(kind.pin_members)}: the input "
                         "pins its runs verify their input against")
        for path, why in kind.assembled:
            lines.append(f"  assembled  {path}: {why}")
        for reads in kind.reads:
            lines.append(f"  reads      {reads.input}: {dotted(reads.select)}; where it is the "
                         f"file's {dotted(reads.own)}, {', '.join(map(dotted, reads.fields))}: "
                         f"{reads.reason}")
        for path, why in kind.excluded:
            lines.append(f"  excluded   {path}: {why}")
        for path, why in kind.left_out:
            lines.append(f"  left out   {path}: {why}")
        if kind.pin:
            lines.append(f"  pin        {kind.pin}: {', '.join(PIN_NAMES[kind.pin])}")
    lines.append(f"replaced: pin {REPLACED_PINS}, a file in {REPLACED_FOLDER}/ kept for the "
                 "record by its path and SHA-256: "
                 + (", ".join(f"{path} {digest}" for path, digest in REPLACED_KEPT) or "none"))
    lines.append("not results files: " + (", ".join(f"{pattern}: {why}"
                                                    for pattern, why in NOT_RESULTS) or "none"))
    return "\n".join(lines)


ERRORS = ("differs", "no commit", "no kind", "refused")


def tracked_texts(repo):
    """(name, text) of every tracked file the working tree holds as text: no NUL byte."""
    for name in run_git(repo, "ls-files", "-z").stdout.split("\0"):
        path = Path(repo) / name
        if not name or path.is_symlink() or not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" not in data:
            yield name, data.decode("utf-8", "replace")


def strict_words(name, text):
    """(line number, word) of each hex word an id must be in a scanned file: 7 to 40 hex
    characters, a letter and a digit among them, not after 0x, and not on a patch's index line."""
    for number, line in enumerate(text.split("\n"), 1):
        if name.endswith(".patch") and line.startswith("index "):
            continue
        for match in HEX_WORD.finditer(line):
            word = match.group(0)
            if re.search("[a-f]", word) and re.search("[0-9]", word) and \
                    not line[:match.start()].endswith("0x"):
                yield number, word


def pinned_names(pins):
    """(where, name) of every file a pin of the pins file names, under the keys this check reads.
    REPLACED_KEPT and PIN_NAMES are this script's own text, which the scan of STRICT_FOLDERS
    holds."""
    found = []
    for key in (*PIN_NAMES, REPLACED_PINS):
        entries = pins.get(key)
        if isinstance(entries, dict):
            found += [(f"the pins file ({key})", name) for name in entries]
    return found


def commit_id_problems(repo, history, pins):
    """(problems, not judged) of the map and of every place an id must resolve. Where there is no
    history, only the map's form is held."""
    resolver = resolver_of(repo)
    problems = list(resolver.problems)
    if not history or problems:
        return problems, []
    shallow = shallow_cuts(repo) is not None
    waiting = []

    def held(where, form, answer):
        if answer.state == commit_ids.RESOLVED:
            return
        if shallow and answer.state in (commit_ids.ABSENT, commit_ids.OUTSIDE):
            waiting.append(where)
            return
        problems.append(f"{where}: {form} {answer.reason}; an id there resolves in HEAD's "
                        f"history or through one row of {commit_ids.MAP}")

    for row in resolver.rows:
        problem = resolver.row_problem(row)
        if problem is None:
            continue
        state, why = problem
        if shallow and state in (commit_ids.ABSENT, commit_ids.OUTSIDE):
            waiting.append(f"{commit_ids.MAP}:{row.line}")
        else:
            problems.append(f"{commit_ids.MAP}:{row.line}: {row.cited_id}: {why}")
    for row in resolver.rows:
        shadowed = resolver.history_commit_of(row)
        if shadowed is not None:
            problems.append(f"{commit_ids.MAP}:{row.line}: {row.cited_id} is a form of "
                            f"{shadowed[:12]}, a commit of HEAD's history, which the row would "
                            f"send to {row.commit[:12]}: a row is for an id of the earlier "
                            "history alone")
    texts = [(name, text) for name, text in tracked_texts(repo) if name != commit_ids.MAP]
    where_of = {}
    for name, text in texts:
        for word in HEX_WORD.findall(text):
            where_of.setdefault(word, name)
    for row in resolver.rows:
        if row.cited_id not in where_of:
            problems.append(f"{commit_ids.MAP}:{row.line}: {row.cited_id} stands as a whole word "
                            "in no tracked file but the map: no file cites it, so it has no "
                            "row")
    for word in sorted(where_of):
        rows = resolver.rows_of(word)
        if len(rows) > 1:
            problems.append(f"{where_of[word]}: {word} is a form of {len(rows)} rows of "
                            f"{commit_ids.MAP} (" + ", ".join(f"line {row.line}" for row in rows)
                            + "), so it names no one commit")
    listed, seen = dict(NOT_IDS), set()
    scanned = []
    for name, text in texts:
        if not name.startswith(STRICT_FOLDERS) or name.endswith(".md"):
            continue
        for number, word in strict_words(name, text):
            if word in listed:
                if name != THIS_FILE:
                    seen.add(word)
            else:
                scanned.append((f"{name}:{number}", word))
    resolver.held([word for _, word in scanned if not resolver.rows_of(word)])
    for where, word in scanned:
        held(where, word, resolve(repo, word))
    for word, why in NOT_IDS:
        if word not in seen:
            problems.append(f"NOT_IDS lists {word}, {why}, and no scanned file but "
                            f"{THIS_FILE} holds it: take it off the list")
    for where, name in pinned_names(pins):
        found = NAME_ID.search(name)
        if found:
            held(f"{where}: {name}", found.group(1), resolve(repo, found.group(1)))
    if waiting:
        waiting = [f"not judged: {len(waiting)} ids the map, a pin or a scanned file holds name "
                   f"commits this shallow clone lacks or cuts short of, as at {waiting[0]}; fetch "
                   "it whole"]
    return problems, waiting


def clear_git_variables():
    """Git exports GIT_DIR and its kin to hooks and to `git rebase --exec`. Inherited, they
    would turn the git calls below on the caller's repository, whose index this script's `git
    status` and `git diff` against the work tree would write. git's own list of a repository's
    variables goes, and GIT_NAMESPACE, which that list leaves out. With no git to run, no git
    call here reaches any repository, and what this script says of that stands."""
    try:
        listed = subprocess.run(["git", "rev-parse", "--local-env-vars"], check=False,
                                capture_output=True, text=True).stdout.split()
    except OSError:
        listed = []
    for variable in (*listed, "GIT_NAMESPACE"):
        os.environ.pop(variable, None)


def main(argv=None):
    clear_git_variables()
    parser = argparse.ArgumentParser(description="Tie every results file to the code it was "
                                                 "measured at.")
    parser.add_argument("--repo", type=Path, default=REPO_ROOT,
                        help="the checkout whose code the files must still be the code of")
    parser.add_argument("--results", type=Path,
                        help="the results folder, by default the repo's results/")
    parser.add_argument("--pins", type=Path, help="the pins file, by default the repo's")
    parser.add_argument("--table", action="store_true",
                        help="print the kinds and their paths, with reasons, and exit")
    args = parser.parse_args(argv)
    if args.table:
        print(table())
        return EXIT_OK
    results = args.results or args.repo / "results"
    pins_path = args.pins or args.repo / PINS_FILE
    try:
        pins = json.loads(pins_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        print(f"check_ties: cannot read the pins: {error}", file=sys.stderr)
        return EXIT_USAGE
    if not isinstance(pins, dict):
        print("check_ties: cannot read the pins: not a table", file=sys.stderr)
        return EXIT_USAGE
    files, others = results_files(results) if results.is_dir() else ([], [])
    if not files:
        print(f"check_ties: no results files in {results.name}", file=sys.stderr)
        return EXIT_USAGE
    # Each run reads the tree afresh: a caller may change it between runs.
    for cached in (resolver_of, resolve, changed_paths, links_in, shallow_cuts):
        cached.cache_clear()
    try:
        history = history_of(args.repo)
        if history:
            try:
                results.resolve().relative_to(args.repo.resolve())
            except ValueError:
                raise Refusal(f"the results folder {results} is outside the checkout "
                              f"{args.repo.resolve().name}, so git cannot say which commit "
                              "wrote its files") from None
    except Refusal as refusal:
        print(f"check_ties: cannot judge: {refusal}", file=sys.stderr)
        return EXIT_REFUSED
    refused_pins = pin_problems(pins)
    for problem in refused_pins:
        print(f"check_ties: {problem}", file=sys.stderr)
    try:
        refused_ids, waiting_ids = commit_id_problems(args.repo, history, pins)
    except (Refusal, OSError) as error:
        refused_ids, waiting_ids = [f"cannot check the commit ids: {error}"], []
    for problem in refused_ids + waiting_ids:
        print(f"check_ties: {problem}", file=sys.stderr)
    for path, why in others:
        print(f"{path.relative_to(results).as_posix()}: not a results file: {why}")
    counts = {}
    for path in files:
        name = path.relative_to(results).as_posix()
        try:
            verdict = judge(args.repo, path, name, pins, history)
        except (Refusal, OSError) as error:
            verdict = Verdict("refused", [f"cannot compare: {error}"])
        counts[verdict.outcome] = counts.get(verdict.outcome, 0) + 1
        stream = sys.stdout if verdict.outcome in ("same", "pinned") else sys.stderr
        for line in verdict.lines:
            print(f"{name}: {line}", file=stream)
    # A checkout with no map at all: each id of the earlier history above was refused for it.
    no_map = bool(history and resolver_of(args.repo).missing
                  and (refused_ids or counts.get("refused")))
    if no_map:
        print(f"check_ties: {commit_ids.MAP} is missing: an id of the earlier history resolves "
              "only through its row there, so each such id is refused; restore the map",
              file=sys.stderr)
    order = ("same", "pinned", "differs", "no commit", "no kind", "refused", "unjudged")
    print(f"check_ties: {len(files)} files: " + ", ".join(
        f"{counts.get(outcome, 0)} {outcome}" for outcome in order))
    if refused_pins or refused_ids or any(counts.get(outcome) for outcome in ERRORS):
        return EXIT_REFUSED
    if counts.get("unjudged") or waiting_ids:
        if not history:
            print(f"check_ties: {NO_HISTORY}: {args.repo.resolve().name} is not a git "
                  "checkout, so no file's code was compared", file=sys.stderr)
        return EXIT_UNJUDGED
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
