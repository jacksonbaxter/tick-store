#!/usr/bin/env python3
"""Tests for scripts/check.sh. Run with:

    python3 -I tests/scripts/test_check_sh.py

These run the script as a user would, on the steps that need no build. Each output folder is
under the repo's gitignored build/ directory. They cover the promises a broken wrapper would
hide: a failed step gives a non-zero exit and is named, the steps after it still run, and a
skip is never counted as a pass.
"""

import fcntl
import fnmatch
import os
import re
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
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import check_fuzz  # noqa: E402
import check_hygiene  # noqa: E402
import commit_ids  # noqa: E402

SCRIPT = REPO_ROOT / "scripts" / "check.sh"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"
SCRATCH_ROOT = REPO_ROOT / "build" / "test_check_sh"
# This tree as a sync to the Linux host exports it, by the scripts' own rule: then the steps that
# tie a results file or the essay to git history skip (review R7-5).
EXPORTED = check_hygiene.exported_tree(REPO_ROOT)
NO_HISTORY = ("an exported tree has no git history, which this test reads; check.sh skips the "
              "step that would read it there")


class CheckScript(unittest.TestCase):
    def setUp(self):
        SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
        self.logs = Path(tempfile.mkdtemp(dir=SCRATCH_ROOT))
        self.addCleanup(shutil.rmtree, self.logs)
        self.env = dict(os.environ, CXX=os.environ.get("CXX", "c++"))

    def run_script(self, *arguments, env=None):
        """Always with this test's own log folder, so a test never touches a real run's logs."""
        return subprocess.run([str(SCRIPT), "--log-dir", str(self.logs), *arguments],
                              capture_output=True, text=True, env=env or self.env)

    def summary(self):
        lines = (self.logs / "summary.tsv").read_text().splitlines()
        return {line.split("\t")[0]: line.split("\t")[1] for line in lines}

    def test_missing_cxx_is_a_clear_error(self):
        env = {key: value for key, value in self.env.items() if key != "CXX"}
        done = self.run_script("--only", "hygiene", env=env)
        self.assertEqual(done.returncode, 2)
        self.assertIn("CXX is not set", done.stderr)

    def test_a_cxx_that_cannot_run_is_a_clear_error(self):
        done = self.run_script("--only", "hygiene", env=dict(self.env, CXX="no-such-compiler"))
        self.assertEqual(done.returncode, 2)
        self.assertIn("cannot be run", done.stderr)

    def test_missing_clang_tidy_is_a_clear_error(self):
        # Only what the script needs before it looks for clang-tidy.
        tools = self.logs / "tools"
        tools.mkdir()
        for tool in ("env", "bash", "dirname"):
            (tools / tool).symlink_to(shutil.which(tool))
        cxx = shutil.which(self.env["CXX"]) or self.env["CXX"]
        done = self.run_script("--only", "hygiene", env=dict(self.env, CXX=cxx, PATH=str(tools)))
        self.assertEqual(done.returncode, 2)
        self.assertIn("clang-tidy is not on PATH", done.stderr)

    def test_an_unknown_step_is_refused(self):
        done = self.run_script("--only", "no-such-step")
        self.assertEqual(done.returncode, 2)
        self.assertIn("unknown step", done.stderr)

    def test_a_bad_fuzz_budget_is_refused(self):
        done = self.run_script("--fuzz-seconds", "0")
        self.assertEqual(done.returncode, 2)

    def test_a_passing_step_exits_zero(self):
        # hygiene passes in a checkout and in an exported tree alike (review R7-5).
        done = self.run_script("--only", "hygiene")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual(self.summary(), {"hygiene": "PASS"})

    def test_quick_skips_visibly_and_says_so(self):
        done = self.run_script("--quick", "--only", "asan-test,coverage,hygiene")
        self.assertEqual(done.returncode, 0, done.stdout)
        status = self.summary()
        self.assertEqual(status["asan-test"], "SKIP")
        self.assertEqual(status["coverage"], "SKIP")
        self.assertRegex(done.stdout, r"QUICK RUN: .* did NOT run")
        self.assertRegex(done.stdout, r"pass 1, fail 0, blocked 0, skipped 3 \(a skip is not a pass")

    def test_no_skips_turns_a_skip_into_a_failure(self):
        # Review E-6: CI named py-compare, which skipped there for want of a .venv.
        env = dict(self.env, CHECK_VENV=str(self.logs / "no-such-venv"))
        done = self.run_script("--only", "py-compare", env=env)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual(self.summary(), {"py-compare": "SKIP"})
        done = self.run_script("--no-skips", "--only", "py-compare", env=env)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertEqual(self.summary(), {"py-compare": "FAIL"})
        self.assertIn("--no-skips: no .venv and no CHECK_VENV", done.stdout)

    def test_py_files_runs_only_the_named_files_and_says_so(self):
        name = "tests/scripts/test_check_roundtrip.py"
        done = self.run_script("--only", "py-scripts", "--py-files", name)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertRegex(done.stdout, rf"PASS, \d+s: \d+ tests, ONLY from {re.escape(name)}\n")
        log = (self.logs / "py-scripts.log").read_text()
        self.assertEqual(re.findall("^== (.*)$", log, re.MULTILINE), [name])

    def test_py_files_refuses_a_file_the_step_does_not_run(self):
        for name in ("tests/compare/test_schema.py", "scripts/check_ties.py", ","):
            with self.subTest(name=name):
                done = self.run_script("--only", "py-scripts", "--py-files", name)
                self.assertEqual(done.returncode, 1, done.stdout)
                self.assertEqual(self.summary(), {"py-scripts": "FAIL"})

    def test_fast_refuses_py_files(self):
        done = self.run_script("--fast", "--py-files", "tests/scripts/test_check_sh.py")
        self.assertEqual(done.returncode, 2)

    def test_no_skips_refuses_quick(self):
        done = self.run_script("--no-skips", "--quick", "--only", "render-check")
        self.assertEqual(done.returncode, 2)
        self.assertIn("--no-skips and --quick", done.stderr)

    def test_the_fuzz_launch_lives_in_fuzz_launch_txt_alone(self):
        # G-3's tie to the code names fuzz/; check.sh, where unrelated edits are frequent,
        # names no fuzz flag itself, so the 30-minute runs and the short steps share one list.
        launch = (REPO_ROOT / "fuzz" / "launch.txt").read_text()
        rows = [line.split() for line in launch.splitlines() if line.startswith("target ")]
        cmake = (REPO_ROOT / "fuzz" / "CMakeLists.txt").read_text()
        targets = sorted(re.findall(r"^tick_store_add_fuzzer\((\w+)\)", cmake, re.MULTILINE))
        self.assertEqual(sorted(row[1] for row in rows), targets)
        self.assertTrue(all(len(row) == 5 and row[4].isdigit() for row in rows), rows)
        script = SCRIPT.read_text()
        for flag in ("-rss_limit_mb", "-malloc_limit_mb", "-timeout=", "exitcode=77",
                     "leak_check_at_exit"):
            self.assertNotIn(flag, script)
        for target in targets:
            self.assertIn(f"run_fuzzer \"$1\" {target}; }}", script)

    def test_fast_picks_its_own_steps(self):
        for narrowed in (["--quick"], ["--only", "hygiene"], ["--test-regex", "Itch"]):
            done = self.run_script("--fast", *narrowed)
            self.assertEqual(done.returncode, 2, narrowed)
            self.assertIn("--fast picks its own steps", done.stderr)

    def test_fast_ends_with_what_failed_and_exits_1(self):
        # Stand-ins for the build and its tests: the build passes and builds nothing, so what
        # needs its programs fails, and every step after a failure still runs.
        tools = self.logs / "tools"
        tools.mkdir()
        for tool in ("cmake", "ctest"):
            (tools / tool).write_text(f'#!/bin/sh\necho "$@" >>"{self.logs}/{tool}.calls"\n')
            (tools / tool).chmod(0o755)
        env = dict(self.env, PATH=f"{tools}{os.pathsep}{self.env['PATH']}",
                   ACTIONLINT=str(self.logs / "no-such-actionlint"))
        # A program left by an earlier build, which this one no longer makes.
        stale = REPO_ROOT / "build" / "fast" / "tools" / "tick_query"
        stale.parent.mkdir(parents=True, exist_ok=True)
        stale.write_text("#!/bin/sh\n")
        done = self.run_script("--fast", env=env)
        self.assertEqual(done.returncode, 1, done.stdout)
        status = self.summary()
        self.assertEqual(status["dev-build"], "PASS")
        self.assertFalse(stale.exists())
        self.assertEqual(status["acceptance"], "FAIL")
        self.assertEqual(status["actionlint"], "FAIL")
        self.assertEqual(status["hygiene"], "PASS")
        self.assertNotIn("check-ties", status)
        ending = done.stdout.rstrip().rpartition("\n\n")[2].splitlines()
        self.assertEqual([line.split(",")[0].removeprefix("FAILED: ") for line in ending],
                         [step for step in status if status[step] != "PASS"])
        # Its build is its own, and its tests run on every processor.
        self.assertIn("-B build/fast", (self.logs / "cmake.calls").read_text())
        self.assertIn(f"--test-dir build/fast --output-on-failure --parallel {os.cpu_count()}",
                      (self.logs / "ctest.calls").read_text())

    def test_a_second_run_in_a_log_folder_is_refused_and_changes_nothing(self):
        (self.logs / "summary.tsv").write_text("the first run's\n")
        with (self.logs / ".lock").open("w") as first_run:
            fcntl.flock(first_run, fcntl.LOCK_EX)
            done = self.run_script("--only", "hygiene")
        self.assertEqual(done.returncode, 2, done.stdout)
        self.assertIn("another run is using", done.stderr)
        self.assertEqual((self.logs / "summary.tsv").read_text(), "the first run's\n")
        self.assertEqual(self.run_script("--only", "hygiene").returncode, 0)

    def test_a_step_whose_result_went_missing_fails_the_run(self):
        actionlint = self.logs / "actionlint"
        actionlint.write_text(f'#!/bin/sh\n: >"{self.logs}/summary.tsv"\n')
        actionlint.chmod(0o755)
        done = self.run_script("--only", "check-results,actionlint",
                               env=dict(self.env, ACTIONLINT=str(actionlint)))
        self.assertEqual(self.summary(), {"actionlint": "PASS"})
        self.assertEqual(done.returncode, 1, done.stdout)

    def test_a_skipped_acceptance_test_fails_the_step(self):
        tree = self.exported_copy()
        folder = tree / "tests" / "acceptance"
        shutil.rmtree(folder)
        folder.mkdir()
        (self.logs / "cmake").write_text("#!/bin/sh\n")
        (self.logs / "cmake").chmod(0o755)
        env = dict(self.env, PATH=f"{self.logs}{os.pathsep}{self.env['PATH']}")
        for mark, expected in (("", 0), ("@unittest.skip('later')", 1),
                               ("@unittest.expectedFailure", 1)):
            (folder / "test_one.py").write_text(
                "import unittest\nclass One(unittest.TestCase):\n"
                f"    def test_a(self): pass\n    {mark}\n"
                f"    def test_b(self): assert not {'Failure' in mark}\nunittest.main()\n")
            done = subprocess.run([str(tree / "scripts" / "check.sh"), "--log-dir",
                                   str(self.logs), "--only", "acceptance"],
                                  capture_output=True, text=True, env=env)
            self.assertEqual(done.returncode, expected, done.stdout)
        # A grep that cannot look for skips has not found that there are none.
        (folder / "test_one.py").write_text(
            "import unittest\nclass One(unittest.TestCase):\n"
            "    def test_a(self): pass\nunittest.main()\n")
        (self.logs / "grep").write_text(
            "#!/bin/sh\ncase \"$*\" in *'^OK ('*) exit 2 ;; esac\n"
            f'exec {shutil.which("grep")} "$@"\n')
        (self.logs / "grep").chmod(0o755)
        done = subprocess.run([str(tree / "scripts" / "check.sh"), "--log-dir", str(self.logs),
                               "--only", "acceptance"], capture_output=True, text=True, env=env)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("grep failed", (self.logs / "acceptance.log").read_text())

    def exported_copy(self):
        """This tree's tracked files as a sync to the Linux host exports them: no .git, and a
        COMMIT file. Under build/, so git finds the repository above it, not one of its own."""
        if check_hygiene.is_work_tree_top(REPO_ROOT):
            names = check_hygiene.tracked_files(REPO_ROOT)
        else:
            names = check_hygiene.exported_files(REPO_ROOT)
        tree = self.logs / "tree"
        for name in names:
            source = REPO_ROOT / name
            if source.is_file():
                (tree / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, tree / name)
        (tree / "COMMIT").write_text("0" * 40 + "\n")
        return tree

    def test_a_g3_file_with_no_history_to_tie_it_skips_and_fails_under_no_skips(self):
        tree = self.exported_copy()
        script = str(tree / "scripts" / "check.sh")
        done = subprocess.run([script, "--log-dir", str(self.logs), "--only", "render-check"],
                              capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual(self.summary(), {"render-check": "SKIP"})
        self.assertIn("could not be tied to the code it judged: no git history", done.stdout)
        self.assertIn("could not judge whether the fuzzed code changed after 8616263b7561",
                      (self.logs / "render-check.log").read_text())
        done = subprocess.run([script, "--no-skips", "--log-dir", str(self.logs), "--only",
                               "render-check"], capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertEqual(self.summary(), {"render-check": "FAIL"})

    def test_the_essay_with_no_history_for_its_commit_skips_and_fails_under_no_skips(self):
        # Review R7-4: in an exported tree the essay's commit tokens wait for git history, and
        # everything else on the page is held to a fresh render; that is a skip, not a pass.
        tree = self.exported_copy()
        script = str(tree / "scripts" / "check.sh")
        done = subprocess.run([script, "--log-dir", str(self.logs), "--only", "writeup-check"],
                              capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual(self.summary(), {"writeup-check": "SKIP"})
        self.assertIn("WRITEUP.md not judged: no git history here for 2 of its tokens "
                      "(commit_exceptions, measured_commit), an exported tree", done.stdout)
        done = subprocess.run([script, "--no-skips", "--log-dir", str(self.logs), "--only",
                               "writeup-check"], capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertEqual(self.summary(), {"writeup-check": "FAIL"})
        page = tree / "WRITEUP.md"
        page.write_text(page.read_text(encoding="utf-8").replace(" the ", " a ", 1),
                        encoding="utf-8")
        done = subprocess.run([script, "--log-dir", str(self.logs), "--only", "writeup-check"],
                              capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertEqual(self.summary(), {"writeup-check": "FAIL"})
        self.assertIn("differs from a fresh render outside the 2 tokens git history gives",
                      (self.logs / "writeup-check.log").read_text())

    def test_the_results_validators_pass_under_the_hosted_runners_user_name(self):
        # GitHub's hosted runners run as the user `runner`, and check_results.py's leak check
        # refuses a results file holding the user's name: CI's run 45742322238 found the word in
        # the gate file's header, which this Mac's user name never showed.
        # --pages-only checks every file and page as render-check does, but not whether G-3 ran on
        # today's code: that is the records job's question, and no user name changes its answer.
        env = dict(self.env, LOGNAME="runner", USER="runner")
        steps = ("check-results", "check-compare")
        done = self.run_script("--only", ",".join(steps), env=env)
        said = "".join((self.logs / f"{step}.log").read_text() for step in steps
                       if (self.logs / f"{step}.log").exists())
        self.assertEqual(self.summary(), dict.fromkeys(steps, "PASS"), said[-3000:])
        self.assertEqual(done.returncode, 0, done.stdout)
        done = subprocess.run([sys.executable, "-I", str(REPO_ROOT / "scripts/render_results.py"),
                               "--check", "--pages-only"], capture_output=True, text=True, env=env)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    @unittest.skipIf(EXPORTED, NO_HISTORY)
    def test_render_check_names_how_the_g3_file_is_tied(self):
        # In a checkout of this tree with the fuzzed code put back as it was at the file's commit,
        # so that a change to src/ fails the records job's render-check and not this test too.
        tree = self.exported_copy()
        (tree / "COMMIT").unlink()

        def git(*arguments):
            done = subprocess.run(["git", *arguments], cwd=tree, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)

        bare = self.logs / "history"
        git("clone", "-q", "--shared", "--no-checkout", str(REPO_ROOT), str(bare))
        git("-C", str(bare), "config", "gc.auto", "0")
        git("-C", str(bare), "config", "maintenance.auto", "false")
        (bare / ".git").rename(tree / ".git")
        git("reset", "-q")
        commit = commit_ids.Resolver(REPO_ROOT).resolve("8616263b7561").commit
        tied = (*check_fuzz.TIED_PATHS, *check_fuzz.NOT_TIED)
        git("rm", "-rfq", "--", *tied)
        git("checkout", "-q", commit, "--", *tied)
        command = [str(tree / "scripts" / "check.sh"), "--log-dir", str(self.logs), "--only",
                   "render-check"]
        done = subprocess.run(command, capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("tied: nothing fuzzed changed since 8616263b7561", done.stdout)
        with (tree / "src" / "codec" / "pfor.cpp").open("a", encoding="utf-8") as source:
            source.write("// changed\n")
        done = subprocess.run(command, capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertEqual(self.summary(), {"render-check": "FAIL"})
        self.assertIn("the fuzzed code changed after 8616263b7561, the file's commit: "
                      "src/codec/pfor.cpp", (self.logs / "render-check.log").read_text())

    def test_results_files_with_no_history_to_tie_them_skip_and_fail_under_no_skips(self):
        # An exported tree has no history to compare the results files' commits with: the
        # step says so, is no pass, and fails where every step must run.
        script = str(self.exported_copy() / "scripts" / "check.sh")
        done = subprocess.run([script, "--log-dir", str(self.logs), "--only", "check-ties"],
                              capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual(self.summary(), {"check-ties": "SKIP"})
        self.assertIn("not judged: no history here", done.stdout)
        self.assertIn("not judged: no history here: measured at",
                      (self.logs / "check-ties.log").read_text())
        done = subprocess.run([script, "--no-skips", "--log-dir", str(self.logs), "--only",
                               "check-ties"], capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertEqual(self.summary(), {"check-ties": "FAIL"})

    def workflow_runs(self, text=None):
        """The workflow's check.sh command lines: every line that names it outside a comment,
        however it is called (review RP-15)."""
        text = WORKFLOW.read_text() if text is None else text
        code = (re.sub(r"(^|\s)#.*", "", line).strip() for line in text.splitlines())
        return [line for line in code if "scripts/check.sh" in line]

    def test_the_workflow_runs_every_step_it_names(self):
        runs = self.workflow_runs()
        self.assertTrue(runs)
        for run in runs:
            self.assertIn("--no-skips", run)
            self.assertNotIn("--quick", run)

    def test_check_sh_is_found_however_a_step_calls_it(self):
        text = ("# scripts/check.sh is named here only in a comment\n"
                "        run: |\n"
                "          bash scripts/check.sh --only hygiene\n"
                "          ./scripts/check.sh --only actionlint  # and here after one\n")
        self.assertEqual(self.workflow_runs(text), ["bash scripts/check.sh --only hygiene",
                                                    "./scripts/check.sh --only actionlint"])

    def test_the_workflow_makes_the_environment_py_compare_needs(self):
        text = WORKFLOW.read_text()
        step = re.search(r"- name: [^\n]*\n\s+if: matrix\.check\.name == 'repo'\n"
                         r"\s+run: \|\n((?:\s{10,}\S[^\n]*\n)+)", text)
        self.assertIsNotNone(step, "no step of the repo job makes the .venv")
        commands = step[1]
        self.assertIn("-m venv .venv", commands)
        self.assertIn("--require-hashes", commands)
        self.assertIn("-r compare/requirements.lock", commands)
        # Review RP-16: wheels only, since a source build's own requirements are fetched
        # unhashed.
        self.assertIn("--only-binary=:all:", commands)

    def test_the_workflow_checks_out_the_history_g3s_tie_needs(self):
        # actions/checkout fetches one commit by default, and G-3's file judges an older one.
        text = WORKFLOW.read_text()
        checkouts = re.findall(r"- uses: actions/checkout@\S+.*\n((?:\s{8,}\S[^\n]*\n)*)", text)
        self.assertTrue(checkouts)
        for block in checkouts:
            self.assertRegex(block, r"\n\s+fetch-depth: 0\n")

    def test_every_step_is_run_by_the_workflow(self):
        listed = subprocess.run([str(SCRIPT), "--list"], capture_output=True, text=True,
                                env=self.env)
        self.assertEqual(listed.returncode, 0, listed.stderr)
        steps = listed.stdout.split()
        self.assertTrue(steps)
        named = set()
        for listed in re.findall(r'only: "([a-z0-9,-]+)"', WORKFLOW.read_text()):
            named.update(listed.split(","))
        # A build is named by the steps that need it, and check.sh adds it.
        tests = {step for step in steps if not step.endswith("-build")}
        self.assertEqual(sorted(tests - named), [])

    # The fixed grid's, the named seeds' and their scalar-capped tests re-run the fuzz oracles
    # on fixed inputs: the unit and asan-ubsan steps run them all on each host, and the tsan
    # step and scripts/coverage.sh leave them out, FuzzOracles and the rest still in.
    RERUNS = ("Grid/OracleGrid.PassTheWholeCheck/ranked_pfor_none_scaled_1048576",
              "FuzzRegression/BoundSeeds.PassTheWholeCheck/pfor",
              "FuzzRegression/BoundSeeds.CountWhatTheTableGivesThem/run_length",
              "simd_capped_to_scalar_bound_seed_pfor", "simd_capped_to_scalar_bound_seeds")
    KEPT = ("FuzzOracles.PassEveryCutAndFlipOfAnItchStore", "simd_capped_to_scalar_fuzz_oracles",
            "FuzzRegression.PforCrashersStayFixed", "simd_capped_to_scalar_store",
            "simd_capped_to_scalar_partition", "ItchStoreCorrupt.StoreSectionFields")

    def test_only_the_tsan_step_leaves_out_the_oracle_reruns(self):
        # cmake and ctest stand-ins that record how each test step calls ctest.
        tools = self.logs / "tools"
        tools.mkdir()
        calls = self.logs / "calls"
        for tool, says in (("cmake", ""), ("ctest", "100% tests passed, 0 tests failed out of 1")):
            (tools / tool).write_text(f'#!/bin/sh\nfor a in "$@"; do printf \'%s\\n\' "$a"; '
                                      f'done >>"{calls}.{tool}"\necho >>"{calls}.{tool}"\n'
                                      f'echo "{says}"\n')
            (tools / tool).chmod(0o755)
        env = dict(self.env, PATH=f"{tools}{os.pathsep}{self.env['PATH']}")
        done = self.run_script("--only", "dev-test,asan-test,tsan-test", env=env)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        runs = {}
        for run in Path(f"{calls}.ctest").read_text().split("\n\n"):
            arguments = run.splitlines()
            if not arguments:
                continue
            runs[arguments[arguments.index("--preset") + 1]] = arguments
        self.assertEqual(sorted(runs), ["asan-ubsan", "dev", "tsan"])
        for preset in ("dev", "asan-ubsan"):
            self.assertNotIn("-E", runs[preset], preset)
        left_out = runs["tsan"][runs["tsan"].index("-E") + 1]
        for name in self.RERUNS:
            self.assertRegex(name, left_out)
        for name in self.KEPT:
            self.assertNotRegex(name, left_out)

    def test_coverage_leaves_out_the_oracle_reruns(self):
        script = (REPO_ROOT / "scripts" / "coverage.sh").read_text()
        self.assertIn('"$BINARY" --gtest_filter="$FILTER"', script)
        gtest_filter = re.search(r"^FILTER='([^']*)'$", script, re.MULTILINE)[1]
        self.assertTrue(gtest_filter.startswith("-"), gtest_filter)
        patterns = gtest_filter[1:].split(":")
        left_out = lambda name: any(fnmatch.fnmatchcase(name, p) for p in patterns)  # noqa: E731
        for name in self.RERUNS[:3]:
            self.assertTrue(left_out(name), name)
        for name in self.KEPT:
            self.assertFalse(left_out(name), name)


if __name__ == "__main__":
    unittest.main()
