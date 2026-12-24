#!/usr/bin/env python3
"""Splits the fault proof into shards that run as separate jobs, and joins their records.

    python3 -I scripts/proof_shards.py plan [--only id,id] [--part linux|scripts|macos]
    python3 -I scripts/proof_shards.py run SHARD --record FILE [--only id,id] [--raw-logs DIR]
    python3 -I scripts/proof_shards.py join RECORD... --output FILE [--only id,id]
                                            [--part linux|scripts|macos]
    python3 -I scripts/proof_shards.py last
    python3 -I scripts/proof_shards.py check

plan prints the shards as one line of JSON, the matrix of .github/workflows/proof.yml: each
shard's name, its runner, and whether it needs the comparison's Python environment. The split is
a function of scripts/prove_checks.py's fault list and the seconds below alone, so every job of a
run works out the same one. Each listed fault is in exactly one shard, but for those of
LEFT_FOR_LAST, which are in one only when --only names them. A fault in a source only arm64
compiles goes to a macOS shard; the rest go to Linux ones, those of py-scripts to shards of their
own, scripts-NN. With --part only that part's shards are planned, or joined; they are the same
shards either way, so the parts can run one after another, at one commit, and be joined.

run proves a shard's faults with prove_checks.py --narrow, which does the judging, and exits as
it does: 1 if any fault went unproven. It needs no GitHub job: a macOS shard runs on any arm64
Mac with the pinned tools, and its entries then say that no CI run made them.

join makes one record of the shards' records, or of the committed record and the last fault's. It
judges each entry again from what it holds, and refuses, with every reason, exit 1 and nothing
written: a record of another schema or content key; an entry whose fingerprint or fields are not
the listed fault's now, that is not proven, whose expected string its clean run's log held, or
that does not say where it was made; an entry of another shard or platform than the split gives
its fault; a fault proven twice, not at all, or not asked for; an entry narrowed otherwise than
its fault is; a narrowed one with no clean run of the whole step from its own shard and commit;
and entries of another commit than HEAD, unless nothing changed since but the record and the text
the README and the essay make from it, compared by making that text again. What it cannot check is
a record's own word: that the runs were made, and in the CI run they name. Faults of LEFT_FOR_LAST
may be missing, and the record then names them. With --only or --part it joins those faults alone,
and will not write that over the committed record; what it writes can be joined with the rest later.

last, once the joined record and its pages are committed, proves the faults left for last and joins
them with it. check judges the committed record as join does, needs every listed fault, and writes
nothing: the end of the proof, once the last pages are committed.

Standard library only.
"""

import argparse
import functools
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prove_checks  # noqa: E402

PROVER = Path(__file__).resolve().parent / "prove_checks.py"
# The proof's parts, which can run apart: the Linux faults outside py-scripts, those of py-scripts,
# and those only an arm64 build compiles.
RUNNERS = {"linux": "ubuntu-24.04", "scripts": "ubuntu-24.04", "macos": "macos-15"}
PLATFORMS = {"linux": "Linux x86_64", "scripts": "Linux x86_64", "macos": "Darwin arm64"}
# Tests ctest runs at once in a shard. Each is a process of its own, as when it runs alone.
TEST_JOBS = 4
# Sources only an arm64 build compiles. install_tools.sh has no tools for Linux on arm64.
ARM64_SOURCES = {"src/codec/simd/kernels_neon.cpp", "src/store/crc32c_armv8.cpp"}

# A shard is filled to about this long, or to the length of its one fault if that is longer.
SHARD_SECONDS = 5400
# GitHub runs at most 20 jobs of an account at once, 5 of them on macOS.
MOST_SHARDS = {"linux": 12, "scripts": 6, "macos": 2}

# Rough seconds of one run of a whole step on a hosted Linux runner, from this workflow's
# pilots, 51487984942 the last. They only balance the shards: no
# verdict or claim reads them.
STEP_SECONDS = {"dev-test": 4000, "asan-test": 1200, "tsan-test": 650, "coverage": 500,
                "py-scripts": 240, "py-compare": 10, "acceptance": 60, "clang-tidy": 30}
FUZZ_RUN_SECONDS = 50
FILTERED_TEST_SECONDS = 30
# One run of a test file a fault is narrowed to: the slow ones, and any other.
FILE_SECONDS = {"tests/scripts/test_check_sh.py": 52, "tests/scripts/test_render_writeup.py": 36,
                "tests/scripts/test_render_results.py": 25,
                "tests/scripts/test_prove_checks.py": 21,
                "tests/scripts/test_check_compare.py": 19, "tests/scripts/test_check_ties.py": 16,
                "tests/scripts/test_fetch_data.py": 12, "tests/scripts/test_fuzz_g3.py": 8,
                "tests/scripts/test_check_results.py": 5, "tests/scripts/test_run_bench.py": 5}
OTHER_FILE_SECONDS = 3
OTHER_SECONDS = 5
REBUILD_SECONDS = 60
# The first build of the preset a step needs.
BUILD_SECONDS = {"dev": 60, "asan": 190, "tsan": 130, "fuzz": 140, "coverage": 0}


def preset_of(fault):
    """The build a fault's step needs, or None."""
    if fault.check in ("dev-build", "dev-test", "oracle", "acceptance"):
        return "dev"
    family = fault.check.partition("-")[0]
    return family if family in BUILD_SECONDS else None


@functools.cache
def narrowed_file(fault):
    return prove_checks.narrowed_file(fault)


def part_of(fault):
    patch = prove_checks.patch_of(fault)
    edited = prove_checks.patched_paths(patch.read_text(encoding="utf-8")) if patch else set()
    if edited & ARM64_SOURCES:
        return "macos"
    return "scripts" if fault.check == prove_checks.NARROWED_STEP else "linux"


def seconds_of(fault):
    """About how long a fault takes: its step twice, and the rebuilds."""
    if narrowed_file(fault):
        return 2 * FILE_SECONDS.get(narrowed_file(fault), OTHER_FILE_SECONDS)
    if "--test-regex" in fault.arguments:
        step = FILTERED_TEST_SECONDS
    elif fault.check.startswith("fuzz-"):
        step = FUZZ_RUN_SECONDS
    else:
        step = STEP_SECONDS.get(fault.check, OTHER_SECONDS)
    return 2 * (step + (REBUILD_SECONDS if preset_of(fault) else 0))


def setups_of(fault):
    """What a shard does once for all its faults that need it, with its seconds."""
    preset = preset_of(fault)
    setups = {preset: BUILD_SECONDS[preset]} if preset else {}
    if narrowed_file(fault):
        setups["whole step, clean"] = STEP_SECONDS[prove_checks.NARROWED_STEP]
    return setups


def fill(faults, count):
    """The faults in `count` bins: the longest first, each into the bin it leaves shortest."""
    bins = [{"seconds": 0, "setups": set(), "faults": []} for _ in range(count)]
    for fault in sorted(faults, key=lambda fault: (-seconds_of(fault), fault.id)):
        setups = setups_of(fault)

        def after(shard):
            return shard["seconds"] + seconds_of(fault) + sum(
                seconds for name, seconds in setups.items() if name not in shard["setups"])
        chosen = min(bins, key=after)
        chosen["seconds"] = after(chosen)
        chosen["setups"] |= set(setups)
        chosen["faults"].append(fault.id)
    return bins


def split(faults):
    """{shard name: its fault ids, in the prover's order}: the fewest shards per part that keep
    each to SHARD_SECONDS, or to the longest fault's time, within MOST_SHARDS."""
    shards = {}
    order = {fault.id: place for place, fault in enumerate(faults)}
    for part in RUNNERS:
        mine = [fault for fault in faults if part_of(fault) == part]
        if not mine:
            continue
        limit = max(SHARD_SECONDS, *(seconds_of(fault) + sum(setups_of(fault).values())
                                     for fault in mine))
        for count in range(1, MOST_SHARDS[part] + 1):
            bins = fill(mine, count)
            if max(shard["seconds"] for shard in bins) <= limit:
                break
        for number, shard in enumerate(bins, 1):
            if shard["faults"]:
                shards[f"{part}-{number:02}"] = sorted(shard["faults"], key=order.get)
    return shards


def chosen_faults(only, part=None):
    """The faults a run is of: those named, or every listed one but those left for last; and of
    these, one part's alone if it is named."""
    if part:
        return [fault for fault in chosen_faults(only) if part_of(fault) == part]
    if not only:
        return [fault for fault in prove_checks.FAULTS
                if fault.id not in prove_checks.LEFT_FOR_LAST]
    wanted = set(only.split(","))
    unknown = wanted - {fault.id for fault in prove_checks.FAULTS}
    if unknown:
        raise SystemExit(f"proof_shards: unknown faults: {sorted(unknown)}")
    return [fault for fault in prove_checks.FAULTS if fault.id in wanted]


def matrix(shards):
    by_id = {fault.id: fault for fault in prove_checks.FAULTS}
    return {"include": [{"shard": name, "runner": RUNNERS[name.partition("-")[0]],
                         "venv": any(by_id[fault].check == "py-compare" for fault in ids),
                         "faults": len(ids)}
                        for name, ids in shards.items()]}


def place_of(item):
    return tuple(item.get(field) for field in ("commit", "platform", "compiler", "ci_run",
                                               "shard"))


def place_problems(entry, shard):
    """What is wrong with where an entry says it was made, for a fault the split gives this
    shard, or None for one left for last, which may be proven anywhere."""
    if not (entry.get("commit") and entry.get("platform") and entry.get("compiler")
            and {"ci_run", "shard"} <= set(entry)):
        return ["it does not say at what commit, on what platform, with what compiler and in what "
                "CI run and shard it was made"]
    problems = []
    run = entry["ci_run"]
    if run is not None and not (isinstance(run, str) and re.fullmatch("[1-9][0-9]*", run)):
        problems.append(f"its ci_run is {run!r}, neither a run id nor null")
    if shard is not None:
        platform = PLATFORMS[shard.partition("-")[0]]
        if entry["shard"] != shard:
            problems.append(f"it was made in shard {entry['shard']!r}, not in {shard!r}")
        if entry["platform"] != platform:
            problems.append(f"it was made on {entry['platform']!r}, not on {platform!r}")
    return problems


def entry_problems(entry, fault, fingerprint, clean_places, shard):
    """Why an entry does not prove its fault, judged from its fields, not from its verdict's
    word alone."""
    problems = []
    if entry.get("fingerprint") != fingerprint:
        problems.append(f"its fingerprint is {entry.get('fingerprint')!r}, and the fault's is "
                        f"{fingerprint!r} now")
    for field, value in (("check", fault.check), ("what", fault.what),
                         ("kind", "patch" if prove_checks.patch_of(fault) else "mutation"),
                         ("expected_exit", fault.expected_exit),
                         ("expected_string", fault.expected_string)):
        if entry.get(field) != value:
            problems.append(f"its {field} is {entry.get(field)!r}, not the fault's {value!r}")
    matched = fault.expected_string or None
    if (entry.get("control", False) is not fault.control or not prove_checks.is_proven(entry)
            or entry.get("baseline_passed") is not True
            or entry.get("in_clean_log") is not False
            or entry.get("actual_exit") != fault.expected_exit
            or entry.get("matched_string") != matched):
        problems.append(f"not proven: {entry.get('verdict')!r}, baseline passed "
                        f"{entry.get('baseline_passed')!r}, expected string in its log "
                        f"{entry.get('in_clean_log')!r}, exit {entry.get('actual_exit')!r}, "
                        f"matched {entry.get('matched_string')!r}")
    problems += place_problems(entry, shard)
    # A shard narrows every fault it can, so a null there is not one of its entries.
    if "narrowed_to" not in entry:
        problems.append("it does not say whether it ran the whole step")
    elif entry["narrowed_to"] != narrowed_file(fault):
        problems.append(f"it was narrowed to {entry['narrowed_to']!r}, not to "
                        f"{narrowed_file(fault)!r}")
    elif entry["narrowed_to"] is not None and place_of(entry) not in clean_places:
        problems.append("it was narrowed, and its record has no clean run of the whole step from "
                        "the same shard and commit")
    arguments = prove_checks.arguments_of(fault, narrowed_file(fault))
    for field, value in (("arguments", list(arguments)),
                         ("fault_arguments", list(fault.fault_arguments)),
                         ("whole_step", prove_checks.runs_whole_step(arguments))):
        if entry.get(field) != value:
            problems.append(f"its {field} is {entry.get(field)!r}, not {value!r}")
    if "test_jobs" not in entry:
        problems.append("it does not say how many tests ran at once")
    return problems


def join(records, chosen, key, fingerprints):
    """(entries by fault id, clean runs of the whole step, problems) of (name, document) pairs."""
    entries, clean_runs, problems = {}, [], []
    by_id = {fault.id: fault for fault in chosen}
    planned = {fault: shard for shard, ids in split(
        [fault for fault in chosen if fault.id not in prove_checks.LEFT_FOR_LAST]).items()
        for fault in ids}
    for name, document in records:
        if not isinstance(document, dict) or document.get("schema") != prove_checks.SCHEMA:
            problems.append(f"{name}: not a record of the schema {prove_checks.SCHEMA}")
            continue
        if document.get("content_key") != key:
            problems.append(f"{name}: made at content key {document.get('content_key')!r}, and "
                            f"this tree's is {key!r}")
            continue
        clean = [run for run in document.get("whole_step_clean", [])
                 if run.get("check") == prove_checks.NARROWED_STEP and run.get("passed") is True]
        clean_runs += [run for run in clean if run not in clean_runs]
        clean_places = {place_of(run) for run in clean}
        for entry in document.get("faults", []):
            fault = by_id.get(entry.get("fault_id"))
            if fault is None:
                problems.append(f"{name}: {entry.get('fault_id')!r} is not a fault asked for")
                continue
            if fault.id in entries:
                problems.append(f"{name}: {fault.id} is in more than one place")
                continue
            entries[fault.id] = entry
            problems += [f"{name}: {fault.id}: {problem}" for problem in
                         entry_problems(entry, fault, fingerprints[fault.id], clean_places,
                                        planned.get(fault.id))]
    missing = [fault.id for fault in chosen if fault.id not in entries]
    if missing:
        more = f" and {len(missing) - 20} more" if len(missing) > 20 else ""
        problems.append(f"{len(missing)} faults have no entry: {', '.join(missing[:20])}{more}")
    for commit in sorted({str(entry.get("commit")) for entry in entries.values()}):
        if why := prove_checks.changed_beside_the_record(commit):
            problems.append(f"entries made at commit {commit}, not HEAD's: {why}")
    return entries, clean_runs, problems


def run_prover(*arguments, **options):
    return subprocess.run([sys.executable, "-I", str(PROVER), *arguments], check=False,
                          text=True, **options)


def judged(paths, only=None, part=None, complete=False):
    """The one record of the entries in these files, or None with what is wrong with them said. A
    fault left for last is asked for once a record holds it, or if the proof must be complete."""
    # As the prover, run as a program, prints them: loaded as a module it has others.
    printed = run_prover("--fingerprints", stdout=subprocess.PIPE)
    if printed.returncode != 0:
        raise SystemExit("proof_shards: prove_checks.py --fingerprints failed")
    records = [(str(path), json.loads(path.read_text(encoding="utf-8"))) for path in paths]
    held = {entry.get("fault_id") for _, document in records if isinstance(document, dict)
            for entry in document.get("faults", [])}
    chosen = chosen_faults(only, part) if only or part else [
        fault for fault in prove_checks.FAULTS
        if complete or fault.id not in prove_checks.LEFT_FOR_LAST or fault.id in held]
    key = prove_checks.content_key()
    entries, clean_runs, problems = join(records, chosen, key, json.loads(printed.stdout))
    if problems:
        print("\n".join(f"proof_shards: {problem}" for problem in problems), file=sys.stderr)
        return None
    return prove_checks.record_of(key, prove_checks.source_commit(), entries, clean_runs)


def join_files(paths, output, only, part=None):
    if (only or part) and output.resolve() == prove_checks.OUTPUT.resolve():
        raise SystemExit("proof_shards: some faults alone are not the proof, so they are not "
                         f"written to {prove_checks.OUTPUT.name}")
    document = judged(paths, only, part)
    if document is None:
        print("proof_shards: so nothing is written", file=sys.stderr)
        return 1
    prove_checks.write_record(output, document)
    entries, left = document["faults"], document["left_for_last"]
    print(f"proof_shards: {len(entries)} entries of {len(prove_checks.FAULTS)} listed, "
          f"{sum(1 for entry in entries if not entry['whole_step'])} of them on part of their "
          f"step, not the whole" + (f"; left for last: {', '.join(left)}" if left else ""))
    return 0


def prove_last(record):
    """Proves the faults left for last at HEAD, which holds the joined record, in a record of
    their own, and joins that with the committed one: so every other entry is judged again."""
    record.unlink(missing_ok=True)
    done = run_prover("--record", str(record), "--only", ",".join(prove_checks.LEFT_FOR_LAST))
    return done.returncode or join_files([prove_checks.OUTPUT, record], prove_checks.OUTPUT, None)


def check_committed():
    """Whether the committed record is the whole proof at HEAD, each entry judged again, and is
    what they make, word for word."""
    document = judged([prove_checks.OUTPUT], complete=True)
    if document is None:
        return 1
    if document != json.loads(prove_checks.OUTPUT.read_text(encoding="utf-8")):
        print(f"proof_shards: {prove_checks.OUTPUT.name} is not what its entries make",
              file=sys.stderr)
        return 1
    print(f"proof_shards: the record holds all {len(document['faults'])} listed, and each stands "
          "at HEAD")
    return 0


def main(argv=None):
    prove_checks.clear_git_variables()
    parser = argparse.ArgumentParser(description="Split the fault proof, and join its parts.")
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan", help="print the shards as a workflow matrix")
    run = commands.add_parser("run", help="prove one shard's faults")
    run.add_argument("shard")
    run.add_argument("--record", type=Path, required=True)
    run.add_argument("--raw-logs", type=Path)
    joining = commands.add_parser("join", help="make one record of the shards' records")
    joining.add_argument("records", type=Path, nargs="+")
    joining.add_argument("--output", type=Path, required=True)
    last = commands.add_parser("last", help="prove what is left for last, and add it")
    last.add_argument("--record", type=Path,
                      default=prove_checks.REPO_ROOT / "build" / "shard" / "last.json",
                      help="where the last fault's own record goes")
    commands.add_parser("check", help="judge the committed record as the whole proof at HEAD")
    for command in (plan, run, joining):
        command.add_argument("--only", help="comma-separated fault ids, in place of all")
    for command in (plan, joining):
        command.add_argument("--part", choices=[*RUNNERS], help="this part's faults alone")
    args = parser.parse_args(argv)

    if args.command == "join":
        return join_files(args.records, args.output, args.only, args.part)
    if args.command == "last":
        return prove_last(args.record)
    if args.command == "check":
        return check_committed()
    if args.command == "plan":
        shards = split(chosen_faults(args.only, args.part))
        if not shards:
            raise SystemExit(f"proof_shards: none of these faults is in part {args.part}")
        print(json.dumps(matrix(shards), separators=(",", ":")))
        return 0
    shards = split(chosen_faults(args.only))
    if args.shard not in shards:
        raise SystemExit(f"proof_shards: no shard {args.shard}: {', '.join(shards)}")
    raw_logs = ("--raw-logs", str(args.raw_logs)) if args.raw_logs else ()
    return run_prover("--narrow", "--test-jobs", str(TEST_JOBS), "--record", str(args.record),
                      "--shard", args.shard, "--only", ",".join(shards[args.shard]),
                      *raw_logs).returncode


if __name__ == "__main__":
    sys.exit(main())
