#!/usr/bin/env bash
# Runs every check of the project, one step at a time, then prints a summary table.
#
#     scripts/check.sh [--quick | --no-skips] [--fuzz-seconds N] [--log-dir DIR] [--only a,b,c]
#     scripts/check.sh --fast [--log-dir DIR]
#     scripts/check.sh --list
#
# The toolchain comes from the environment: CXX and CC, clang-tidy, llvm-cov and the rest
# found on PATH, as an environment script sets them up. Nothing here names a toolchain path.
#
# Steps run in sequence, and never in parallel, because a clang-tidy run and a sanitizer
# build at once have run a shared machine out of memory. Every step runs even after a
# failure. Exit 1 if any step failed or could not run for want of a step before it, exit 2
# on a usage or toolchain error. A skipped step is reported as skipped and is not a pass.
#
# Options:
#   --fast            the everyday check: FAST_STEPS below, from an optimised build of its own
#                     in build/fast, on every processor. No step may skip, and it ends with a
#                     list of what failed
#   --quick           skip the sanitizers, fuzzing and coverage, and say so in the summary
#   --no-skips        every step must run: one that would skip fails with its reason. CI
#                     passes it, so a step it names cannot pass there by not running. It
#                     works per step: tests a step skips inside it, as on a platform or with
#                     no fetched sources, stay notes, the step passing with their count
#   --fuzz-seconds N  each fuzz target's budget, 20 by default
#   --fuzz-seed N     a fixed libFuzzer seed, for a repeatable run
#   --fresh-corpus    drop the saved fuzz corpus first, so a run starts from the seeds
#   --log-dir DIR     where raw step logs go, or set CHECK_LOG_DIR. Default build/check
#   --only a,b,c      run these steps, plus the build each one needs
#   --test-regex RE   run only the ctest tests that match
#   --tidy-files a,b  run clang-tidy on these repo-relative files only
#   --py-files a,b    run only these of py-scripts' own test files, repo-relative; a file that
#                     is not one of them fails the step. Its note in the summary names them
#   --list            print the step names
#
# CHECK_CMAKE_ARGS holds extra arguments for each configure, ACTIONLINT a path to the
# actionlint binary if it is neither in .tools/ nor on PATH, and CHECK_VENV the Python
# environment for py-compare if it is not .venv.
#
# In a tree exported with git archive, as a sync to the Linux host makes, the steps that read
# git's file list read the exported files instead. A step that needs a tool the host lacks
# skips there with its reason, where a git checkout fails; CI runs every step in a checkout.

# Step lists split on purpose. A step reads its own log only after writing it.
# shellcheck disable=SC2086,SC2094

set -u

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$ROOT" || exit 2

FUZZ_TARGETS="fuzz-columns fuzz-container fuzz-dictionary fuzz-gorilla-timestamps fuzz-gorilla-xor
fuzz-itch-frame fuzz-itch-message fuzz-itch-query fuzz-itch-store fuzz-pfor fuzz-run-length
fuzz-stream-vbyte fuzz-stub-store"
ALL_STEPS="dev-build dev-test oracle acceptance asan-build asan-test tsan-build tsan-test clang-tidy
fuzz-build $FUZZ_TARGETS coverage py-scripts py-compare check-results check-compare
check-ties render-check writeup-check actionlint hygiene"
# check-ties is left out, though it is quick: it fails until every listed fault is proven again,
# because results/check-proofs.json holds 101 of them, and then after each change to the code
# until they are proven once more. The full run and CI's repo job still run it. The sanitizers,
# fuzzing, clang-tidy, coverage and the Python tests take too long for this mode.
FAST_STEPS="dev-test,oracle,acceptance,check-results,check-compare,render-check,writeup-check,\
actionlint,hygiene"
JOBS=6
TEST_TIMEOUT=900

# Where the dev steps build and find the programs. --fast has a folder of its own, so going back
# and forth between it and a full run rebuilds nothing.
DEV_BUILD=build/dev
FAST=0
QUICK=0
NO_SKIPS=0
FUZZ_SECONDS=20
FUZZ_SEED=
FRESH_CORPUS=0
LOG_DIR=${CHECK_LOG_DIR:-$ROOT/build/check}
ONLY=
TEST_REGEX=
TIDY_FILES=
PY_FILES=

usage() {
    sed -n '2,/^# actionlint binary/s/^# \{0,1\}//p' "${BASH_SOURCE[0]}" >&2
    exit 2
}

value_of() {
    [[ $# -ge 2 ]] || { echo "check.sh: $1 needs a value" >&2; exit 2; }
    printf '%s\n' "$2"
}

while [[ $# -gt 0 ]]; do
    case $1 in
        --fast) FAST=1 ;;
        --quick) QUICK=1 ;;
        --no-skips) NO_SKIPS=1 ;;
        --fresh-corpus) FRESH_CORPUS=1 ;;
        --fuzz-seconds) FUZZ_SECONDS=$(value_of "$@") || exit 2; shift ;;
        --fuzz-seed) FUZZ_SEED=$(value_of "$@") || exit 2; shift ;;
        --log-dir) LOG_DIR=$(value_of "$@") || exit 2; shift ;;
        --only) ONLY=$(value_of "$@") || exit 2; shift ;;
        --test-regex) TEST_REGEX=$(value_of "$@") || exit 2; shift ;;
        --tidy-files) TIDY_FILES=$(value_of "$@") || exit 2; shift ;;
        --py-files) PY_FILES=$(value_of "$@") || exit 2; shift ;;
        --list) printf '%s\n' $ALL_STEPS; exit 0 ;;
        -h|--help) usage ;;
        *) echo "check.sh: unknown argument: $1" >&2; usage ;;
    esac
    shift
done

if [[ $QUICK -eq 1 && $NO_SKIPS -eq 1 ]]; then
    echo "check.sh: --no-skips and --quick contradict each other: --quick skips steps" >&2
    exit 2
fi

if [[ $FAST -eq 1 ]]; then
    if [[ $QUICK -eq 1 || -n $ONLY$TEST_REGEX$PY_FILES ]]; then
        echo "check.sh: --fast picks its own steps and runs all their tests, so it takes no" \
             "--quick, --only, --test-regex or --py-files" >&2
        exit 2
    fi
    ONLY=$FAST_STEPS
    NO_SKIPS=1
    DEV_BUILD=build/fast
    JOBS=$(getconf _NPROCESSORS_ONLN)
fi

if ! [[ $FUZZ_SECONDS =~ ^[1-9][0-9]*$ ]]; then
    echo "check.sh: --fuzz-seconds needs a positive whole number, not '$FUZZ_SECONDS'" >&2
    exit 2
fi

# Named exactly, so a missing tool stops the run here and not as a confusing step failure.
require_tools() {
    if [[ -z ${CXX:-} ]]; then
        echo "check.sh: CXX is not set. Set CC and CXX to an upstream clang, for example by" >&2
        echo "sourcing your toolchain's environment script." >&2
        exit 2
    fi
    if ! command -v "$CXX" >/dev/null 2>&1; then
        echo "check.sh: CXX is set, but '$CXX' cannot be run." >&2
        exit 2
    fi
    if ! command -v clang-tidy >/dev/null 2>&1; then
        echo "check.sh: clang-tidy is not on PATH. Use the one from the same LLVM as CXX." >&2
        exit 2
    fi
    local tool
    for tool in cmake ctest ninja python3 git; do
        if ! command -v "$tool" >/dev/null 2>&1; then
            echo "check.sh: $tool is not on PATH." >&2
            exit 2
        fi
    done
}
require_tools

# Git exports GIT_DIR and its kin to hooks and to `git rebase --exec`. Inherited, they would
# turn every step's git calls, the script tests' `git init`, commits and clones of their own
# scratch repositories among them, on the caller's repository. They go before any step: git's
# own list of a repository's variables, and GIT_NAMESPACE, which that list leaves out. Each
# step's git then finds this tree from ROOT, a linked worktree's or a clone's alike.
# shellcheck disable=SC2046
unset $(git rev-parse --local-env-vars) GIT_NAMESPACE

# Steps a step cannot run without. A step blocked this way is a failure, not a skip.
needs() {
    case $1 in
        dev-test|oracle|acceptance) echo dev-build ;;
        asan-test) echo asan-build ;;
        tsan-test) echo tsan-build ;;
        fuzz-build) ;;
        fuzz-*) echo fuzz-build ;;
    esac
}

# What --quick leaves out: everything that needs a sanitizer or instrumented build.
quick_skips() {
    case $1 in
        asan-*|tsan-*|fuzz-*|coverage) return 0 ;;
        *) return 1 ;;
    esac
}

selected_steps() {
    local step wanted
    if [[ -z $ONLY ]]; then
        printf '%s\n' $ALL_STEPS
        return
    fi
    wanted=" ${ONLY//,/ } "
    for step in $wanted; do
        if ! printf '%s\n' $ALL_STEPS | grep -qx -- "$step"; then
            echo "check.sh: unknown step: $step. Use --list to see them." >&2
            return 2
        fi
    done
    for step in $ALL_STEPS; do
        if [[ $wanted == *" $step "* ]]; then
            printf '%s\n' "$step"
        elif printf '%s\n' $wanted | while read -r want; do needs "$want"; done |
                grep -qx -- "$step"; then
            printf '%s\n' "$step"
        fi
    done
}

STEPS=$(selected_steps) || exit 2

mkdir -p "$LOG_DIR" "$ROOT/build/tmp" || exit 2
LOG_DIR=$(cd "$LOG_DIR" && pwd -P) || exit 2
# One run at a time in a log folder: a second would empty the first one's summary. The lock is on
# this shell's open file, which no step gets, so it goes when the run ends, however it ends.
exec 9>"$LOG_DIR/.lock" || exit 2
if ! python3 -I -c 'import fcntl; fcntl.flock(9, fcntl.LOCK_EX | fcntl.LOCK_NB)' 2>/dev/null; then
    echo "check.sh: another run is using $LOG_DIR. Wait for it, or pass --log-dir." >&2
    exit 2
fi
rm -f "$LOG_DIR"/*.log "$LOG_DIR/summary.tsv"
# Every tool that wants a scratch file gets it inside the gitignored build folder.
export TMPDIR=$ROOT/build/tmp
export TSAN_OPTIONS=${TSAN_OPTIONS:-halt_on_error=1}
export UBSAN_OPTIONS=${UBSAN_OPTIONS:-print_stacktrace=1}

SUMMARY=$LOG_DIR/summary.tsv
: >"$SUMMARY"

# The status a step ended with, or nothing if it has not run.
status_of() {
    awk -F'\t' -v step="$1" '$1 == step { print $2 }' "$SUMMARY"
}

record() {
    printf '%s\t%s\t%s\t%s\t%s\n' "$1" "$2" "$3" "$4" "$5" >>"$SUMMARY"
    printf '      %s, %ss%s\n' "$2" "$4" "${5:+: $5}"
}

# A step function sets NOTE for the summary, and calls skip_step to report that it could
# not run for a reason outside the code under test.
NOTE=
SKIP_REASON=
skip_step() { SKIP_REASON=$1; }

run_step() {
    local name=$1 log=$LOG_DIR/$1.log blocker start code
    blocker=$(needs "$name")
    if [[ -n $blocker && $(status_of "$blocker") != PASS ]]; then
        record "$name" BLOCKED - 0 "$blocker did not pass"
        return
    fi
    NOTE=
    SKIP_REASON=
    start=$SECONDS
    "step_${name//-/_}" "$log" >"$log" 2>&1
    code=$?
    if [[ -n $SKIP_REASON && $NO_SKIPS -eq 1 ]]; then
        echo "--no-skips: $SKIP_REASON" >>"$log"
        record "$name" FAIL 1 $((SECONDS - start)) "--no-skips: $SKIP_REASON"
    elif [[ -n $SKIP_REASON ]]; then
        record "$name" SKIP - $((SECONDS - start)) "$SKIP_REASON"
    elif [[ $code -eq 0 ]]; then
        record "$name" PASS 0 $((SECONDS - start)) "$NOTE"
    else
        record "$name" FAIL "$code" $((SECONDS - start)) "${NOTE:-see $name.log}"
    fi
}

build_preset() {
    cmake --preset "$1" ${CHECK_CMAKE_ARGS:-} && cmake --build --preset "$1"
}

# ctest exits 0 when it finds no tests at all, unless told otherwise, and a skipped test
# counts as passed in its percentage. So nothing is ever taken from that line alone. A third
# argument is a ctest -E pattern of tests the step leaves out, which its summary names.
test_preset() {
    local preset=$1 log=$2 exclude=${3:-} code skipped total
    local args=(--preset "$preset" --no-tests=error --timeout "$TEST_TIMEOUT")
    if [[ $FAST -eq 1 ]]; then
        args=(--test-dir "$DEV_BUILD" --output-on-failure --parallel "$JOBS" "${args[@]:2}")
    fi
    [[ -z $TEST_REGEX ]] || args+=(-R "$TEST_REGEX")
    [[ -z $exclude ]] || args+=(-E "$exclude")
    ctest "${args[@]}"
    code=$?
    total=$(sed -n 's/.*tests passed, [0-9]* tests failed out of \([0-9]*\).*/\1/p' "$log")
    [[ -n $total ]] || total=$(sed -n 's/.*tests passed out of \([0-9]*\).*/\1/p' "$log")
    skipped=$(grep -c '(Skipped)' "$log")
    if [[ $? -gt 1 ]]; then
        echo "grep failed, so how many tests were skipped is not known"
        return 1
    fi
    NOTE="${total:-no} tests"
    [[ -z $exclude ]] || NOTE="$NOTE, leaving out -E '$exclude'"
    if [[ $skipped -gt 0 ]]; then
        NOTE="$NOTE, $skipped SKIPPED: $(sed -n 's/.* - \(.*\) (Skipped).*/\1/p' "$log" |
            paste -sd, -)"
    fi
    return "$code"
}

# --fast optimises, so that the tests run sooner than in the dev preset's Debug build.
# The programs are linked anew each time, so that one the build no longer makes is missing from
# the steps that run it, where an old copy would pass them.
step_dev_build() {
    rm -f "$DEV_BUILD"/tools/tick_*
    if [[ $FAST -eq 1 ]]; then
        cmake --preset dev -B "$DEV_BUILD" -DCMAKE_BUILD_TYPE=RelWithDebInfo \
            ${CHECK_CMAKE_ARGS:-} && cmake --build "$DEV_BUILD" --parallel "$JOBS"
    else
        build_preset dev
    fi
}
step_dev_test() { test_preset dev "$1"; }
step_asan_build() { build_preset asan-ubsan; }
# LeakSanitizer comes with ASan and is off by default on macOS, where a leaking test passed.
step_asan_test() {
    local -x ASAN_OPTIONS=detect_leaks=1${ASAN_OPTIONS:+:$ASAN_OPTIONS}
    test_preset asan-ubsan "$1"
}
step_tsan_build() { build_preset tsan; }
# The tsan step leaves out the fixed grid (Grid/OracleGrid), the named seeds' tests
# (FuzzRegression/BoundSeeds) and their scalar-capped parts, and scripts/coverage.sh leaves out
# the first two: they are single-threaded re-runs of the fuzz oracles on fixed inputs, run in
# full by the unit and asan-ubsan steps on each host, and they took these two jobs from under
# 20 minutes to over 55 (fuzz/README.md, "Bounds").
TSAN_LEAVES_OUT='^(Grid/OracleGrid\.|FuzzRegression/BoundSeeds\.|simd_capped_to_scalar_bound_seed)'
step_tsan_test() { test_preset tsan "$1" "$TSAN_LEAVES_OUT"; }

step_oracle() {
    python3 -I scripts/check_oracle.py "$DEV_BUILD/tools/tick_roundtrip"
}

# What the store must do, seen from outside: generated days through the built programs. These
# tests need nothing a host may lack, so a skipped one, or one expected to fail, fails the step.
step_acceptance() {
    TICK_STORE_TOOLS=$DEV_BUILD/tools run_unittests "$1" python3 tests/acceptance/test_*.py ||
        return 1
    # -q, since GNU grep refuses to print into the file it reads. It exits 1 if it found nothing,
    # and above 1 if it could not look.
    grep -q '^OK (' "$1"
    case $? in
        0) echo "an acceptance test was skipped or is expected to fail"; return 1 ;;
        1) return 0 ;;
        *) echo "grep failed, so whether a test was skipped is not known"; return 1 ;;
    esac
}

# The sources this host does not compile, which clang-tidy therefore cannot see: those of
# the other operating system, and the CRC32C and SIMD kernels of the other processor.
files_of_other_platforms() {
    if [[ $(uname -s) == Linux ]]; then
        printf '%s\n' src/bench_support/affinity_unsupported.cpp src/harness/page_cache_darwin.cpp
    else
        printf '%s\n' src/bench_support/affinity_linux.cpp src/harness/page_cache_linux.cpp
    fi
    case $(uname -m) in
        arm64|aarch64) printf '%s\n' src/store/crc32c_sse42.cpp src/codec/simd/kernels_avx2.cpp ;;
        x86_64|amd64) printf '%s\n' src/store/crc32c_armv8.cpp src/codec/simd/kernels_neon.cpp ;;
        *)
            printf '%s\n' src/store/crc32c_armv8.cpp src/store/crc32c_sse42.cpp \
                src/codec/simd/kernels_neon.cpp src/codec/simd/kernels_avx2.cpp
            ;;
    esac
}

# A tree exported with git archive, as a sync to the Linux host makes, has no .git and
# carries a COMMIT file instead, and every file in it was tracked.
exported_tree() {
    [[ $(git rev-parse --show-toplevel 2>/dev/null) != "$ROOT" && -f COMMIT ]]
}

# The tracked C++ sources. Without the exported tree's own list, clang-tidy on the Linux host
# found no files, and so never saw the Linux-only ones.
tracked_sources() {
    if [[ $(git rev-parse --show-toplevel 2>/dev/null) == "$ROOT" ]]; then
        git ls-files 'src/*.cpp' 'tests/*.cpp' 'fuzz/*.cpp' 'tools/*.cpp' 'bench/*.cpp'
    elif exported_tree; then
        (set -o pipefail; find src tests fuzz tools bench -type f -name '*.cpp' | LC_ALL=C sort)
    else
        echo "neither a git work tree nor an exported tree with a COMMIT file, so no sources"
        return 1
    fi
}

# Each tracked source has to be found in a compile database, or be named above. A new file
# in no build fails here rather than going unchecked. Headers are covered through the
# sources that include them, by HeaderFilterRegex in .clang-tidy.
step_clang_tidy() {
    local file preset code=0 other analysed=0 missing=0 selected
    local presets="dev fuzz bench"
    for preset in $presets; do
        cmake --preset "$preset" ${CHECK_CMAKE_ARGS:-} || return 1
        : >"$LOG_DIR/.tidy-$preset"
    done
    other=$(files_of_other_platforms)
    if [[ -n $TIDY_FILES ]]; then
        selected=${TIDY_FILES//,/ }
    else
        selected=$(tracked_sources) || { echo "$selected"; return 1; }
    fi
    for file in $selected; do
        if printf '%s\n' "$other" | grep -qx -- "$file"; then
            continue
        fi
        for preset in $presets; do
            if grep -q "\"file\": \"$ROOT/$file\"" "build/$preset/compile_commands.json"; then
                echo "$file" >>"$LOG_DIR/.tidy-$preset"
                analysed=$((analysed + 1))
                continue 2
            fi
        done
        echo "no compile database holds $file, so clang-tidy cannot analyse it"
        missing=$((missing + 1))
    done
    for preset in $presets; do
        if [[ -s $LOG_DIR/.tidy-$preset ]]; then
            echo "== clang-tidy -p build/$preset:"
            sed 's/^/   /' "$LOG_DIR/.tidy-$preset"
            xargs -n 1 -P "$JOBS" clang-tidy --quiet -p "build/$preset" \
                <"$LOG_DIR/.tidy-$preset" || code=1
        fi
        rm -f "$LOG_DIR/.tidy-$preset"
    done
    NOTE="$analysed files"
    if [[ -z $TIDY_FILES ]]; then
        NOTE="$NOTE, not built on this host so NOT analysed: $(printf '%s\n' "$other" | paste -sd, -)"
    fi
    [[ $analysed -gt 0 && $missing -eq 0 ]] || code=1
    return "$code"
}

step_fuzz_build() { build_preset fuzz; }

# How each fuzz target is launched, its flags, ASan options and folders, is fuzz/launch.txt's,
# which the 30-minute G-3 runs read too; fuzz/README.md gives the reasons. LeakSanitizer is
# asked for on macOS there too, where ASan leaves it off, so a leaking test or fuzz target
# fails on both. Options set in ASAN_OPTIONS come after the file's, so they win.
LAUNCH=fuzz/launch.txt

# The words after the first line of fuzz/launch.txt that starts with these words.
launch_of() {
    awk -v kind="$1" -v name="${2:-}" '
        $1 == kind && (name == "" || $2 == name) {
            line = $0
            sub(/^[^ ]+ +/, "", line)
            if (name != "") sub(/^[^ ]+ +/, "", line)
            print line
            found = 1
            exit
        }
        END { exit !found }' "$LAUNCH"
}

# libFuzzer exits 0 after no runs at all if it is handed nothing to do, so the run count from
# its final stats has to be above zero.
run_fuzzer() {
    local log=$1 target=$2 row flags asan system corpus seeds max_len corpus_dir code runs
    system=Linux
    [[ $(uname -s) != Darwin ]] || system=Darwin
    if ! row=$(launch_of target "$target") || ! flags=$(launch_of flags) ||
            ! asan=$(launch_of asan_options "$system"); then
        echo "$LAUNCH has no target row for $target, no flags row or no asan_options $system"
        return 1
    fi
    read -r corpus seeds max_len <<<"$row"
    corpus_dir=build/fuzz/corpus/$corpus
    seeds=build/fuzz/fuzz-seeds/$seeds
    if [[ -z $(ls -A "$seeds" 2>/dev/null) ]]; then
        echo "no seeds in $seeds"
        return 1
    fi
    [[ $FRESH_CORPUS -eq 0 ]] || rm -rf "$corpus_dir"
    mkdir -p "$corpus_dir" build/fuzz/artifacts
    local words=()
    read -r -a words <<<"$flags"
    local args=("-max_total_time=$FUZZ_SECONDS" "-max_len=$max_len" "${words[@]}"
                -artifact_prefix=build/fuzz/artifacts/)
    [[ -z $FUZZ_SEED ]] || args+=("-seed=$FUZZ_SEED")
    ASAN_OPTIONS=$asan${ASAN_OPTIONS:+:$ASAN_OPTIONS} \
        "build/fuzz/fuzz/$target" "${args[@]}" "$corpus_dir" "$seeds"
    code=$?
    runs=$(sed -n 's/^stat::number_of_executed_units: *//p' "$log")
    NOTE="${runs:-no} runs in ${FUZZ_SECONDS}s"
    [[ $code -ne 0 || ${runs:-0} -gt 0 ]] || code=1
    return "$code"
}

step_fuzz_columns() { run_fuzzer "$1" fuzz_columns; }
step_fuzz_container() { run_fuzzer "$1" fuzz_container; }
step_fuzz_dictionary() { run_fuzzer "$1" fuzz_dictionary; }
step_fuzz_gorilla_timestamps() { run_fuzzer "$1" fuzz_gorilla_timestamps; }
step_fuzz_gorilla_xor() { run_fuzzer "$1" fuzz_gorilla_xor; }
step_fuzz_itch_frame() { run_fuzzer "$1" fuzz_itch_frame; }
step_fuzz_itch_message() { run_fuzzer "$1" fuzz_itch_message; }
step_fuzz_itch_query() { run_fuzzer "$1" fuzz_itch_query; }
step_fuzz_itch_store() { run_fuzzer "$1" fuzz_itch_store; }
step_fuzz_pfor() { run_fuzzer "$1" fuzz_pfor; }
step_fuzz_run_length() { run_fuzzer "$1" fuzz_run_length; }
step_fuzz_stream_vbyte() { run_fuzzer "$1" fuzz_stream_vbyte; }
step_fuzz_stub_store() { run_fuzzer "$1" fuzz_stub_store; }

step_coverage() {
    scripts/coverage.sh --output build/coverage/coverage.json
    local code=$?
    NOTE=$(sed -n 's/^coverage summary: //p' "$1" | tail -n 1)
    return "$code"
}

# Runs unittest files one by one with the given interpreter. A file that ran no test has
# proved nothing, so it fails. Skipped tests go in the note, and a file's failure does not
# stop the next file.
run_unittests() {
    local log=$1 python=$2 code=0 file ran skipped total=0 skips=0 output
    shift 2
    for file in "$@"; do
        echo "== $file"
        output=$("$python" -I "$file" 2>&1) || code=1
        printf '%s\n' "$output"
        ran=$(printf '%s\n' "$output" | sed -n 's/^Ran \([0-9]*\) tests\{0,1\} in .*/\1/p')
        skipped=$(printf '%s\n' "$output" | sed -n 's/.*skipped=\([0-9]*\).*/\1/p' | tail -n 1)
        if [[ ${ran:-0} -eq 0 ]]; then
            echo "$file ran no tests"
            code=1
        fi
        total=$((total + ${ran:-0}))
        skips=$((skips + ${skipped:-0}))
    done
    NOTE="$total tests"
    [[ $skips -eq 0 ]] || NOTE="$NOTE, $skips SKIPPED"
    return "$code"
}

# The guard's tests need nothing beyond the standard library, so they run here, on CI too.
step_py_scripts() {
    local all=(tests/scripts/test_*.py tests/compare/test_guard.py) wanted=() file code
    if [[ -z $PY_FILES ]]; then
        run_unittests "$1" python3 "${all[@]}"
        return
    fi
    for file in ${PY_FILES//,/ }; do
        if ! printf '%s\n' "${all[@]}" | grep -qxF -- "$file"; then
            echo "$file is not one of py-scripts' test files"
            return 1
        fi
        wanted+=("$file")
    done
    [[ ${#wanted[@]} -gt 0 ]] || { echo "--py-files names no file"; return 1; }
    run_unittests "$1" python3 "${wanted[@]}"
    code=$?
    NOTE="$NOTE, ONLY from $PY_FILES"
    return "$code"
}

# test_real_systems.py starts QuestDB and is no part of a quick check.
step_py_compare() {
    local venv=${CHECK_VENV:-.venv}
    if [[ ! -x $venv/bin/python ]]; then
        skip_step "no .venv and no CHECK_VENV, so tests/compare did not run"
        return 0
    fi
    echo "python: $venv/bin/python"
    run_unittests "$1" "$venv/bin/python" tests/compare/test_coldcache.py \
        tests/compare/test_schema.py tests/compare/test_settings.py \
        tests/compare/test_stream_guard.py tests/compare/test_system_worker.py \
        tests/compare/test_tickstore.py
    local code=$?
    NOTE="$NOTE, fast set; test_real_systems.py not run here"
    return "$code"
}

# Each validator refuses an empty list only if it is handed one, so an empty folder fails
# here. A glob with no match would otherwise reach it as a literal path.
run_validator() {
    local validator=$1 folder=$2 files=()
    local file
    for file in "$folder"/*.json; do
        [[ -f $file ]] && files+=("$file")
    done
    if [[ ${#files[@]} -eq 0 ]]; then
        echo "no results files in $folder"
        return 1
    fi
    python3 -I "$validator" "${files[@]}"
    local code=$?
    NOTE="${#files[@]} files"
    return "$code"
}

step_check_results() { run_validator scripts/check_results.py results/bench; }
step_check_compare() { run_validator scripts/check_compare.py results/compare; }
# Every results file against the code it was measured at: check_ties.py compares what each kind
# of figure builds and runs between the commit the file names and this tree, and fails on any
# difference. It exits 3 when it could compare nothing for want of git history, as in an exported
# tree, or a shallow clone that lacks a file's commit, or when a results file is not committed as
# it is, so what assembled it cannot be held to the commit that wrote it: no pass, so a skip.
step_check_ties() {
    python3 -I scripts/check_ties.py
    local code=$?
    NOTE=$(sed -n 's/^check_ties: \([0-9]* files: .*\)/\1/p' "$1" | tail -n 1)
    if [[ $code -eq 3 ]]; then
        skip_step "not judged: no history here to compare the results files' commits with,\
 or a results file to commit first"
        return 0
    fi
    return "$code"
}
# render_results.py exits 3 when every check passed but G-3's file could not be tied to the code
# it judged, for want of git history: an exported tree, or a shallow clone. That is no pass.
# --fast leaves that tie out and still compares every page with results/: any change to src/
# breaks the tie until G-3, hours of fuzzing, runs again, so the everyday check would fail on
# every such branch. The full run and CI's repo job hold it.
step_render_check() {
    local scope=()
    [[ $FAST -eq 0 ]] || scope=(--pages-only)
    python3 -I scripts/render_results.py --check ${scope[@]+"${scope[@]}"}
    local code=$?
    NOTE=$(sed -n 's/^fuzz-g3-[0-9a-f]*\.json: ok, //p' "$1" | head -n 1)
    if [[ $code -eq 3 ]]; then
        skip_step "G-3's results file could not be tied to the code it judged: no git history"
        return 0
    fi
    return "$code"
}

# Until every results file the essay reads is committed, WRITEUP.md is not rendered and the step
# cannot judge it: render_writeup.py says how many tokens wait, and that is a skip, never a pass.
step_writeup_check() {
    python3 -I scripts/render_writeup.py --check
    local code=$?
    NOTE=$(sed -n 's/^render_writeup: \(WRITEUP.md is current.*\)/\1/p' "$1" | tail -n 1)
    if [[ $code -eq 3 ]]; then
        local reason
        reason=$(sed -n 's/^render_writeup: \(not judged: .*\)/\1/p' "$1" | head -n 1)
        skip_step "WRITEUP.md ${reason:-not judged: render_writeup.py exited 3}"
        return 0
    fi
    return "$code"
}

step_actionlint() {
    local tool=${ACTIONLINT:-}
    if [[ -z $tool && -x .tools/actionlint ]]; then
        tool=.tools/actionlint
    fi
    [[ -n $tool ]] || tool=$(command -v actionlint)
    if [[ -z $tool ]] && exported_tree; then
        skip_step "actionlint is not installed here, an exported tree; CI runs it in a checkout"
        return 0
    fi
    if [[ -z $tool ]]; then
        echo "actionlint not found: run scripts/install_tools.sh actionlint"
        return 1
    fi
    if [[ ! -f .github/workflows/ci.yml ]]; then
        echo ".github/workflows/ci.yml is missing"
        return 1
    fi
    # Finds shellcheck on PATH, and checks the workflow's shell with it.
    PATH=$ROOT/.tools:$PATH "$tool" -no-color .github/workflows/*.yml
}

step_hygiene() { python3 -I scripts/check_hygiene.py; }

BEGIN=$SECONDS
TOTAL=$(printf '%s\n' "$STEPS" | wc -l | tr -d ' ')
INDEX=0

echo "compiler: $("$CXX" --version | head -n 1 | sed 's/ (.*//')"
for step in $STEPS; do
    INDEX=$((INDEX + 1))
    printf '[%s/%s] %s\n' "$INDEX" "$TOTAL" "$step"
    if [[ $QUICK -eq 1 ]] && quick_skips "$step"; then
        record "$step" SKIP - 0 "--quick"
    else
        run_step "$step" 9>&-
    fi
done

# The selected steps that did not do what the run needs of them: exactly one result each, and that
# a PASS, or a skip where --no-skips is off. A step whose result went missing counts as failed.
unmet_steps() {
    local step status
    for step in $STEPS; do
        status=$(status_of "$step")
        if [[ $status != PASS && ( $status != SKIP || $NO_SKIPS -eq 1 ) ]]; then
            printf '%s\n' "$step"
        fi
    done
}
UNMET=$(unmet_steps)

count() {
    awk -F'\t' -v status="$1" '$2 == status { n++ } END { print n + 0 }' "$SUMMARY"
}

{
    echo
    awk -F'\t' 'BEGIN { printf "%-18s %-8s %-5s %6s  %s\n", "step", "status", "exit", "time", "note" }
                { printf "%-18s %-8s %-5s %5ss  %s\n", $1, $2, $3, $4, $5 }' "$SUMMARY"
    echo
    if [[ $QUICK -eq 1 ]]; then
        echo "QUICK RUN: the sanitizers, fuzzing and coverage did NOT run."
    fi
    echo "pass $(count PASS), fail $(count FAIL), blocked $(count BLOCKED), skipped $(count SKIP)" \
         "(a skip is not a pass), wall time $((SECONDS - BEGIN))s"
    echo "logs: $LOG_DIR"
    if [[ $FAST -eq 1 ]]; then
        echo
        for step in $UNMET; do
            case $(status_of "$step") in
                BLOCKED) echo "FAILED: $step, $(needs "$step") did not pass" ;;
                *) echo "FAILED: $step, see $LOG_DIR/$step.log" ;;
            esac
        done
        [[ -n $UNMET ]] || echo "FAST CHECK PASSED"
    fi
} | tee "$LOG_DIR/summary.txt"

[[ -z $UNMET ]]
