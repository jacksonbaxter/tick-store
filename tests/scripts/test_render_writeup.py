#!/usr/bin/env python3
"""Tests for scripts/render_writeup.py. Run with:

    python3 -I tests/scripts/test_render_writeup.py

Each test builds a small tree of its own under the repo's gitignored build/ directory: a
template, a figure list, a targets file, a results file and a source file with a constant, and
runs the script on it as check.sh does. Each refusal is shown on a tree that differs from a good
one in one place, and so are the two rules the page lives by: a hand-edited figure fails --check,
and a tree whose results are not all committed is not judged, which check.sh reports as a skip and
fails under --no-skips. Forms computes each of the figure list's expressions on a document whose
answer is worked out here in plain Python, so an operator swapped, inverted or dropped changes a
value a test holds; Verdicts holds render_results.py's verdict code on hand-built parts, apart
from either renderer.
"""

import ast
import copy
import hashlib
import importlib.util
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import types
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
SCRIPT = REPO_ROOT / "scripts" / "render_writeup.py"
SCRATCH_ROOT = REPO_ROOT / "build" / "test_render_writeup"
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import check_hygiene  # noqa: E402

_SPEC = importlib.util.spec_from_file_location("render_writeup", SCRIPT)
RENDER = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(RENDER)
RESULTS_CODE = RENDER.render_results

COMMIT = "0123456789ab" + "c" * 28
RESULT = "results/bench/macOS-demo-0123456789ab.json"
SOURCE = "include/demo.hpp"
CONSTANT = "inline constexpr std::size_t kHeaderSize = 16;\n"
# Words enough for the essay's range, with no number in them.
FILLER = " ".join(["the store keeps each stock's records together"] * 400) + "."
OPENING = """The demo decodes at {{speed}} on the M4, against a bar of {{bar:t1}}, and the target
is {{verdict:t1}}.
It ran {{count}} times on ITCH 5.0, at commit `{{measured_commit}}`{{commit_exceptions}}.
Its header takes {{code:header}} bytes ([results]({{path:demo}}))."""

TEMPLATE = f"""# A demo essay

{OPENING}
<!-- a note for whoever edits this, with a 99 in it -->

## Method

{FILLER}
"""

FIGURES = {
    "schema": RENDER.SCHEMA,
    "not_results": [{"text": "ITCH 5.0", "why": "the feed's version",
                     "in": ["times on ITCH 5.0, at"]}],
    "factors": [{"value": 0.001, "why": "microseconds to milliseconds"}],
    "kinds": {"demo": {"what": "the demo benchmark",
                       "files": {"macOS": "results/bench/macOS-demo-*.json"}}},
    "figures": {
        "speed": {"what": "the demo's median on the M4",
                  "target": {"id": "T-1", "host": "macOS", "part": "demo"}, "format": "{:.2f}"},
        "count": {"what": "the demo's runs on the M4", "kind": "demo", "host": "macOS",
                  "value": {"path": ["runs"]}, "format": "{:,}"},
        "path:demo": {"what": "the demo's file", "kind": "demo", "host": "macOS", "path": True},
        "code:header": {"what": "the header's bytes", "format": "{:d}", "value": {"constant": {
            "source": SOURCE,
            "pattern": r"^inline constexpr std::size_t kHeaderSize = (\d+);$"}}},
        "bar:t1": {"what": "T-1's target", "bar": {"id": "T-1", "host": "macOS"},
                   "format": "{:.1f}"},
        "verdict:t1": {"what": "T-1's verdict on the M4", "verdict": {"id": "T-1",
                                                                      "host": "macOS"}},
        "measured_commit": {"what": "the commit the figures were measured at",
                            "measured_commit": True},
        "commit_exceptions": {"what": "the files measured elsewhere", "commit_exceptions": True},
    },
}

TARGETS = {"rows": [{
    "id": "T-1", "host": "macOS", "target": {"at_most": 2.5}, "digits": 2, "unit": " ms",
    "judged": "the demo's median",
    "parts": [{"label": "demo", "file": "results/bench/macOS-demo-*.json",
               "value": {"div": [{"path": ["median_us"]}, 1000]}}]}]}

RESULTS = {"header": {"commit": COMMIT}, "median_us": 1234.5, "runs": 30}


class Tree(unittest.TestCase):
    def setUp(self):
        SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
        self.root = Path(tempfile.mkdtemp(dir=SCRATCH_ROOT))
        self.addCleanup(shutil.rmtree, self.root)
        self.figures = copy.deepcopy(FIGURES)
        self.targets = copy.deepcopy(TARGETS)
        self.write("docs/writeup/WRITEUP.template.md", TEMPLATE)
        self.write(RESULT, json.dumps(RESULTS))
        self.write(SOURCE, "// demo\n" + CONSTANT)
        self.save()

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def save(self):
        self.write("docs/writeup/figures.json", json.dumps(self.figures, indent=1))
        self.write("scripts/targets.json", json.dumps(self.targets))

    def edit(self, name, old, new):
        path = self.root / name
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    def insert(self, text):
        """Put a paragraph into the template before its Method section."""
        self.edit("docs/writeup/WRITEUP.template.md", "## Method", text + "\n\n## Method")

    def figure(self, name, entry):
        self.figures["figures"][name] = entry
        self.save()

    def run_script(self, *arguments):
        return subprocess.run([sys.executable, "-I", str(SCRIPT), "--root", str(self.root),
                               *arguments], capture_output=True, text=True)

    def refused(self, *needles, arguments=("--check",)):
        done = self.run_script(*arguments)
        self.assertEqual(done.returncode, RENDER.EXIT_REFUSED, done.stdout + done.stderr)
        for needle in needles:
            self.assertIn(needle, done.stderr)
        return done

    def renders(self):
        done = self.run_script()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return self.page()

    def page(self):
        return (self.root / "WRITEUP.md").read_text(encoding="utf-8")

    def rendered(self):
        return RENDER.render(self.root)


class Renders(Tree):
    def test_a_draft_never_writes_the_page(self):
        # Review C2: --draft writes the draft and leaves the page as it was, also when every
        # token resolves.
        draft = self.root / "draft.md"
        done = self.run_script("--draft", str(draft))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("The demo decodes at 1.23 ms", draft.read_text(encoding="utf-8"))
        self.assertFalse((self.root / "WRITEUP.md").exists())
        self.renders()
        before = self.page()
        self.edit("docs/writeup/WRITEUP.template.md", "## Method", "Drafted.\n\n## Method")
        self.assertEqual(self.run_script("--draft", str(draft)).returncode, 0)
        self.assertIn("Drafted.", draft.read_text(encoding="utf-8"))
        self.assertEqual(self.page(), before)

    def test_a_tree_whose_tokens_resolve_renders_a_page_check_calls_current(self):
        page = self.renders()
        self.assertIn("The demo decodes at 1.23 ms on the M4, against a bar of ≤ 2.5 ms, and "
                      "the target\nis met.", page)
        self.assertIn("It ran 30 times on ITCH 5.0, at commit `0123456789ab`.", page)
        self.assertIn(f"Its header takes 16 bytes ([results]({RESULT})).", page)
        self.assertNotIn("a note for whoever edits this", page)
        self.assertTrue(page.endswith(RENDER.MARKER + "\n"))
        done = self.run_script("--check")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("WRITEUP.md is current: 8 tokens", done.stdout)

    def test_a_hand_edited_number_in_the_page_fails_check(self):
        self.renders()
        self.edit("WRITEUP.md", "decodes at 1.23 ms", "decodes at 1.22 ms")
        done = self.run_script("--check")
        self.assertEqual(done.returncode, RENDER.EXIT_STALE)
        self.assertIn("WRITEUP.md differs from a fresh render", done.stderr)

    def test_a_page_left_behind_by_a_new_result_fails_check(self):
        self.renders()
        self.write(RESULT, json.dumps(dict(RESULTS, median_us=2000.0)))
        self.assertEqual(self.run_script("--check").returncode, RENDER.EXIT_STALE)

    def test_check_with_every_token_resolved_and_no_page_fails(self):
        done = self.run_script("--check")
        self.assertEqual(done.returncode, RENDER.EXIT_STALE)
        self.assertIn("every token resolves, and there is no WRITEUP.md", done.stderr)

    def test_a_file_measured_again_with_a_new_commit_in_its_name_still_resolves(self):
        (self.root / RESULT).unlink()
        self.write("results/bench/macOS-demo-fedcba987654.json",
                   json.dumps(dict(RESULTS, header={"commit": "fedcba987654" + "0" * 28})))
        page = self.renders()
        self.assertIn("(results/bench/macOS-demo-fedcba987654.json)", page)
        self.assertIn("at commit `fedcba987654`.", page)

    def test_the_verdict_is_render_results_own_code(self):
        # The token's word is what render_results.verdict_class says of the parts that
        # render_results.judged_parts judges, so the essay and the Targets block cannot differ.
        original = RESULTS_CODE.verdict_class
        seen = []

        def verdict_class(parts):
            seen.append([part[:3] for part in parts])
            return "the targets block's word"

        RESULTS_CODE.verdict_class = verdict_class
        try:
            rendered = self.rendered()
        finally:
            RESULTS_CODE.verdict_class = original
        self.assertEqual(rendered.values["verdict:t1"], "the targets block's word")
        self.assertEqual(seen[0], [("demo", "1.23 ms", True)])

    def test_a_missed_target_is_shown_missed(self):
        self.write(RESULT, json.dumps(dict(RESULTS, median_us=3000.0)))
        self.assertIn("the target\nis missed.", self.renders())

    def test_a_draft_is_never_the_page(self):
        done = self.run_script("--draft", str(self.root / "WRITEUP.md"))
        self.assertEqual(done.returncode, RENDER.EXIT_REFUSED)
        self.assertIn("--draft is never the page", done.stderr)

    def test_the_target_figure_follows_its_row(self):
        # Review WD-6: the measured figure is read through the row, at its scale and in its
        # unit, so a target restated in targets.json moves the figure beside its bar.
        self.targets["rows"][0]["parts"][0]["value"] = {"div": [{"path": ["median_us"]}, 1024]}
        self.targets["rows"][0]["unit"] = " ticks"
        self.save()
        page = self.renders()
        self.assertIn("decodes at 1.21 ticks on the M4, against a bar of ≤ 2.5 ticks", page)


class Refuses(Tree):
    def test_a_sentence_saying_a_write_is_faster_than_a_disk_read_clock(self):
        # Group 3, ruling 3: ArcticDB's input was not resident when its write's clock started,
        # so no sentence of the page may say tick-store writes faster than it.
        start = {"files": ["cols"], "pages": 10, "resident_pages": 1,
                 "made_ready": {"what": "nothing"}}
        system = {"headline_variant": "h", "variants": {"h": {"classes": {"B": {"write": {
            "detail": {"input_at_clock_start": start}}}}}}}
        self.write("results/compare/Linux-day-fedcba987654.json", json.dumps(
            {"header": {"host": "Linux"}, "systems": {"tickstore": {}, "arcticdb": system}}))
        self.edit("docs/writeup/WRITEUP.template.md", "## Method",
                  "It writes the day faster than ArcticDB.\n\n## Method")
        self.refused("says a write is 'faster' than ArcticDB's, whose clock holds its disk reads")

    def test_a_faster_write_sentence_wrapped_across_lines(self):
        # render_results.py reads a page's wrapped sentence whole; the essay is read the same way.
        start = {"files": ["cols"], "pages": 10, "resident_pages": 1,
                 "made_ready": {"what": "nothing"}}
        system = {"headline_variant": "h", "variants": {"h": {"classes": {"B": {"write": {
            "detail": {"input_at_clock_start": start}}}}}}}
        self.write("results/compare/Linux-day-fedcba987654.json", json.dumps(
            {"header": {"host": "Linux"}, "systems": {"tickstore": {}, "arcticdb": system}}))
        self.edit("docs/writeup/WRITEUP.template.md", "## Method",
                  "It writes the day\nfaster than ArcticDB.\n\n## Method")
        self.refused("says a write is 'faster' than ArcticDB's, whose clock holds its disk reads")

    def test_an_unknown_token(self):
        self.insert("{{nowhere}}")
        self.refused("the template's {{nowhere}} is not in the figure list")

    def test_a_stray_brace_pair(self):
        self.insert("{{not a token}}")
        self.refused("which is no token")

    def test_an_unused_entry(self):
        self.figure("spare", dict(self.figures["figures"]["count"]))
        self.refused("the figure list's 'spare' is used nowhere in the template")

    def test_a_helper_no_entry_uses(self):
        self.figure("spare", dict(self.figures["figures"]["count"], helper=True))
        self.refused("helper 'spare' is used by no entry")

    def test_a_helper_in_the_template(self):
        self.figures["figures"]["count"]["helper"] = True
        self.figure("twice_count", {"what": "the runs on the M4", "value": {"figure": "count"},
                                    "format": "{:,}", "helper": True})
        self.refused("helper 'count' is in the template")

    def test_a_kind_that_matches_two_files(self):
        self.write("results/bench/macOS-demo-fedcba987654.json", json.dumps(RESULTS))
        # The render's own lookup must refuse, naming the token: the verdict's read through
        # render_results refuses too, and alone would hide a render that took the first file.
        self.refused("results/bench/macOS-demo-*.json matches 2 files", ", and a token reads one")

    def test_a_kind_named_by_a_commit(self):
        self.figures["kinds"]["demo"]["files"]["macOS"] = RESULT
        self.save()
        self.refused("names the commit '0123456789ab'", "name the kind with * in its place")

    def test_a_kind_named_by_a_commit_prefix_or_folder_or_leaving_results(self):
        # Review WD-9: a prefix of a commit beside the *, a commit in a folder, a second glob, a
        # path out of results/: each could pick an old file over a new one, or no result.
        for pattern, needle in (
                ("results/bench/macOS-demo-012345*.json", "has a * other than one in place"),
                ("results/bench/macOS-demo-0123456*.json", "has a * other than one in place"),
                ("results/0123456789ab/macOS-demo-*.json", "names a commit or a glob in a folder"),
                ("results/bench/*/macOS-demo-*.json", "names a commit or a glob in a folder"),
                ("results/../WRITEUP.md", "leaves results/"),
                ("results/bench/macOS-demo-?.json", "leaves results/ or uses a glob"),
                ("docs/macOS-demo-*.json", "is not a pattern under results/"),
                ("results/bench/macOS-*-demo-*.json", "has a * other than one in place")):
            with self.subTest(pattern=pattern):
                self.figures["kinds"]["demo"]["files"]["macOS"] = pattern
                self.save()
                self.refused(needle)

    def test_a_day_in_a_name_is_no_commit(self):
        RENDER.check_pattern("day", "results/roundtrip-12302019-*.json")
        RENDER.check_pattern("day", "results/store-size-12302019.json")

    def test_the_list_naming_its_page_template_or_targets(self):
        # Review WD-10: the page, the template and the targets are fixed in the script.
        for key, value in (("page", "docs/OTHER.md"), ("template", "docs/other.template.md"),
                           ("targets", "scripts/other.json")):
            with self.subTest(key=key):
                figures = dict(self.figures, **{key: value})
                self.write("docs/writeup/figures.json", json.dumps(figures))
                self.refused(f"the figure list names its {key}")

    def test_a_kind_with_no_file_on_the_host(self):
        self.figures["figures"]["count"]["host"] = "Linux"
        self.save()
        self.refused("kind 'demo' has no file on the host 'Linux'")

    def test_an_unknown_kind(self):
        self.figures["figures"]["count"]["kind"] = "nowhere"
        self.save()
        self.refused("{{count}}: no kind 'nowhere' in the figure list")

    def test_a_pending_kind_with_no_reason(self):
        self.figures["kinds"]["later"] = {"what": "a file to come", "pending": ""}
        self.figure("count", dict(self.figures["figures"]["count"], kind="later", host="any"))
        self.refused("kind 'later': pending with no reason")

    def test_a_kind_that_says_nothing_of_its_files(self):
        del self.figures["kinds"]["demo"]["what"]
        self.save()
        self.refused("kind 'demo' says nothing of what its files are")

    def test_an_entry_that_says_nothing_of_itself(self):
        del self.figures["figures"]["count"]["what"]
        self.save()
        self.refused("{{count}}: its entry says nothing of what it is")

    def test_an_entry_with_no_value(self):
        del self.figures["figures"]["count"]["value"]
        self.save()
        self.refused("{{count}}: its entry gives no value, bar, target, verdict or path")

    def test_a_figure_computed_from_itself(self):
        self.figure("count", dict(self.figures["figures"]["count"],
                                  value={"add": [{"figure": "count"}, {"path": ["runs"]}]}))
        self.refused("{{count}} is computed from itself")

    def test_an_unreadable_figure_list_or_results_file(self):
        self.write(RESULT, "{not json")
        self.refused("cannot read results/bench/macOS-demo-0123456789ab.json")
        self.write("docs/writeup/figures.json", "{not json")
        self.refused("cannot read docs/writeup/figures.json")

    def test_a_list_of_another_schema(self):
        self.figures["schema"] = "tick-store-writeup-figures-1"
        self.save()
        self.refused("is not a tick-store-writeup-figures-2 figure list")

    def test_a_value_outside_its_format(self):
        self.write(RESULT, json.dumps(dict(RESULTS, runs=30.5)))
        self.refused("{{count}}: 30.5 is not a whole number, and {:,} writes one")

    def test_text_where_a_number_goes(self):
        self.write(RESULT, json.dumps(dict(RESULTS, runs="many")))
        self.refused("{{count}}: 'many' is not a number to write as {:,}")

    def test_an_unknown_format_and_a_scale_on_a_whole_number(self):
        self.figures["figures"]["count"]["format"] = "{:x}"
        self.save()
        self.refused("{{count}}: '{:x}' is no format")
        self.figures["figures"]["count"].update(format="{:,}", scale=0.001)
        self.save()
        self.refused("a whole-number format {:,} takes no scale")

    def test_a_number_that_is_not_finite(self):
        self.figure("count", dict(self.figures["figures"]["count"], format="{:.1f}",
                                  value={"div": [{"path": ["runs"]}, {"path": ["zero"]}]}))
        self.write(RESULT, json.dumps(dict(RESULTS, zero=0.0)))
        self.refused("division by zero")
        self.write(RESULT, json.dumps(dict(RESULTS, runs=float("inf"))))
        self.figure("count", dict(self.figures["figures"]["count"], value={"path": ["runs"]}))
        self.refused("is not a finite number")

    def test_a_field_the_file_does_not_have(self):
        self.write(RESULT, json.dumps({"header": {"commit": COMMIT}, "median_us": 1.0}))
        self.refused("{{count}}: no 'runs' on the path")

    def test_a_typed_number_in_the_template(self):
        self.insert("It ran 12 times.")
        self.refused("the template types the number '12' by hand")

    def test_a_typed_number_in_a_table(self):
        self.insert("| What | Bar |\n|---|---|\n| demo | 2.5 ms |")
        self.refused("the template types the number '2.5' by hand")

    def test_a_number_in_words(self):
        # Review WD-3: a result written in words is a typed number.
        for words in ("It ran four times as long.", "It took half the time.",
                      "It ran twice.", "It read a million values.", "It ran one pass.",
                      "It ran an order of magnitude longer."):
            with self.subTest(words=words):
                self.setUp()
                self.insert(words)
                self.refused("counts with")

    def test_a_multiplier_or_a_numeral_that_is_not_a_digit(self):
        # Review WD-17: "x3" passed as a name, and "½", "²" and "Ⅻ" as letters.
        for text, number in (("It ran x3 longer.", "x3"), ("It ran ×3 longer.", "3"),
                             ("It took ½ the time.", "½"), ("It grew as n².", "²"),
                             ("It ran Ⅻ times.", "Ⅻ")):
            with self.subTest(text=text):
                self.setUp()
                self.insert(text)
                self.refused(f"the template types the number {number!r} by hand")

    def test_digits_in_a_name_are_no_number(self):
        self.insert("On the M4 with AVX2 off, Q1 ran.")
        self.renders()

    def test_a_non_result_with_no_reason_or_no_place(self):
        self.figures["not_results"][0]["why"] = ""
        self.save()
        self.refused("'ITCH 5.0' is kept out of the number check with no reason")
        self.figures["not_results"][0].update(why="the feed's version", **{"in": []})
        self.save()
        self.refused("'ITCH 5.0' names no place it may appear")

    def test_a_non_result_the_template_does_not_hold_where_declared(self):
        self.figures["not_results"].append({"text": "2019", "why": "a year",
                                            "in": ["the year 2019"]})
        self.save()
        self.refused("'2019' is declared in 'the year 2019', which the template holds 0 times")

    def test_a_non_result_used_outside_its_place(self):
        # Review WD-14: a declared text is taken out only where it is declared.
        self.figures["not_results"].append({"text": "2018", "why": "the processor's year",
                                            "in": ["made in 2018"]})
        self.save()
        self.insert("The processor was made in 2018. Its slowest query took 2018 seconds.")
        self.refused("'2018' appears outside the places declared for it")

    def test_a_non_result_shaped_like_a_result(self):
        for text in ("15 GB of memory", "within 5% of the best", "2.5 ms", "3 times"):
            with self.subTest(text=text):
                self.setUp()
                self.figures["not_results"].append({"text": text, "why": "a fact",
                                                    "in": [f"has {text} here"]})
                self.save()
                self.insert(f"It has {text} here.")
                self.refused(f"not_results: {text!r} holds a number with a unit")

    def test_a_non_result_declared_where_it_occurs_twice(self):
        self.figures["not_results"].append({"text": "2018", "why": "the processor's year",
                                            "in": ["in 2018"]})
        self.save()
        self.insert("Made in 2018. Sold in 2018.")
        self.refused("'2018' is declared in 'in 2018', which the template holds 2 times")

    def test_tokens_side_by_side_or_against_a_digit(self):
        # Review WD-17: two tokens or a token and a digit print as one number.
        for text in ("It ran {{count}}{{count}} times.", "It ran {{count}}0 times."):
            with self.subTest(text=text):
                self.setUp()
                self.insert(text)
                self.refused("which prints as one number")

    def test_a_character_reference(self):
        for text in ("It took &#x33; s.", "It took &#51; s.", "It took &frac12; s."):
            with self.subTest(text=text):
                self.setUp()
                self.insert(text)
                self.refused("the character reference")

    def test_a_changed_constant_fails_check(self):
        self.renders()
        self.edit(SOURCE, "kHeaderSize = 16;", "kHeaderSize = 20;")
        self.assertEqual(self.run_script("--check").returncode, RENDER.EXIT_STALE)

    def test_a_constant_that_changed_form(self):
        self.edit(SOURCE, CONSTANT, "inline constexpr std::size_t kHeaderSize{16};\n")
        self.refused("matches 0 lines of code in include/demo.hpp, not one: the constant moved "
                     "or changed form")

    def test_a_constant_that_moved(self):
        (self.root / SOURCE).unlink()
        self.write("include/other.hpp", CONSTANT)
        self.refused("{{code:header}}: cannot read include/demo.hpp")

    def test_a_constant_found_twice(self):
        self.write(SOURCE, CONSTANT + "// and\n" + CONSTANT)
        self.refused("matches 2 lines of code in include/demo.hpp")

    def test_a_constant_read_from_a_comment(self):
        # Review WD-13: a size is read from code, never from a comment that says it.
        self.write(SOURCE, "// " + CONSTANT + "/*\n" + CONSTANT + "*/\n")
        self.refused("matches 0 lines of code in include/demo.hpp")

    def test_a_constant_still_to_be_merged_waits_and_then_must_drop_its_wait(self):
        self.figures["figures"]["code:header"]["value"]["constant"]["until"] = (
            "the header's change is merged")
        self.save()
        self.write(SOURCE, "// demo\n")
        done = self.run_script("--check")
        self.assertEqual(done.returncode, RENDER.EXIT_UNJUDGED, done.stdout + done.stderr)
        self.assertIn("code (a merge) 1", done.stdout)
        self.write(SOURCE, CONSTANT)
        self.refused("now matches in include/demo.hpp, and its entry still waits")

    def test_a_verdict_part_the_row_does_not_have(self):
        self.figures["figures"]["verdict:t1"]["verdict"]["parts"] = ["elsewhere"]
        self.save()
        self.refused("{{verdict:t1}}: no part ['elsewhere'] in ['demo']")

    def test_a_target_row_that_is_not_one(self):
        self.targets["rows"].append(copy.deepcopy(self.targets["rows"][0]))
        self.save()
        self.refused("no one target row T-1 on macOS")

    def test_a_path_its_file_lists_as_not_established(self):
        # Review DX-6, DX-7: a diagnostic summary lists what its raw output could not show; a
        # token that reads it is refused, one that reads around it is not.
        self.figures["figures"]["count"]["value"] = {"path": ["items", {"name": "a"}, "runs"]}
        self.save()
        items = {"items": [{"name": "a", "runs": 30}, {"name": "b", "runs": 99}]}
        reason = {"what": "the kernels each level ran", "why": "an answer gives no kernel_runs"}
        self.write(RESULT, json.dumps(dict(RESULTS, **items, not_established=[
            dict(reason, path=["items", {"name": "b"}])])))
        self.renders()
        self.write(RESULT, json.dumps(dict(RESULTS, **items, not_established=[
            dict(reason, path=["items", {"name": "a"}])])))
        self.refused("{{count}} reads ['items', {'name': 'a'}, 'runs'], and its file says the "
                     "kernels each level ran is not established there: an answer gives no "
                     "kernel_runs")
        # A file-wide entry covers every token of the file.
        self.write(RESULT, json.dumps(dict(RESULTS, **items, not_established=[
            dict(reason, path=[])])))
        self.refused("{{count}} reads", "is not established there")
        self.write(RESULT, json.dumps(dict(RESULTS, **items, not_established={"x": 1})))
        self.refused("its file's not_established is no list of entries each with a path")

    def test_an_essay_too_short(self):
        self.edit("docs/writeup/WRITEUP.template.md", FILLER, "Short.")
        self.refused("outside its 2,500 to 4,060")

    def test_an_essay_too_long(self):
        self.edit("docs/writeup/WRITEUP.template.md", FILLER, FILLER + "\n\n" + FILLER)
        self.refused("outside its 2,500 to 4,060")

    def test_the_word_count_is_wc_s_count_of_the_page(self):
        # Review R4-D: the bound is held on the count a reader makes with macOS's wc -w in the
        # C locale, so a comment, a table's pipes and rule, a mark standing alone and the
        # generated line all count.
        self.assertEqual(RENDER.word_count("A b.\n<!-- c d e -->\n| x | y |\n|---|---|\n"),
                         13)
        self.assertEqual(RENDER.word_count("a \u2020 ; b\u00a0c\t1,2\n"), 5)
        # Review R7-2: the wc -w on GitHub's ubuntu-24.04 runner counted this page one word
        # fewer, its one run with no printable ASCII character being a "\u2264" standing alone.
        # So the host's wc is asked whether it counts that mark, and held to its kind's count:
        # word_count where it does, ascii_wc_count, every run holding a printable ASCII
        # character, where it does not. ascii_wc_count is a reading of that one count; the probe
        # asks one question, so a wc of another kind that answers it alike is held to the same
        # count, and the page's count must then equal it (review R8-4).
        self.assertEqual(RENDER.ascii_wc_count("a \u2020 ; b\u00a0c\t1,2\n"), 4)
        self.assertEqual(RENDER.ascii_wc_count("\u2264 \u2020\u2021 a\u2264 \u2264; ~\n"), 3)

        def wc(text):
            done = subprocess.run(["wc", "-w"], input=text.encode("utf-8"), capture_output=True,
                                  env=dict(os.environ, LC_ALL="C"))
            self.assertEqual(done.returncode, 0, done.stderr)
            return int(done.stdout.split()[0])
        counts_a_mark = {3: True, 2: False}.get(wc("a \u2264 b\n"))
        self.assertIsNotNone(counts_a_mark, "wc -w counts \"a \u2264 b\" as neither 3 nor 2")
        page = self.renders()
        self.assertEqual(RENDER.word_count(page) - RENDER.ascii_wc_count(page), 1)
        kind = RENDER.word_count if counts_a_mark else RENDER.ascii_wc_count
        self.assertEqual(kind(page), wc(page), kind.__name__)
        self.assertIn(f"{RENDER.word_count(page):,} words", self.run_script("--check").stdout)

    def test_a_page_macos_wc_counts_otherwise_in_a_utf8_locale(self):
        # Review C2: macOS's wc -w in a UTF-8 locale ends a word at a byte 0xA0, the last byte
        # of a no-break space and of a dagger, so the page holds neither before a non-space.
        for text, posix, utf8 in (("a\u00a0b", 1, 2), ("a \u2020; b", 3, 4), ("a \u2020 b", 3, 3),
                                  ("a \u2021; b", 3, 3), ("\u0800", 1, 2)):
            self.assertEqual((RENDER.word_count(text), RENDER.utf8_wc_count(text)),
                             (posix, utf8), text)
            if sys.platform == "darwin":
                done = subprocess.run(["wc", "-w"], input=text.encode("utf-8"),
                                      capture_output=True, env=dict(os.environ,
                                                                    LC_ALL="en_US.UTF-8"))
                self.assertEqual(int(done.stdout.split()[0]), utf8, text)
        self.insert("The store keeps each\u00a0stock together.")
        self.refused("under macOS's wc -w in the C locale and", "in a UTF-8 locale, which ends")

    def test_an_essay_with_no_title(self):
        self.edit("docs/writeup/WRITEUP.template.md", "# A demo essay\n\n", "")
        self.refused("the page does not open with its title")

    def test_an_essay_that_opens_with_a_heading(self):
        self.edit("docs/writeup/WRITEUP.template.md", "# A demo essay\n\n",
                  "# A demo essay\n\n## Summary\n\n")
        self.refused("a section heading comes before any prose")

    def test_an_essay_that_opens_with_a_list(self):
        self.edit("docs/writeup/WRITEUP.template.md", "The demo decodes", "- The demo decodes")
        self.refused("the essay opens with a list")

    def test_an_opening_that_is_not_three_sentences_each_with_a_token(self):
        # Review WD-16: the opening is the conclusion, three sentences, each a result.
        self.edit("docs/writeup/WRITEUP.template.md", OPENING, "Read on.\n\n" + OPENING)
        self.refused("the essay's opening paragraph holds 1 sentences")
        self.setUp()
        self.edit("docs/writeup/WRITEUP.template.md", "bytes ([results]({{path:demo}})).",
                  "bytes ([results]({{path:demo}})). That is all.")
        self.refused("the essay's opening paragraph holds 4 sentences")
        self.setUp()
        self.edit("docs/writeup/WRITEUP.template.md",
                  "Its header takes {{code:header}} bytes ([results]({{path:demo}})).",
                  "Read the rest.\n\nIts header takes {{code:header}} bytes "
                  "([results]({{path:demo}})).")
        self.refused("the opening sentence 'Read the rest.' holds no token")

    def test_a_cut_or_cause_note_left_in(self):
        self.insert("<!-- CUT-OR-CAUSE: replace the last sentence -->")
        self.refused("the template still holds 1 CUT-OR-CAUSE notes")


class Commits(Tree):
    """Review WD-1: the essay's one commit is derived from every file it reads."""

    def other(self, commit, exception=None, name="results/bench/macOS-other-fedcba987654.json"):
        kind = {"what": "another benchmark", "files": {"macOS": "results/bench/macOS-other-*.json"}}
        if exception:
            kind["exception"] = exception
        self.figures["kinds"]["other"] = kind
        self.figure("other", {"what": "the other's runs on the M4", "kind": "other",
                              "host": "macOS", "value": {"path": ["runs"]}, "format": "{:,}"})
        self.write(name, json.dumps({"header": {"commit": commit}, "runs": 7}))
        self.insert("The other ran {{other}} times.")

    def test_a_file_at_another_commit_is_refused(self):
        self.other("fedcba987654" + "0" * 28)
        self.refused("the results files read name 0123456789ab (results/bench/macOS-demo-",
                     "fedcba987654 (results/bench/macOS-other-",
                     "declare the kind an exception with its reason")

    def test_a_file_at_the_same_commit_resolves(self):
        self.other(COMMIT)
        self.assertIn("at commit `0123456789ab`.", self.renders())

    def test_an_exception_is_named_in_the_essay_s_own_sentence(self):
        self.later({"why": "measured at its own commit", "says": "the other result"})
        first, second = self.history("docs/notes.md")
        self.assertIn(f"at commit `{first[:12]}`, except the other result, at `{second[:12]}`, "
                      "where the code every other figure measures is unchanged.",
                      self.renders())

    def test_an_exception_at_the_measured_commit_is_not_named(self):
        self.other(COMMIT, {"why": "measured at its own commit", "says": "the other benchmark"})
        self.assertIn("at commit `0123456789ab`.", self.renders())

    def test_an_exception_with_no_reason(self):
        self.other("fedcba987654" + "0" * 28, {"says": "the other benchmark"})
        self.refused("kind 'other': an exception says what it is and why")

    def test_a_file_with_no_commit(self):
        self.write(RESULT, json.dumps({k: v for k, v in RESULTS.items() if k != "header"}))
        self.refused("names no commit at ['header', 'commit']")

    def test_a_record_that_names_no_commit_is_said_to_be_what_it_is(self):
        self.other(None, {"why": "a record of a prover run", "says": "the prover's record, a run "
                          "of its own", "no_commit": True})
        self.assertIn("at commit `0123456789ab`, except the prover's record, a run of its own.",
                      self.renders())

    LATER = "results/fuzz-g3-fedcba987654.json"

    def later(self, exception):
        """A kind read at a later commit, a G-3 file as check_ties.py names one, so it measures
        what check_ties.py's fuzz kind measures."""
        self.figures["kinds"]["later"] = {"what": "a result measured later",
                                          "files": {"any": "results/fuzz-g3-*.json"},
                                          "exception": exception}
        self.figure("later", {"what": "the later result's runs", "kind": "later",
                              "host": "any", "value": {"path": ["runs"]}, "format": "{:,}"})
        self.write(self.LATER, json.dumps({"header": {"commit": "fedcba987654" + "0" * 28},
                                           "runs": 7}))
        self.insert("The later result ran {{later}} times.")

    def git(self, *arguments):
        return subprocess.run(["git", "-C", str(self.root), "-c", "user.name=t",
                               "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                               *arguments], capture_output=True, text=True, check=True).stdout

    def history(self, second_path, text="changed\n"):
        """Two commits, the second changing one path; the demo file names the first, the later
        file the second."""
        self.git("init", "-q")
        self.git("config", "gc.auto", "0")
        self.git("config", "maintenance.auto", "false")
        self.git("add", "-A")
        self.git("commit", "-qm", "first")
        first = self.git("rev-parse", "HEAD").strip()
        self.write(second_path, text)
        self.git("add", "-A")
        self.git("commit", "-qm", "second")
        second = self.git("rev-parse", "HEAD").strip()
        self.write(RESULT, json.dumps(dict(RESULTS, header={"commit": first})))
        self.write(self.LATER, json.dumps({"header": {"commit": second}, "runs": 7}))
        return first, second

    EXCEPTION = {"why": "the harness changed after the freeze", "says": "the later result"}

    def test_an_exception_at_another_commit_waits_with_no_history(self):
        self.later(self.EXCEPTION)
        done = self.run_script("--check")
        self.assertEqual(done.returncode, RENDER.EXIT_UNJUDGED, done.stdout + done.stderr)
        self.assertIn("history (git)", done.stdout)

    def map_row(self, cited, commit):
        """scripts/commit_ids.csv with one row: `cited`, an id of the earlier history, for
        `commit` and its tree."""
        tree = self.git("rev-parse", f"{commit}^{{tree}}").strip()
        self.write("scripts/commit_ids.csv", f"cited_id,commit,tree\n{cited},{commit},{tree}\n")

    def test_an_exception_at_an_earlier_id_is_compared_at_its_row_s_commit(self):
        # The later file names an id of the history from before the rewrite, which no object
        # here has: git is handed its row's commit, and the essay names the id as carried.
        self.later(self.EXCEPTION)
        first, second = self.history("docs/NOTES.md")
        earlier = hashlib.sha256(b"the later commit, before the rewrite").hexdigest()[:40]
        self.write(self.LATER, json.dumps({"header": {"commit": earlier}, "runs": 7}))
        self.map_row(earlier, second)
        self.assertIn(f"at commit `{first[:12]}`, except the later result, at `{earlier[:12]}`, "
                      "where the code every other figure measures is unchanged.",
                      self.renders())
        self.write("src/store.cpp", "changed\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "a library change after the row's commit")
        self.map_row(earlier, self.git("rev-parse", "HEAD").strip())
        self.refused("kind 'later': its files name ", "differs there: ['src/store.cpp']")

    def test_a_resolver_that_fails_leaves_the_commits_waiting(self):
        # A git command the resolver runs fails: the essay waits on history with what failed,
        # and hands git no commit as the file names it.
        self.later(self.EXCEPTION)
        self.history("docs/NOTES.md")
        failed = RENDER.commit_ids.GitFailed("git rev-list exited 128: a failure for the test")
        with mock.patch.object(RENDER.commit_ids.Resolver, "resolve", side_effect=failed):
            rendered = self.rendered()
        self.assertEqual(rendered.waiting.get("commit_exceptions"), RENDER.HISTORY)
        self.assertIn("a failure for the test", rendered.states["commit_exceptions"])

    def test_a_refused_commit_s_reason_reaches_the_check(self):
        # The page exists, and the later file now names an earlier id with no row: the check
        # says what the token waits on, with the resolver's reason.
        self.later(self.EXCEPTION)
        self.history("docs/NOTES.md")
        self.renders()
        earlier = hashlib.sha256(b"an earlier commit with no row").hexdigest()[:40]
        self.write(self.LATER, json.dumps({"header": {"commit": earlier}, "runs": 7}))
        done = self.run_script("--check")
        self.assertEqual(done.returncode, RENDER.EXIT_STALE, done.stdout + done.stderr)
        self.assertIn(f"render_writeup: commit_exceptions waits on history (git): "
                      f"{earlier[:12]} names no commit this checkout holds, and no row",
                      done.stderr)

    def test_an_exception_at_a_commit_merely_in_the_store_waits(self):
        # A commit reached by no ref, with the later commit's very tree: git would compare it,
        # and a fresh clone would not hold it, so it is no commit of this history.
        self.later(self.EXCEPTION)
        first, second = self.history("docs/NOTES.md")
        stray = self.git("commit-tree", f"{second}^{{tree}}", "-m", "reached by no ref").strip()
        self.write(self.LATER, json.dumps({"header": {"commit": stray}, "runs": 7}))
        done = self.run_script("--check")
        self.assertEqual(done.returncode, RENDER.EXIT_UNJUDGED, done.stdout + done.stderr)
        self.assertIn("history (git)", done.stdout)

    def test_a_library_change_between_the_commits_refuses(self):
        for path in ("src/store.cpp", "include/tick_store/store.hpp"):
            with self.subTest(path=path):
                shutil.rmtree(self.root / ".git", ignore_errors=True)
                self.later(self.EXCEPTION)
                self.history(path)
                self.refused("kind 'later': its files name ", f"differs there: ['{path}']")

    def test_a_change_only_to_prose_and_docs_passes(self):
        self.later(self.EXCEPTION)
        first, second = self.history("docs/NOTES.md")
        self.assertIn(f"at commit `{first[:12]}`, except the later result, at `{second[:12]}`, "
                      "where the code every other figure measures is unchanged.",
                      self.renders())

    def exported(self):
        """A page rendered from the tree's history, then the tree as a sync exports it: no .git
        and a COMMIT file, so the commit tokens wait for history there (review R7-4)."""
        self.later(self.EXCEPTION)
        self.history("docs/NOTES.md")
        page = self.renders()
        shutil.rmtree(self.root / ".git")
        self.write("COMMIT", "0" * 40 + "\n")
        self.assertTrue(check_hygiene.exported_tree(self.root))
        return page

    def test_an_export_whose_tokens_wait_only_for_history_is_not_judged(self):
        self.exported()
        done = self.run_script("--check")
        self.assertEqual(done.returncode, RENDER.EXIT_UNJUDGED, done.stdout + done.stderr)
        self.assertIn("render_writeup: not judged: no git history here for 2 of its tokens "
                      "(commit_exceptions, measured_commit), an exported tree; the rest is as a "
                      "fresh render", done.stdout)

    def test_an_export_whose_page_differs_outside_those_tokens_fails(self):
        page = self.exported()
        self.assertIn("ITCH 5.0", page)
        self.write("WRITEUP.md", page.replace("ITCH 5.0", "ITCH 4.1", 1))
        done = self.run_script("--check")
        self.assertEqual(done.returncode, RENDER.EXIT_STALE, done.stdout + done.stderr)
        self.assertIn("WRITEUP.md differs from a fresh render outside the 2 tokens git history "
                      "gives", done.stderr)

    def test_an_export_holds_each_waiting_token_to_one_text(self):
        page = self.exported()
        self.insert("Again at commit `{{measured_commit}}`.")
        commit = re.search(r"at commit `([0-9a-f]{12})`", page).group(1)
        for shown, code in ((commit, RENDER.EXIT_UNJUDGED), ("0" * 12, RENDER.EXIT_STALE)):
            with self.subTest(shown=shown):
                self.write("WRITEUP.md", page.replace(
                    "\n\n## Method", f"\n\nAgain at commit `{shown}`.\n\n## Method", 1))
                done = self.run_script("--check")
                self.assertEqual(done.returncode, code, done.stdout + done.stderr)

    def test_an_export_with_another_refusal_fails(self):
        self.exported()
        self.edit("docs/writeup/WRITEUP.template.md", FILLER, "Short.")
        self.refused("outside its 2,500 to 4,060")

    def test_an_export_with_a_token_waiting_for_a_file_fails(self):
        self.exported()
        (self.root / self.LATER).unlink()
        done = self.run_script("--check")
        self.assertEqual(done.returncode, RENDER.EXIT_STALE, done.stdout + done.stderr)
        self.assertIn("WRITEUP.md exists, and ", done.stderr)

    def test_the_same_tree_not_exported_fails_as_before(self):
        self.exported()
        (self.root / "COMMIT").unlink()
        self.assertFalse(check_hygiene.exported_tree(self.root))
        done = self.run_script("--check")
        self.assertEqual(done.returncode, RENDER.EXIT_STALE, done.stdout + done.stderr)
        self.assertIn("WRITEUP.md exists, and 2 of its tokens have no results file: "
                      "commit_exceptions, measured_commit", done.stderr)

    def test_a_change_only_the_later_kind_measures_passes(self):
        # The fuzz harness and its unit tests, and the coverage script: what the later result
        # measures, and no figure read at the measured commit does.
        for path in ("fuzz/fuzz_pfor.cpp", "tests/unit/fuzz_regression_test.cpp",
                     "scripts/coverage.sh"):
            with self.subTest(path=path):
                shutil.rmtree(self.root / ".git", ignore_errors=True)
                self.later(self.EXCEPTION)
                self.history(path)
                self.assertIn("where the code every other figure measures is unchanged.",
                              self.renders())

    def test_an_input_pin_moved_between_the_commits_refuses(self):
        self.write("scripts/data_pins.json", json.dumps({"days": {"12302019": "a"}}))
        self.later(self.EXCEPTION)
        self.history("scripts/data_pins.json", json.dumps({"days": {"12302019": "b"}}))
        self.refused("differs there: ['scripts/data_pins.json (days)']")

    OWN = {"why": "an earlier run kept beside this one", "says": "the earlier run",
           "own_commit": True}

    def kept(self, pinned=True):
        """A kind at its own commit, whose code differs, read under a pin or not."""
        name = "results/bench/macOS-other-fedcba987654.json"
        self.other("fedcba987654" + "0" * 28, self.OWN, name)
        if pinned:
            digest = hashlib.sha256((self.root / name).read_bytes()).hexdigest()
            self.write("scripts/data_pins.json", json.dumps({"kept": {
                Path(name).name: digest}}))
            self.figures["kinds"]["other"]["pin"] = {"name": "kept", "says": "earlier run"}
            self.figure("pin:other", {"what": "the other's pin", "pin_of": "other"})
            self.edit("docs/writeup/WRITEUP.template.md", "The other ran {{other}} times.",
                      "The other ({{pin:other}}) ran {{other}} times.")

    def test_a_kind_at_its_own_commit_is_named_with_that_commit(self):
        # Review N4: the replaced run is named at its commit, and nothing is said of its code.
        self.kept()
        self.assertIn("at commit `0123456789ab`, except the earlier run, at `fedcba987654`.",
                      self.renders())

    def test_a_kind_at_its_own_commit_read_under_no_pin(self):
        self.kept(pinned=False)
        self.refused("kind 'other': a kind named at its own commit is read only under a pin of "
                     "scripts/data_pins.json")

    def test_an_allow_list_of_paths_is_no_rule(self):
        self.later(dict(self.EXCEPTION, differs_only_in={"paths": ["src/"], "says": "the code"}))
        self.history("src/store.cpp")
        self.refused("kind 'later': differs_only_in is no rule")


class Pins(Tree):
    """Review WD-15: a file under a pin, and a kind with a note, are said so where shown."""

    def pin(self, declared=True):
        digest = hashlib.sha256((self.root / RESULT).read_bytes()).hexdigest()
        self.write("scripts/data_pins.json", json.dumps(
            {"what": "pins", "old_files": {Path(RESULT).name: digest}}))
        if declared:
            self.figures["kinds"]["demo"]["pin"] = {
                "name": "old_files", "says": "a file kept under its pin, measured under an "
                "older protocol"}
            self.figure("pin:demo", {"what": "the demo's pin", "pin_of": "demo"})

    def test_a_pinned_file_read_by_a_kind_that_does_not_declare_it(self):
        self.pin(declared=False)
        self.refused("which is held under the pin 'old_files' of scripts/data_pins.json")

    def test_a_declared_pin_said_in_each_paragraph(self):
        self.pin()
        self.edit("docs/writeup/WRITEUP.template.md", "## Method",
                  "Each figure here is from ({{pin:demo}}).\n\n## Method")
        self.refused("a block shows figures of the kind 'demo', and does not hold {{pin:demo}}")
        self.edit("docs/writeup/WRITEUP.template.md", "The demo decodes",
                  "The demo, {{pin:demo}}, decodes")
        self.edit("docs/writeup/WRITEUP.template.md",
                  "Each figure here is from ({{pin:demo}}).\n\n", "")
        self.assertIn("The demo, a file kept under its pin, measured under an older protocol, "
                      "decodes", self.renders())

    def test_a_declared_pin_whose_file_is_not_held_by_it(self):
        self.pin()
        self.write(RESULT, json.dumps(dict(RESULTS, runs=31)))
        self.edit("docs/writeup/WRITEUP.template.md", "The demo decodes",
                  "The demo, {{pin:demo}}, decodes")
        self.refused("declares the pin 'old_files', and macOS-demo-0123456789ab.json is not held")

    def test_a_kind_s_note_said_in_each_paragraph(self):
        self.figures["kinds"]["demo"]["note"] = "summaries assembled by a script"
        self.figure("note:demo", {"what": "the demo's note", "note_of": "demo"})
        self.insert("These are {{note:demo}}.")
        self.refused("does not hold {{note:demo}}")

    def marked(self):
        """The demo's note given by a mark: the opening defines it, a paragraph carries it."""
        self.figures["kinds"]["demo"]["note"] = "summaries assembled by a script"
        self.figures["kinds"]["demo"]["mark"] = "\u2021"
        self.figures["figures"]["note:demo"] = {"what": "the demo's note", "note_of": "demo"}
        self.figure("mark:demo", {"what": "the demo's mark", "mark_of": "demo"})
        self.edit("docs/writeup/WRITEUP.template.md", "([results]({{path:demo}})).",
                  "([results]({{path:demo}}) {{mark:demo}}).")
        self.insert("The demo ran {{count}} times again {{note:demo}}.")

    def test_a_kind_s_mark_in_each_paragraph_defined_where_it_first_stands(self):
        # Review R4-C12: a note given by its mark is as strict as the note: every paragraph
        # showing the kind's figures carries it, and its definition is there, at or before the
        # first paragraph that carries it, once.
        self.marked()
        page = self.renders()
        self.assertIn("([results](results/bench/macOS-demo-0123456789ab.json) \u2021: summaries "
                      "assembled by a script).", page)
        self.assertIn("The demo ran 30 times again \u2021.", page)
        self.assertEqual(page.count("summaries assembled by a script"), 1)
        self.insert("It ran {{count}} times in all.")
        self.refused("a block shows figures of the kind 'demo', and does not hold {{note:demo}}: "
                     "'It ran {{count}} times in all.'")

    def test_a_mark_with_no_definition_before_it(self):
        self.marked()
        self.edit("docs/writeup/WRITEUP.template.md", "([results]({{path:demo}}) {{mark:demo}}).",
                  "([results]({{path:demo}}) {{note:demo}}).")
        self.insert("The mark is {{mark:demo}}.")
        self.refused("the mark '\u2021' stands in a block before any block defines it")
        self.edit("docs/writeup/WRITEUP.template.md", "([results]({{path:demo}}) {{note:demo}}).",
                  "([results]({{path:demo}}) {{mark:demo}}).")
        self.refused("the mark '\u2021' is defined twice")

    def test_a_mark_typed_or_a_note_where_its_kind_is_not_shown(self):
        # Review C2-5: a mark stands only through its token, and a note's token only in a
        # block showing its kind's figures.
        self.marked()
        self.renders()
        self.insert("Typed \u2021 here.")
        self.refused("the template types the mark '\u2021'")
        self.edit("docs/writeup/WRITEUP.template.md", "Typed \u2021 here.",
                  "Here is {{note:demo}}.")
        self.refused("{{note:demo}} stands in a block that shows no figure of the kind 'demo'")

    def test_a_mark_that_is_no_symbol_or_stands_for_two_notes(self):
        self.marked()
        self.figures["kinds"]["demo"]["mark"] = "n1"
        self.save()
        self.refused("its mark 'n1' is no short symbol")
        # Review C2-6: a mark is at most two characters.
        self.figures["kinds"]["demo"]["mark"] = "\u2021\u2021"
        self.save()
        self.renders()
        self.figures["kinds"]["demo"]["mark"] = "\u2021\u2021\u2021"
        self.save()
        self.refused("its mark '\u2021\u2021\u2021' is no short symbol")
        self.figures["kinds"]["demo"]["mark"] = "\u2021"
        self.figures["kinds"]["other"] = {"what": "another", "note": "another note",
                                          "mark": "\u2021",
                                          "files": {"macOS": "results/bench/macOS-other-*.json"}}
        self.save()
        self.refused("the mark '\u2021' stands for two notes")


class Hosts(Tree):
    """Review WD-5: a figure is described as its own host's."""

    def test_a_figure_described_as_the_other_host_s(self):
        self.figures["figures"]["count"]["what"] = "the demo's runs on the Ryzen"
        self.save()
        self.refused("{{count}} is read on macOS, and its description",
                     "does not call it the M4's")

    def test_a_figure_with_no_host_word(self):
        self.figures["figures"]["count"]["what"] = "the demo's runs"
        self.save()
        self.refused("does not call it the M4's")

    def across(self, declared):
        self.figures["kinds"]["linux"] = {"what": "the Ryzen's demo",
                                          "files": {"Linux": "results/bench/Linux-demo-*.json"}}
        entry = {"what": "the M4's runs over the Ryzen's", "kind": "demo", "host": "macOS",
                 "value": {"div": [{"path": ["runs"]}, {"figure": "linux_runs"}]},
                 "format": "{:.2f}"}
        if declared:
            entry["across_hosts"] = "a ratio of the two hosts' runs"
        self.figure("ratio", entry)
        self.figure("linux_runs", {"what": "the Ryzen's runs", "kind": "linux", "host": "Linux",
                                   "value": {"path": ["runs"]}, "helper": True})
        self.write("results/bench/Linux-demo-0123456789ab.json",
                   json.dumps(dict(RESULTS, runs=10)))
        self.insert("The ratio is {{ratio}}.")

    def test_a_figure_across_hosts_not_declared(self):
        self.across(False)
        self.refused("{{ratio}} is computed from files of ['Linux', 'macOS']")

    def test_a_figure_across_hosts_declared(self):
        self.across(True)
        self.assertIn("The ratio is 3.00.", self.renders())


class Literals(Tree):
    """Review WD-4: the list itself types no number."""

    def test_a_literal_value(self):
        self.figure("count", {"what": "a figure on the M4", "value": 3.2, "format": "{:.1f}"})
        self.refused("{{count}}: the literal 3.2 is no declared factor")

    def test_a_value_of_literals_only(self):
        self.figures["factors"].append({"value": 2, "why": "a pair"})
        self.figure("count", {"what": "a figure on the M4", "value": {"mul": [2, 2]},
                              "format": "{:d}"})
        self.refused("{{count}}: its value reads no results file")

    def test_a_literal_text_with_a_number(self):
        self.figure("count", {"what": "a figure on the M4", "kind": "demo", "host": "macOS",
                              "value": {"concat": [{"path": ["header", "commit"]}, " 3.2x"]},
                              "format": "text"})
        self.refused("the text ' 3.2x' types a number")

    def test_words_with_a_number(self):
        self.figure("count", {"what": "whether it ran on the M4", "kind": "demo",
                              "host": "macOS", "value": {"above": [{"path": ["runs"]},
                                                                    {"path": ["median_us"]}]},
                              "words": {"false": "ten"}})
        self.refused("{{count}}: its words 'ten' type a number")

    def test_a_scale_that_is_no_factor(self):
        self.figures["figures"]["count"].update(format="{:.2f}", scale=1.1)
        self.save()
        self.refused("{{count}}: its scale 1.1 is no declared factor")

    def test_a_factor_with_no_reason(self):
        self.figures["factors"].append({"value": 3})
        self.save()
        self.refused("factors: {'value': 3} is not a number with its reason")

    def test_a_comparison_with_something_other_than_a_verdict_word(self):
        self.figure("count", {"what": "whether it is fast on the M4", "kind": "demo",
                              "host": "macOS", "value": {"is": [{"path": ["runs"]}, "fast"]},
                              "words": {"true": "so", "false": "not so"}})
        self.refused("is compares with 'fast', which is no verdict word")


class Gaps(Tree):
    """Review WD-7: no bar, figure or gap is printed so it says what the results do not."""

    def test_a_bar_shown_with_fewer_digits_than_it_has(self):
        self.targets["rows"][0]["target"] = {"at_most": 2.55}
        self.save()
        self.refused("{{bar:t1}} shows T-1's bar 2.55 as 2.5, which is not its value")

    def test_a_figure_that_rounds_to_the_other_side_of_its_bar(self):
        self.targets["rows"][0]["target"] = {"at_most": 1.23}
        self.figures["figures"]["bar:t1"]["format"] = "{:.2f}"
        self.write(RESULT, json.dumps(dict(RESULTS, median_us=1220.0)))
        self.save()
        self.renders()
        self.write(RESULT, json.dumps(dict(RESULTS, median_us=1234.5)))
        self.figures["figures"]["speed"]["format"] = "{:.1f}"
        self.save()
        self.refused("{{speed}} prints 1.2 ms against the bar 1.23, which reads met where the part "
                     "is missed")

    def test_a_gap_printed_as_none(self):
        self.figure("gap", {"what": "the gap on the M4", "kind": "demo", "host": "macOS",
                            "value": {"div": [{"path": ["median_us"]}, {"path": ["base"]}]},
                            "format": "{:.2f}", "gap": "ratio"})
        self.write(RESULT, json.dumps(dict(RESULTS, base=1234.0)))
        self.insert("The ratio is {{gap}}.")
        self.refused("{{gap}} prints the gap 1.00, which reads as none")
        self.figures["figures"]["gap"]["format"] = "{:.4f}"
        self.save()
        self.assertIn("The ratio is 1.0004.", self.renders())


class Claims(Tree):
    """Review WD-2: every sentence that ranks, compares or presumes a verdict holds a claim."""

    def test_a_judging_word_with_no_claim(self):
        for sentence in ("It decodes faster than its bar.", "The target is met.",
                         "It is the smallest store.", "It ran fewer times."):
            with self.subTest(sentence=sentence):
                self.setUp()
                self.insert(sentence)
                self.refused("no claim of the figure list or token ties those words to the results")

    def claim(self, text, holds, sentence):
        self.figures.setdefault("claims", []).append({"text": text, "holds": holds})
        self.save()
        self.insert(sentence)

    def test_a_pitch_sentence_reused_on_every_condition(self):
        # The README's pitch ties whole sentences to the results; an essay claim names words of
        # one of them, and every condition of that sentence must hold.
        demo = "results/bench/macOS-demo-*.json"
        self.targets["pitch"] = {"claims": [{"text": "The demo is quick, and it ran.", "all": [
            {"target": {"id": "T-1", "host": "macOS", "verdict": "met"}},
            {"file": demo, "below": [[{"path": ["runs"]}, {"path": ["median_us"]}]]}]}]}
        self.figures.setdefault("claims", []).append(
            {"text": "is quicker than its bar", "pitch_claim": "demo is quick"})
        self.save()
        self.insert("The demo is quicker than its bar.")
        self.renders()
        self.targets["pitch"]["claims"][0]["all"][1]["below"] = [
            [{"path": ["median_us"]}, {"path": ["runs"]}]]
        self.save()
        self.refused("the template says 'is quicker than its bar'")
        self.targets["pitch"]["claims"].append({"text": "The demo is quick again.", "target": {
            "id": "T-1", "host": "macOS", "verdict": "met"}})
        self.save()
        self.refused("2 claims of the pitch of scripts/targets.json hold the words 'demo is quick'")

    def test_a_claim_that_holds(self):
        self.claim("fewer runs than its median", {"below": [{"figure": "count"},
                                                            {"figure": "median"}]},
                   "It ran {{count}} times, fewer runs than its median of {{median}}.")
        self.figure("median", {"what": "the median on the M4", "kind": "demo", "host": "macOS",
                               "value": {"path": ["median_us"]}, "format": "{:,.1f}"})
        self.assertIn("It ran 30 times, fewer runs than its median of 1,234.5.", self.renders())

    def test_a_claim_the_results_do_not_bear_out(self):
        self.claim("more runs than its median", {"above": [{"figure": "count"},
                                                           {"figure": "median"}]},
                   "It ran {{count}} times, more runs than its median of {{median}}.")
        self.figure("median", {"what": "the median on the M4", "kind": "demo", "host": "macOS",
                               "value": {"path": ["median_us"]}, "format": "{:,.1f}"})
        self.refused("the template says 'more runs than its median', and the results do not "
                     "bear it out")

    def test_a_claim_on_figures_its_sentence_does_not_print(self):
        self.claim("fewer runs than its median", {"below": [{"figure": "count"},
                                                            {"figure": "median"}]},
                   "It ran fewer runs than its median of {{median}}.")
        self.figure("median", {"what": "the median on the M4", "kind": "demo", "host": "macOS",
                               "value": {"path": ["median_us"]}, "format": "{:,.1f}"})
        self.refused("its condition reads ['count'], which its sentence does not print")

    def test_a_claim_that_reads_none_of_its_sentence_s_figures(self):
        self.figures["claims"] = [{"text": "fewer runs than its median", "kind": "demo",
                                   "host": "macOS", "holds": {"below": [
                                       {"path": ["runs"]}, {"path": ["median_us"]}]}}]
        self.save()
        self.insert("It ran {{count}} times, fewer runs than its median.")
        self.refused("its sentence prints ['count'], and its condition reads none of them")

    def test_a_claim_of_literals(self):
        self.figures["factors"].append({"value": 2, "why": "a pair"})
        self.claim("ran fewer times", {"below": [2, 3]}, "It ran fewer times.")
        self.refused("the literal 3 is no declared factor")

    def test_a_claim_on_a_verdict(self):
        self.claim("the target is met", {"verdict_is": {"id": "T-1", "host": "macOS",
                                                        "class": "met"}},
                   "So the target is met.")
        self.renders()
        self.write(RESULT, json.dumps(dict(RESULTS, median_us=3000.0)))
        self.refused("the template says 'the target is met', and the results do not bear it out")

    def test_a_claim_not_in_the_template(self):
        self.figures["claims"] = [{"text": "nowhere at all", "holds": {"figure": "count"}}]
        self.save()
        self.refused("claims: 'nowhere at all' is not in the template exactly once")


class Census(Tree):
    """Review WD-2, WD-3: the missed table holds exactly the missed targets."""

    def setUp(self):
        super().setUp()
        self.targets["rows"].append({
            "id": "T-2", "host": "macOS", "target": {"at_least": 40}, "digits": 0, "unit": "",
            "judged": "the runs", "parts": [{"label": "runs",
                                             "file": "results/bench/macOS-demo-*.json",
                                             "value": {"path": ["runs"]}}]})
        self.figures["census"] = [{"block": "## Missed targets", "classes": ["missed",
                                                                             "missed in part"]}]
        self.figures["figures"]["verdict:t2"] = {"what": "T-2's verdict on the M4",
                                                 "verdict": {"id": "T-2", "host": "macOS"}}
        self.save()

    def missed(self, *rows):
        table = "\n".join(f"| a row | {{{{verdict:{row}}}}} |" for row in rows)
        self.edit("docs/writeup/WRITEUP.template.md", "## Method",
                  f"## Method\n\nThe rows.\n\n## Missed targets\n\n| Row | Verdict |\n|---|---|\n"
                  f"{table}\n\n## End\n")

    def test_a_missed_target_left_out(self):
        self.missed()
        self.insert("The runs target is {{verdict:t2}}.")
        self.refused("census '## Missed targets' leaves out [('T-2', 'macOS')]")

    def test_a_met_target_kept_in(self):
        self.missed("t1", "t2")
        self.refused("census '## Missed targets' holds [('T-1', 'macOS')], whose verdict is not")

    def test_the_missed_targets_exactly(self):
        self.missed("t2")
        self.renders()


B_WRITE = ["classes", "B", "write"]
# A flushed write against ArcticDB on both clocks, read from the comparison files, as WT-4.
WRITE_ROW = {"id": "T-11", "host": "Linux", "target_text": "class B write no slower",
             "digits": 1, "unit": " s",
             "parts": [{"label": "against ArcticDB", "file": "results/compare/Linux-day-*.json",
                        "all": [{"label": "total",
                                 "value": {"path": ["systems", "tickstore", "variants",
                                                    "@headline", *B_WRITE, "seconds_median"]},
                                 "at_most": {"path": ["systems", "arcticdb", "variants",
                                                      "@headline", *B_WRITE,
                                                      "seconds_median"]}}]}]}


def write_record(seconds, resident, pages=10):
    ready = {"warms": 1} if resident == pages else {"what": "nothing"}
    return {"repetitions": 1, "seconds_median": seconds, "python_seconds": 0.5,
            "times": {"engine_only_seconds": "the total less python_seconds"},
            "detail": {"input_at_clock_start": {"files": ["input"], "pages": pages,
                                                "resident_pages": resident,
                                                "made_ready": ready},
                       "device_read": {"bytes": 0, "counter": "machine-wide"}}}


def day(ours, theirs, commit=COMMIT):
    def system(write):
        return {"headline_variant": "h", "variants": {"h": {"classes": {"B": {"write": write}}}}}
    return {"header": {"host": "Linux", "commit": commit},
            "systems": {"tickstore": system(ours), "arcticdb": system(theirs)}}


class Marks(Tree):
    """A verdict carries the marks RESULTS.md sets beside it, from render_results.py's own
    functions: an outcome the replaced run judges otherwise, with both, and whose write input
    was where; and no claim rests on a changed outcome."""

    def setUp(self):
        super().setUp()
        self.targets["rows"].append(WRITE_ROW)
        self.figures["kinds"]["day"] = {"what": "the demo day", "files": {
            "Linux": "results/compare/Linux-day-*.json"}}
        self.figures["figures"]["verdict:t11"] = {"what": "the write target, on the Ryzen",
                                                  "verdict": {"id": "T-11", "host": "Linux"}}
        self.write(f"results/compare/Linux-day-{COMMIT[:12]}.json",
                   json.dumps(day(write_record(190.0, 10), write_record(381.0, 1))))
        old = self.write("results/compare/replaced/Linux-day-67ae574f5666.json",
                         json.dumps(day(write_record(189.0, 10), write_record(124.0, 1),
                                        commit="67ae574f5666" + "0" * 28)))
        self.write("scripts/data_pins.json", json.dumps({"replaced_comparison_files": {
            old.name: hashlib.sha256(old.read_bytes()).hexdigest()}}))
        # The verdict is judged on the replaced run's file too, so a kind declares it, under its
        # pin, at its own commit (review C2-9).
        self.figures["kinds"]["replaced-day"] = {
            "what": "the demo day's replaced run",
            "files": {"Linux": "results/compare/replaced/Linux-day-*.json"},
            "pin": {"name": "replaced_comparison_files", "says": "replaced run"},
            "exception": {"why": "an earlier run kept beside this one", "says": "the replaced run",
                          "own_commit": True}}
        # The day's writes did not start alike, so the method section gives the input note.
        self.figures["figures"]["method_note"] = {
            "what": "the input note of the day's method, on the Ryzen", "kind": "day",
            "host": "Linux", "value": {"method_input_note": True}, "format": "text"}
        self.save()
        self.insert("The day write is {{verdict:t11}}.")
        self.insert(f"{RENDER.METHOD_SECTION}\n\nEach system wrote the day. "
                    "{{method_note}}")

    def test_the_method_section_gives_the_input_note(self):
        # Review R4-A: the method says whose input is in memory before the clock and whose is
        # read inside it, by render_results.py's own sentence.
        note = RESULTS_CODE.method_input_note(json.loads(
            (self.root / f"results/compare/Linux-day-{COMMIT[:12]}.json").read_text()))
        self.assertIn("tick-store's input is in memory before the clock starts", note)
        self.assertIn(note, " ".join(self.renders().split()))

    def test_a_method_section_without_the_input_note(self):
        # The note given elsewhere than the method section does not stand for it there.
        self.edit("docs/writeup/WRITEUP.template.md", "{{method_note}}", "")
        self.edit("docs/writeup/WRITEUP.template.md", "## Method\n", "## Method\n\n{{method_note}}\n")
        self.refused(f"the essay's {RENDER.METHOD_SECTION!r} does not say where the writes' "
                     "inputs were in Linux-day-")

    def test_an_essay_with_no_method_section(self):
        # Review C2-6.
        self.edit("docs/writeup/WRITEUP.template.md", RENDER.METHOD_SECTION, "## Measures")
        self.refused(f"the essay has no {RENDER.METHOD_SECTION!r} section to describe the "
                     "comparison's method")

    def test_a_second_method_section(self):
        self.insert(f"{RENDER.METHOD_SECTION}\n\nEach system wrote the day again.")
        self.refused(f"the essay has 2 {RENDER.METHOD_SECTION!r} sections")

    def test_an_input_note_joined_to_other_words_or_changed_by_its_token(self):
        # Review C2: the note stands as whole sentences, from a token that gives it alone.
        self.edit("docs/writeup/WRITEUP.template.md", "{{method_note}}", "So: {{method_note}}")
        self.refused(f"the essay's {RENDER.METHOD_SECTION!r} changes the input note of "
                     "Linux-day-")
        self.edit("docs/writeup/WRITEUP.template.md", "So: {{method_note}}", "{{method_note}}")
        self.figures["figures"]["method_note"]["value"] = {"concat": [
            {"method_input_note": True}, " Or so."]}
        self.save()
        self.refused("gives the input note of Linux-day-", "through no token whose value is the "
                     "note alone")

    def dagger(self):
        """ArcticDB's Q1 warm, swapped in, with its dagger beside it and the dagger's
        definition after it in the same sentence."""
        path = self.root / f"results/compare/Linux-day-{COMMIT[:12]}.json"
        document = json.loads(path.read_text())
        document["systems"]["arcticdb"]["variants"]["h"]["queries"] = {
            "Q1": {"warm": {"median_us": 5000, "swap_timed": {"flagged": True}}}}
        path.write_text(json.dumps(document))
        self.figures["figures"]["q1_ms"] = {
            "what": "ArcticDB's warm Q1 median, ms, on the Ryzen", "kind": "day", "host": "Linux",
            "value": {"path": ["systems", "arcticdb", "variants", "@headline", "queries", "Q1",
                               "warm", "median_us"]}, "format": "{:,.1f}", "scale": 0.001}
        self.figures["factors"].append({"value": 0.001, "why": "to milliseconds"}) \
            if not any(item["value"] == 0.001 for item in self.figures["factors"]) else None
        self.figures["figures"]["q1_flag"] = {
            "what": "a dagger if ArcticDB's warm Q1 is swapped in, on the Ryzen", "kind": "day",
            "host": "Linux", "value": {"flagged": [{"system": "arcticdb", "query": "Q1",
                                                   "kind": "warm"}]},
            "words": {"true": "\u2020", "false": ""}}
        self.figures["figures"]["mark:flags"] = {
            "what": "the dagger's definition", "flag_mark": {
                "mark": "\u2020", "says": "marks a figure timed while pages were swapped in"}}
        self.save()
        self.insert("ArcticDB took {{q1_ms}} ms {{q1_flag}} on Q1 ({{mark:flags}}).")

    def test_a_flag_mark_defined_once_where_it_first_stands(self):
        # Review C2-5: the dagger is defined once, by its token, in the first block it stands
        # in, never typed, and printed only by a flag.
        self.dagger()
        self.assertIn("ArcticDB took 5.0 ms \u2020 on Q1 (\u2020 marks a figure timed while "
                      "pages were swapped in).", self.renders())
        self.edit("docs/writeup/WRITEUP.template.md", " on Q1 ({{mark:flags}}).",
                  " on Q1.\n\nThe mark: {{mark:flags}}.")
        self.refused("the mark '\u2020' is not defined in the first block it stands in")
        self.edit("docs/writeup/WRITEUP.template.md", "\n\nThe mark: {{mark:flags}}.", "")
        self.edit("docs/writeup/WRITEUP.template.md", "ArcticDB took",
                  "The mark: {{mark:flags}}.\n\nArcticDB took")
        self.refused("the mark '\u2020' is not defined in the first block it stands in")
        self.edit("docs/writeup/WRITEUP.template.md", "The mark: {{mark:flags}}.\n\n", "")
        self.edit("docs/writeup/WRITEUP.template.md", " on Q1.", " on Q1 ({{mark:flags}}).")
        self.insert("Again: {{mark:flags}}.")
        self.refused("the mark '\u2020' is defined 2 times")

    def test_a_flag_mark_typed_undefined_or_printed_by_another_token(self):
        self.dagger()
        self.insert("Typed \u2020 here.")
        self.refused("the template types the mark '\u2020'")
        self.edit("docs/writeup/WRITEUP.template.md", "Typed \u2020 here.\n\n", "")
        del self.figures["figures"]["mark:flags"]
        self.save()
        self.edit("docs/writeup/WRITEUP.template.md", " ({{mark:flags}})", "")
        self.refused("{{q1_flag}} flags with '\u2020', which no flag_mark entry defines")
        self.dagger()
        self.figures["figures"]["odd"] = {
            "what": "a dagger unless tick-store's write is disturbed, on the Ryzen", "kind": "day",
            "host": "Linux", "value": {"not": {"flagged": [{"system": "tickstore",
                                                            "write": "B"}]}},
            "words": {"true": "\u2020", "false": ""}}
        self.save()
        self.edit("docs/writeup/WRITEUP.template.md", "ms {{q1_flag}}", "ms {{q1_flag}} {{odd}}")
        self.refused("{{odd}} prints the mark '\u2020', which is not its own")

    def test_a_flag_not_straight_after_a_figure_of_its_phase(self):
        self.dagger()
        self.edit("docs/writeup/WRITEUP.template.md", "ArcticDB took {{q1_ms}} ms {{q1_flag}}",
                  "ArcticDB {{q1_flag}} took {{q1_ms}} ms")
        self.refused("{{q1_flag}} does not stand straight after a figure of the phase, system "
                     "and variant it flags")

    def other_figures(self):
        """Beside the dagger's ArcticDB Q1: tick-store's warm Q1, ArcticDB's in a second setup,
        the lowest of the two systems' and a ratio of ArcticDB's."""
        self.dagger()
        path = self.root / f"results/compare/Linux-day-{COMMIT[:12]}.json"
        document = json.loads(path.read_text())
        document["systems"]["tickstore"]["variants"]["h"]["queries"] = {
            "Q1": {"warm": {"median_us": 9000, "swap_timed": {"flagged": False}}}}
        document["systems"]["arcticdb"]["variants"]["p"] = {"queries": {
            "Q1": {"warm": {"median_us": 4000, "swap_timed": {"flagged": True}}}}}
        path.write_text(json.dumps(document))
        def q1(system, variant="@headline"):
            return {"what": f"{system}'s warm Q1 median in {variant}, ms, on the Ryzen",
                    "kind": "day", "host": "Linux", "format": "{:,.1f}", "scale": 0.001,
                    "value": {"path": ["systems", system, "variants", variant, "queries", "Q1",
                                       "warm", "median_us"]}}
        self.figures["figures"]["ts_q1_ms"] = q1("tickstore")
        self.figures["figures"]["p_q1_ms"] = q1("arcticdb", "p")
        self.figures["figures"]["low_q1_ms"] = {
            "what": "the lower warm Q1 median of the two, ms, on the Ryzen", "kind": "day",
            "host": "Linux", "format": "{:,.1f}", "scale": 0.001, "value": {"lowest_value": {
                "systems": ["tickstore", "arcticdb"], "path": ["queries", "Q1", "warm",
                                                           "median_us"]}}}
        self.figures["figures"]["low_q1_system"] = {
            "what": "the system of that median, on the Ryzen", "kind": "day", "host": "Linux",
            "format": "system", "value": {"lowest_system": {
                "systems": ["tickstore", "arcticdb"], "path": ["queries", "Q1", "warm",
                                                           "median_us"]}}}
        self.figures["figures"]["ratio_q1"] = {
            "what": "ArcticDB's warm Q1 median in ms over a thousand, on the Ryzen",
            "value": {"mul": [{"figure": "q1_ms"}, 0.001]}, "format": "{:.4f}"}
        self.figures["figures"]["low_q1_flag"] = {
            "what": "a dagger if the lower system's warm Q1 is swapped in, on the Ryzen",
            "kind": "day", "host": "Linux", "words": {"true": "\u2020", "false": ""},
            "value": {"flagged": [{"system": {"figure": "low_q1_system"}, "query": "Q1",
                                   "kind": "warm"}]}}
        self.figures["figures"]["p_q1_flag"] = {
            "what": "a dagger if ArcticDB's warm Q1 in its second setup is swapped in, on the "
            "Ryzen", "kind": "day", "host": "Linux", "words": {"true": "\u2020", "false": ""},
            "value": {"flagged": [{"system": "arcticdb", "variant": "p", "query": "Q1",
                                   "kind": "warm"}]}}
        self.save()
        self.insert("Tick-store took {{ts_q1_ms}} ms, its second setup ArcticDB "
                    "{{p_q1_ms}} ms {{p_q1_flag}} and by system {{low_q1_system}} "
                    "{{low_q1_ms}} ms {{low_q1_flag}} and a ratio {{ratio_q1}}.")

    def test_a_flag_beside_another_system_s_figure(self):
        # Review C2-10: the system a flag reads is compared with the figure's, named as text,
        # by a token, or found by a lowest_value; the variant where both name one.
        self.other_figures()
        page = self.renders()
        self.assertIn("ArcticDB 4.0 ms \u2020 and by system ArcticDB 5.0 ms \u2020 and", page)
        moves = [("{{ts_q1_ms}} ms,", "{{ts_q1_ms}} ms {{q1_flag}},", "{{q1_flag}}"),
                 ("{{ts_q1_ms}} ms,", "{{ts_q1_ms}} ms {{low_q1_flag}},", "{{low_q1_flag}}")]
        for old, new, flag in moves:
            with self.subTest(flag=flag):
                self.edit("docs/writeup/WRITEUP.template.md", old, new)
                self.refused(f"{flag} does not stand straight after a figure of the phase, "
                             "system and variant it flags")
                self.edit("docs/writeup/WRITEUP.template.md", new, old)

    def test_a_flag_beside_its_system_s_figure_in_another_setup(self):
        self.other_figures()
        self.edit("docs/writeup/WRITEUP.template.md", "{{p_q1_ms}} ms {{p_q1_flag}}",
                  "{{p_q1_ms}} ms {{q1_flag}} {{p_q1_flag}}")
        self.refused("{{q1_flag}} does not stand straight after a figure of the phase, system "
                     "and variant it flags")
        self.edit("docs/writeup/WRITEUP.template.md", "{{p_q1_ms}} ms {{q1_flag}} {{p_q1_flag}}",
                  "{{p_q1_ms}} ms {{p_q1_flag}}")
        self.edit("docs/writeup/WRITEUP.template.md", "a ratio {{ratio_q1}}.",
                  "a ratio {{ratio_q1}}, and again {{q1_ms}} ms {{p_q1_flag}}.")
        self.refused("{{p_q1_flag}} does not stand straight after a figure of the phase, system "
                     "and variant it flags")

    def test_a_flag_beside_a_figure_whose_system_is_not_fixed(self):
        # Review C3-8: a figure of the flag's phase whose expression fixes no system is not
        # beside it, and the page is refused as for any other figure; a ratio resting on the
        # flag's own figure is.
        self.other_figures()
        path = self.root / f"results/compare/Linux-day-{COMMIT[:12]}.json"
        document = json.loads(path.read_text())
        document["queries"] = {"Q1": {"warm": {"median_us": 5000}}}
        path.write_text(json.dumps(document))
        self.figure("bare_q1_ms", {
            "what": "a warm Q1 median the day's record gives for no system, ms, on the Ryzen",
            "kind": "day", "host": "Linux", "format": "{:,.1f}", "scale": 0.001,
            "value": {"path": ["queries", "Q1", "warm", "median_us"]}})
        self.insert("Bare, {{bare_q1_ms}} ms {{q1_flag}} on Q1.")
        self.refused("{{q1_flag}} does not stand straight after a figure of the phase, system "
                     "and variant it flags")
        self.edit("docs/writeup/WRITEUP.template.md", "Bare, {{bare_q1_ms}} ms {{q1_flag}}",
                  "Bare, {{bare_q1_ms}} ms")
        self.edit("docs/writeup/WRITEUP.template.md", "a ratio {{ratio_q1}}.",
                  "a ratio {{ratio_q1}} {{q1_flag}} too.")
        self.assertIn("a ratio 5.0000 \u2020 too.", self.renders())

    def test_a_flag_beside_a_min_max_same_or_lowest_holds_to_the_item_it_shows(self):
        # A min or max of figures is read by the item it takes, a same by its first item, and a
        # lowest_value in its system's headline setup.
        self.other_figures()
        path = self.root / f"results/compare/Linux-day-{COMMIT[:12]}.json"
        document = json.loads(path.read_text())
        document["systems"]["tickstore"]["variants"]["h"]["queries"]["Q1"]["cold"] = {
            "median_us": 5000, "swap_timed": {"flagged": False}}
        path.write_text(json.dumps(document))
        def of(key, items):
            return {"what": f"the {key} of {', '.join(items)}, ms, on the Ryzen",
                    "format": "{:,.1f}", "scale": 0.001,
                    "value": {key: [{"figure": item} for item in items]}}
        self.figures["figures"]["min_q1_ms"] = of("min", ["ts_q1_ms", "q1_ms"])
        self.figures["figures"]["ts_q1_cold_ms"] = {
            "what": "tick-store's cold Q1 median, ms, on the Ryzen", "kind": "day",
            "host": "Linux", "format": "{:,.1f}", "scale": 0.001, "helper": True,
            "value": {"path": ["systems", "tickstore", "variants", "@headline", "queries", "Q1",
                               "cold", "median_us"]}}
        self.figures["figures"]["same_q1_ms"] = of("same", ["q1_ms", "ts_q1_cold_ms"])
        self.save()
        self.insert("Taken {{min_q1_ms}} ms {{q1_flag}} and the same {{same_q1_ms}} ms "
                    "{{q1_flag}} on Q1.")
        page = self.renders()
        self.assertIn("Taken 5.0 ms \u2020 and the same 5.0 ms \u2020 on Q1.", page)
        # A max taking the other item, and the lowest system's figure in another setup.
        self.figures["figures"]["max_q1_ms"] = of("max", ["q1_ms", "ts_q1_ms"])
        del self.figures["figures"]["min_q1_ms"]
        self.save()
        wrong = [("{{min_q1_ms}} ms {{q1_flag}}", "{{max_q1_ms}} ms {{q1_flag}}", "{{q1_flag}}"),
                 ("{{min_q1_ms}} ms {{q1_flag}}", "{{max_q1_ms}} ms, {{low_q1_ms}} ms "
                  "{{p_q1_flag}}", "{{p_q1_flag}}")]
        for old, new, flag in wrong:
            with self.subTest(new=new):
                self.edit("docs/writeup/WRITEUP.template.md", old, new)
                self.refused(f"{flag} does not stand straight after a figure of the phase, "
                             "system and variant it flags")
                self.edit("docs/writeup/WRITEUP.template.md", new, old)

    def test_a_figure_of_a_flagged_phase_carries_its_flag(self):
        # Review C3-5: every figure from a phase the record flags has its flag in its sentence
        # or table row, also through a ratio of it.
        self.other_figures()
        self.insert("Again ArcticDB took {{q1_ms}} ms on Q1.")
        self.refused("{{q1_ms}} shows a figure of Linux-day-", "queries arcticdb h warm Q1, which "
                     "the records flag, and nothing in its table row or sentence carries the "
                     "flag: 'Again ArcticDB took")
        self.edit("docs/writeup/WRITEUP.template.md", "took {{q1_ms}} ms on Q1.",
                  "took {{q1_ms}} ms {{q1_flag}} on Q1.")
        self.assertIn("Again ArcticDB took 5.0 ms \u2020 on Q1.", self.renders())

    def test_a_ratio_of_a_flagged_figure_carries_its_flag(self):
        # Review C3-5: a ratio rests on each figure it divides, so it carries their flag in its
        # sentence, or in its table row beside another cell's.
        self.other_figures()
        self.insert("Its ratio is {{ratio_q1}}.")
        self.refused("{{ratio_q1}} shows a figure of Linux-day-", "queries arcticdb h warm Q1")
        self.edit("docs/writeup/WRITEUP.template.md", "Its ratio is {{ratio_q1}}.",
                  "| Ratio | Q1, ms |\n|---|---|\n| {{ratio_q1}} | {{q1_ms}} {{q1_flag}} |")
        self.assertIn("| 5.0000 | 5.0 \u2020 |", self.renders())

    def test_a_figure_through_a_filtered_min_or_max_or_a_median_carries_its_flag(self):
        # Review C4-1, B1 and B2: a figure rests on every item its expression reads, the
        # filter's side included, through any form.
        self.dagger()
        path = ["systems", "arcticdb", "variants", "@headline", "queries", "Q1", "warm",
                "median_us"]
        forms = {"q1_over_ms": {"max": [{"path": path}],
                                "only_above": {"sub": [{"path": path}, {"path": path}]}},
                 "q1_mid_ms": {"median": [{"path": path}]}}
        for name, value in forms.items():
            with self.subTest(form=name):
                self.figure(name, {"what": "ArcticDB's warm Q1 median by another form, ms, on "
                                   "the Ryzen", "kind": "day", "host": "Linux",
                                   "format": "{:,.1f}", "scale": 0.001, "value": value})
                self.insert(f"Again ArcticDB took {{{{{name}}}}} ms on Q1.")
                self.refused(f"{{{{{name}}}}} shows a figure of Linux-day-",
                             "queries arcticdb h warm Q1, which the records flag")
                self.edit("docs/writeup/WRITEUP.template.md", f"{{{{{name}}}}} ms on Q1.",
                          f"{{{{{name}}}}} ms {{{{q1_flag}}}} on Q1.")
                self.assertIn("Again ArcticDB took 5.0 ms \u2020 on Q1.", self.renders())

    def test_a_flag_in_a_lowercase_or_quoted_sentence_carries_no_earlier_figure(self):
        # Review C4-2, B7 and B7b: a sentence that starts lowercase or with a quote mark is a
        # sentence of its own, so a flag there carries no figure of the one before.
        self.other_figures()
        for start in ("tick-store's own Q1 took {{ts_q1_ms}} ms, against",
                      '"Per stock" costs it: again'):
            with self.subTest(start=start):
                text = f"Again ArcticDB took {{{{q1_ms}}}} ms on Q1. {start} {{{{q1_ms}}}} ms " \
                    "{{q1_flag}} there."
                self.insert(text)
                self.refused("{{q1_ms}} shows a figure of Linux-day-", "'Again ArcticDB took")
                self.edit("docs/writeup/WRITEUP.template.md", text, "")

    def disturbed_kernel(self):
        """The demo kernel's cases, one of its AVX2 cases entered as disturbed."""
        self.dagger()
        name = f"results/bench/Linux-simd_kernel-{COMMIT[:12]}.json"
        def case(name, rate):
            return {"case": name, "throughput": {"values_per_second": {"median": rate}}}
        self.write(name, json.dumps({"header": {"host": "Linux", "commit": COMMIT}, "results": [
            case("k/w=1/avx2", 2e9), case("k/w=2/avx2", 3e9), case("k/w=1/scalar", 1e9),
            case("k/w=2/scalar", 1e9)]}))
        self.write(f"results/disturbances-{COMMIT[:12]}.json", json.dumps({
            "schema": RESULTS_CODE.DISTURBANCE_SCHEMA, "commit": COMMIT, "how": "by hand",
            "entries": [{"start": "2026-11-15T03:22:17Z", "end": "2026-11-15T03:22:51Z",
                         "precision": "second", "what": "a remote login by this project",
                         "document": name[len("results/"):], "phase": "case",
                         "case": "k/w=2/avx2", "timed": True}]}))
        self.figures["kinds"]["kernels"] = {"what": "the demo kernels", "files": {
            "Linux": "results/bench/Linux-simd_kernel-*.json"}}

    def test_a_count_of_cases_carries_the_flag_of_a_disturbed_case(self):
        # Review C4-1, B3: a count of cases rests on every case it counts.
        self.disturbed_kernel()
        field = ["throughput", "values_per_second", "median"]
        self.figure("k_fast", {
            "what": "the kernel's AVX2 widths at or above 2.5 G values/s, on the Ryzen",
            "kind": "kernels", "host": "Linux", "format": "{:d}",
            "value": {"count_cases": "k/w=*/avx2", "field": field,
                      "at_least": {"mul": [{"cases_median": "k/*scalar", "field": field},
                                           2.5]}}})
        self.figures["factors"].append({"value": 2.5, "why": "the demo's floor"})
        self.save()
        self.insert("Of the kernel's AVX2 widths {{k_fast}} pass it.")
        self.refused("{{k_fast}} shows a figure of Linux-simd_kernel-", "case k/w=*/avx2, which "
                     "the records flag")
        self.figure("k_avx2_flag", {
            "what": "a dagger if a case of the kernel's AVX2 set is disturbed, on the Ryzen",
            "kind": "kernels", "host": "Linux", "words": {"true": "\u2020", "false": ""},
            "value": {"flagged": [{"case": "k/w=*/avx2"}]}})
        self.edit("docs/writeup/WRITEUP.template.md", "{{k_fast}} pass", "{{k_fast}} {{k_avx2_flag}} pass")
        self.assertIn("Of the kernel's AVX2 widths 1 \u2020 pass it.", self.renders())

    def disturbed_write(self):
        """A remote login during tick-store's flushed write, entered in the day's record."""
        entry = {"start": "2026-11-15T03:22:17Z", "end": "2026-11-15T03:22:51Z",
                 "precision": "second", "what": "a remote login by this project",
                 "document": f"compare/Linux-day-{COMMIT[:12]}.json", "phase": "write",
                 "timed": True, "system": "tickstore", "variant": "h", "class": "B",
                 "repetition": 1}
        self.write(f"results/disturbances-{COMMIT[:12]}.json", json.dumps({
            "schema": RESULTS_CODE.DISTURBANCE_SCHEMA, "commit": COMMIT, "how": "by hand",
            "entries": [entry]}))

    def test_a_disturbed_figure_carried_by_its_flag_or_its_verdict(self):
        # Review C3-5: a figure of a disturbed write stands with its flag or beside the verdict
        # whose marks name the disturbance.
        self.dagger()
        self.disturbed_write()
        self.figures["figures"]["ts_B_s"] = {
            "what": "tick-store's flushed write, s, on the Ryzen", "kind": "day",
            "host": "Linux", "format": "{:,.1f}", "value": {"path": [
                "systems", "tickstore", "variants", "@headline", *B_WRITE, "seconds_median"]}}
        self.save()
        self.insert("Tick-store wrote the day in {{ts_B_s}} s.")
        self.refused("{{ts_B_s}} shows a figure of Linux-day-", "write tickstore h B, which the "
                     "records flag")
        self.figure("ts_B_flag", {
            "what": "a dagger if tick-store's flushed write is disturbed, on the Ryzen",
            "kind": "day", "host": "Linux", "words": {"true": "\u2020", "false": ""},
            "value": {"flagged": [{"system": "tickstore", "write": "B"}]}})
        self.edit("docs/writeup/WRITEUP.template.md", "in {{ts_B_s}} s.",
                  "in {{ts_B_s}} s {{ts_B_flag}} here.")
        self.assertIn("Tick-store wrote the day in 190.0 s \u2020 here.", self.renders())
        self.edit("docs/writeup/WRITEUP.template.md",
                  "Tick-store wrote the day in {{ts_B_s}} s {{ts_B_flag}} here.", "")
        del self.figures["figures"]["ts_B_flag"]
        self.save()
        self.edit("docs/writeup/WRITEUP.template.md", "The day write is {{verdict:t11}}.",
                  "The day write, {{ts_B_s}} s, is {{verdict:t11}}.")
        page = self.renders()
        self.assertIn("The day write, 190.0 s, is missed;", page)
        self.assertIn("a remote login during tick-store's write", page)

    def test_a_kernel_figure_of_a_disturbed_case_carries_its_flag(self):
        # Review C3-5: a bench case the record places a disturbance in flags the figures that
        # rest on it, a ratio of medians over cases among them.
        self.dagger()
        name = f"results/bench/Linux-simd_kernel-{COMMIT[:12]}.json"
        def case(name, rate):
            return {"case": name, "throughput": {"values_per_second": {"median": rate}}}
        self.write(name, json.dumps({"header": {"host": "Linux", "commit": COMMIT}, "results": [
            case("k/w=1/avx2", 2e9), case("k/w=2/avx2", 2e9), case("k/w=1/scalar", 1e9),
            case("k/w=2/scalar", 1e9)]}))
        self.write(f"results/disturbances-{COMMIT[:12]}.json", json.dumps({
            "schema": RESULTS_CODE.DISTURBANCE_SCHEMA, "commit": COMMIT, "how": "by hand",
            "entries": [{"start": "2026-11-15T03:22:17Z", "end": "2026-11-15T03:22:51Z",
                         "precision": "second", "what": "a remote login by this project",
                         "document": name[len("results/"):], "phase": "case",
                         "case": "k/w=2/avx2", "timed": True}]}))
        self.figures["kinds"]["kernels"] = {"what": "the demo kernels", "files": {
            "Linux": "results/bench/Linux-simd_kernel-*.json"}}
        def median(pattern):
            return {"cases_median": pattern, "field": ["throughput", "values_per_second",
                                                       "median"]}
        self.figures["figures"]["k_speedup"] = {
            "what": "AVX2 over scalar, the kernel's median over its cases of each set, on the "
            "Ryzen", "kind": "kernels", "host": "Linux", "format": "{:.2f}",
            "value": {"div": [median("k/*avx2"), median("k/*scalar")]}}
        self.save()
        self.insert("AVX2 over scalar: {{k_speedup}}x on the kernel.")
        self.refused("{{k_speedup}} shows a figure of Linux-simd_kernel-", "case k/*avx2, which "
                     "the records flag")
        self.figure("k_flag", {
            "what": "a dagger if a case of either set of the kernel is disturbed, on the Ryzen",
            "kind": "kernels", "host": "Linux", "words": {"true": "\u2020", "false": ""},
            "value": {"flagged": [{"case": "k/*avx2"}, {"case": "k/*scalar"}]}})
        self.edit("docs/writeup/WRITEUP.template.md", "{{k_speedup}}x on",
                  "{{k_speedup}}x {{k_flag}} on")
        self.assertIn("AVX2 over scalar: 2.00x \u2020 on the kernel.", self.renders())

    def test_an_input_note_where_the_writes_started_alike(self):
        self.write(f"results/compare/Linux-day-{COMMIT[:12]}.json",
                   json.dumps(day(write_record(190.0, 10), write_record(381.0, 10))))
        self.refused("{{method_note}}: the comparison's writes started alike, and there is no "
                     "input note to give")

    def test_a_verdict_carries_the_marks_results_gives_it(self):
        page = self.renders()
        # Review R-B1: the changed outcome's mark in its short form, both outcomes, which way
        # the change leans and the one counted.
        self.assertIn("The day write is missed; met on this run and missed on the replaced one, "
                      "a change in tick-store's favour, counted as missed; inputs not alike: "
                      "tick-store's input is in memory before the clock starts, with 0 B read "
                      "from the device inside the clock; ArcticDB's is read from disk inside it, "
                      "with 0 B; engine-only may still hold those reads ([the method]"
                      "(#how-it-was-measured)).", page)
        # The input clause stands for the long note; the moves and the replaced record's
        # sentence are the targets table's, linked, not carried.
        self.assertNotIn("from each write's record: tick-store's input, `input`", page)

    def test_a_write_verdict_gives_the_input_clause_short_and_the_method_in_full(self):
        # Pass 4 and 5: beside the verdict, whose input was where, the bytes each side's records
        # show and that engine-only may still hold those reads; why, in the method section the
        # clause points to.
        ours, theirs = write_record(190.0, 10), write_record(381.0, 1)
        ours["detail"]["device_read"]["bytes"] = 7
        theirs["detail"]["device_read"]["bytes"] = 9000
        self.write(f"results/compare/Linux-day-{COMMIT[:12]}.json", json.dumps(day(ours, theirs)))
        page = self.renders()
        verdict = next(line for line in page.splitlines() if line.startswith("The day write"))
        self.assertIn("inputs not alike: tick-store's input is in memory before the clock "
                      "starts, with 7 B read from the device inside the clock; ArcticDB's is "
                      "read from disk inside it, with 9,000 B; engine-only may still hold those "
                      "reads ([the method](#how-it-was-measured)).", verdict)
        self.assertNotIn(RESULTS_CODE.ENGINE_ONLY_READS, verdict)
        self.assertIn(RESULTS_CODE.ENGINE_ONLY_READS,
                      " ".join(RENDER.section_of(page, RENDER.METHOD_SECTION).split()))

    def test_a_short_input_clause_where_the_method_does_not_say_engine_only(self):
        own = RENDER.render_results.method_input_note
        self.addCleanup(setattr, RENDER.render_results, "method_input_note", own)
        RENDER.render_results.method_input_note = lambda document: (own(document) or "").replace(
            "; " + RESULTS_CODE.ENGINE_ONLY_READS, "") or None
        with self.assertRaisesRegex(RENDER.Refused, re.escape(
                f"{{{{verdict:t11}}}} points to {RENDER.METHOD_SECTION!r} for what engine-only "
                "holds, and that section does not say it")):
            RENDER.render(self.root)

    def test_an_input_clause_in_neither_form_is_refused(self):
        own = RENDER.verdict_value
        self.addCleanup(setattr, RENDER, "verdict_value", own)
        RENDER.verdict_value = lambda resolver, name, entry, marks=True: own(
            resolver, name, entry, marks).replace("; " + RENDER.INPUT_POINTER, "")
        with self.assertRaisesRegex(RENDER.Refused, r"\{\{verdict:t11\}\} drops a mark "
                                                    r"RESULTS.md sets beside its verdict: "
                                                    r".inputs not alike, by each write's record"):
            RENDER.render(self.root)

    def test_a_verdict_judged_on_the_replaced_run_names_it_in_the_commit_sentence(self):
        # Review C2-9: no token reads the replaced run's file, and the verdict's marks give its
        # figures, so the commit sentence names that run at its commit.
        self.assertIn("at commit `0123456789ab`, except the replaced run, at `67ae574f5666`.",
                      self.renders())
        del self.figures["kinds"]["replaced-day"]
        self.save()
        self.refused("T-11 on Linux, judged on its replaced run, reads "
                     "results/compare/replaced/Linux-day-*.json, and 0 kinds of the figure list "
                     "name that pattern")

    def test_a_method_note_token_that_prints_more_than_the_note(self):
        # Review C2, U4: the note's own token is held to the note, not only its expression.
        own = RENDER.Resolver.shown
        self.addCleanup(setattr, RENDER.Resolver, "shown", own)
        RENDER.Resolver.shown = lambda resolver, name: own(resolver, name) + " Or so." \
            if name == "method_note" else own(resolver, name)
        with self.assertRaisesRegex(RENDER.Refused, r"gives the input note of Linux-day-.* "
                                                    r"through no token whose value is the note "
                                                    r"alone"):
            RENDER.render(self.root)

    def test_a_flag_mark_whose_words_hold_a_number_or_whose_mark_a_space(self):
        # Review C2, U6 and U9.
        self.dagger()
        for spec in ({"mark": "\u2020", "says": "marks a figure timed during 2 logins"},
                     {"mark": "\u2020", "says": "marks a figure timed during two logins"},
                     {"mark": "\u2020 ", "says": "marks a figure timed while pages were swapped in"}):
            with self.subTest(spec=spec):
                self.figures["figures"]["mark:flags"]["flag_mark"] = spec
                self.save()
                self.refused("{{mark:flags}}: a flag mark is a short symbol and the words, free "
                             "of numbers, that say what it marks")

    def phase_mark(self):
        """A disturbed phase's mark, in full and short, on every part of the row."""
        own = RENDER.render_results.phase_mark_pairs
        self.addCleanup(setattr, RENDER.render_results, "phase_mark_pairs", own)
        RENDER.render_results.phase_mark_pairs = lambda parts, row=None, labelled=True: [
            ("every part rests on tick-store's write, which held a remote login", "a login "
             "during tick-store's write")][:parts[0][0] == "against ArcticDB"] + own(
                 parts, row, labelled)

    def test_a_phase_mark_is_given_in_its_short_form(self):
        self.phase_mark()
        page = RENDER.render(self.root).text
        self.assertIn("a change in tick-store's favour, counted as missed; a login during tick-store's "
                      "write; inputs not alike", page)
        self.assertNotIn("which held a remote login", page)

    def test_a_changed_outcome_in_full_or_short_and_in_neither_refused(self):
        # Review R-B1: the full form's last words are true wherever it is quoted, and either
        # form is accepted; a verdict with neither is refused.
        full = ("(against ArcticDB) met on this run's figures, a change that favours tick-store, "
                "and missed on the replaced run's, so counted as missed in every count, ranking "
                "and first screen of the project's pages")
        short = "met on this run and missed on the replaced one, a change in tick-store's favour, " \
            "counted as missed"
        own = RENDER.verdict_value
        self.addCleanup(setattr, RENDER, "verdict_value", own)
        RENDER.verdict_value = lambda resolver, name, entry, marks=True: own(
            resolver, name, entry, marks).replace(short, full)
        self.assertIn(full, RENDER.render(self.root).text)
        RENDER.verdict_value = lambda resolver, name, entry, marks=True: own(
            resolver, name, entry, marks).replace(short + "; ", "")
        with self.assertRaisesRegex(RENDER.Refused, r"\{\{verdict:t11\}\} drops a mark "
                                                    r"RESULTS.md sets beside its verdict: "
                                                    r".\(against ArcticDB\) met on this run"):
            RENDER.render(self.root)

    def test_a_phase_mark_in_neither_form_is_refused(self):
        self.phase_mark()
        own = RENDER.verdict_value
        self.addCleanup(setattr, RENDER, "verdict_value", own)
        RENDER.verdict_value = lambda resolver, name, entry, marks=True: own(
            resolver, name, entry, marks).replace("; a login during tick-store's write", "")
        with self.assertRaisesRegex(RENDER.Refused, r"\{\{verdict:t11\}\} drops a mark "
                                                    r"RESULTS.md sets beside its verdict: "
                                                    r".every part rests on tick-store's write"):
            RENDER.render(self.root)

    def flag(self, reads):
        """A dagger token on the day's phases, and the ArcticDB warm Q1 flagged as timed while a
        page was swapped in."""
        path = self.root / f"results/compare/Linux-day-{COMMIT[:12]}.json"
        document = json.loads(path.read_text())
        document["systems"]["arcticdb"]["variants"]["h"]["queries"] = {
            "Q1": {"warm": {"swap_timed": {"flagged": True}}}}
        path.write_text(json.dumps(document))
        self.figures["figures"]["flag_x"] = {
            "what": "whether a phase is disturbed or swapped in, on the Ryzen", "kind": "day", "host": "Linux",
            "value": {"flagged": reads}, "words": {"true": "flagged", "false": "clean"}}
        self.save()
        self.insert("The phase is {{flag_x}}.")
        return RENDER.render(self.root).text

    def test_a_swapped_in_phase_is_flagged(self):
        self.assertIn("The phase is flagged.", self.flag(
            [{"system": "tickstore", "write": "B"},
             {"system": "arcticdb", "query": "Q1", "kind": "warm"}]))

    def test_a_read_that_names_its_variant_reads_that_variant(self):
        # Review P1-1: a figure from a setup other than the headline one, as ArcticDB's table
        # per stock, takes its dagger from its own phase.
        path = self.root / f"results/compare/Linux-day-{COMMIT[:12]}.json"
        document = json.loads(path.read_text())
        document["systems"]["arcticdb"]["variants"]["p"] = {"queries": {
            "Q1": {"warm": {"swap_timed": {"flagged": False}}}}}
        path.write_text(json.dumps(document))
        self.assertIn("The phase is clean.", self.flag(
            [{"system": "arcticdb", "variant": "p", "query": "Q1", "kind": "warm"}]))

    def test_a_phase_with_nothing_recorded_is_clean(self):
        self.assertIn("The phase is clean.", self.flag([{"system": "tickstore", "write": "B"}]))

    def test_a_move_between_the_runs_with_no_unknown_cause(self):
        self.insert("Between the replaced run and the current run ArcticDB's write rose.")
        self.refused("states a move between the replaced run and this one and does not say its "
                     "cause was not measured and is not known")

    def test_a_move_joined_to_a_cause(self):
        self.insert("Between the replaced run and the current run ArcticDB's write rose, the cause of "
                    "this move was not measured and is not known, as its input asymmetry shows.")
        self.refused("joins a move between the runs to a cause with 'asymmetry'")

    def test_a_move_said_as_the_results_pages_say_it(self):
        self.insert("Between the replaced run and the current run ArcticDB's write rose; the cause of "
                    "this move was not measured and is not known.")
        self.renders()

    def test_what_the_replaced_record_keeps_said_otherwise(self):
        self.insert("The replaced run's record keeps every figure of the writes.")
        self.refused("says what the replaced run's record keeps, and is not the sentence its "
                     "fields give")

    def test_a_verdict_that_drops_a_mark_is_refused(self):
        own = RENDER.verdict_value
        self.addCleanup(setattr, RENDER, "verdict_value", own)
        RENDER.verdict_value = lambda resolver, name, entry, marks=True: own(
            resolver, name, entry, marks=False)
        with self.assertRaisesRegex(RENDER.Refused, r"\{\{verdict:t11\}\} drops a mark "
                                                    r"RESULTS.md sets beside its verdict"):
            RENDER.render(self.root)

    def test_a_claim_that_rests_on_a_changed_outcome(self):
        self.figures["claims"] = [{"text": "so it leads", "holds": {"verdict_is": {
            "id": "T-11", "host": "Linux", "class": "missed"}}}]
        self.save()
        self.insert("And so it leads.")
        self.refused("rests on T-11 on Linux, whose outcome changed with the replaced run")


class NotCountedMark(unittest.TestCase):
    """Review R4-B: a part met by the rule and not counted gives its not-counted mark in the
    short form, naming the systems whose swapping made it so; a counted part gives none."""

    def context(self):
        row = {"id": "T-9", "host": "Linux", "target": {"at_most": 1}, "unit": " ms",
               "digits": 1}
        parts = [("Q2 warm", "1.0 ms", True, "results/compare/Linux-day-x.json", {},
                  {"unconfirmed": [("ArcticDB", "swapped", "5 pages here, 3 there")]}),
                 ("Q1 warm", "9.0 ms", False, "results/compare/Linux-day-x.json", {}, {})]
        resolver = types.SimpleNamespace(target_row=lambda spec, name: row,
                                         judged=lambda row, name: (parts, None))
        return types.SimpleNamespace(name="mark", resolver=resolver)

    def test_a_not_counted_part_s_mark(self):
        self.assertEqual(RENDER.not_counted({"id": "T-9", "host": "Linux", "part": "Q2 warm"},
                                            self.context()),
                         f"{RESULTS_CODE.NOT_COUNTED_SHORT}: "
                         f"{RESULTS_CODE.UNCONFIRMED_WHY['swapped']} (ArcticDB)")

    def test_a_not_counted_mark_of_a_counted_part(self):
        with self.assertRaisesRegex(RENDER.Refused, r"T-9's part 'Q1 warm' is counted, and a "
                                                    r"not-counted mark stands only beside"):
            RENDER.not_counted({"id": "T-9", "host": "Linux", "part": "Q1 warm"},
                               self.context())
        with self.assertRaisesRegex(RENDER.Refused, r"no one part 'Q3 warm'"):
            RENDER.not_counted({"id": "T-9", "host": "Linux", "part": "Q3 warm"},
                               self.context())


class NotCountedTie(unittest.TestCase):
    """Review C2-4: a not-counted token stands in the row or sentence of the part it names."""

    def resolver(self, part):
        lowest = {"id": "QL-4", "host": "Linux", "lowest_of": {}}
        write = {"id": "WT-4", "host": "Linux", "parts": [{"label": "against QuestDB", "value": {
            "path": ["systems", "tickstore", "variants", "@headline", "classes", "B", "write",
                     "seconds_median"]}}]}
        def query(name):
            return {"value": {"path": ["systems", "tickstore", "variants", "@headline",
                                       "queries", name, "warm", "median_us"]}}
        entries = {"q2": query("Q2"), "q3": query("Q3"),
                   "nc": {"value": {"not_counted": part}}}
        return types.SimpleNamespace(
            entries=entries,
            target_row=lambda spec, name: lowest if spec["id"] == "QL-4" else write)

    def test_a_not_counted_token_beside_its_part(self):
        resolver = self.resolver({"id": "QL-4", "host": "Linux", "part": "Q2 warm"})
        RENDER.not_counted_ties(resolver, ["| Q2 | {{q2}} | {{nc}} |"])
        RENDER.not_counted_ties(resolver, ["Q2 takes {{q2}}, {{nc}}."])
        with self.assertRaisesRegex(RENDER.Refused, r"\{\{nc\}\} gives QL-4's part 'Q2 warm', "
                                                    r"and nothing beside it reads that part"):
            RENDER.not_counted_ties(resolver, ["| Q3 | {{q3}} | {{nc}} |"])

    def test_a_not_counted_token_beside_its_query_of_another_kind(self):
        # Review C2, U3: the tie reads the part's query and its kind.
        resolver = self.resolver({"id": "QL-4", "host": "Linux", "part": "Q2 warm"})
        resolver.entries["q2_cold"] = {"value": {"path": [
            "systems", "tickstore", "variants", "@headline", "queries", "Q2", "cold", "mean_us"]}}
        with self.assertRaisesRegex(RENDER.Refused, r"\{\{nc\}\} gives QL-4's part 'Q2 warm', "
                                                    r"and nothing beside it reads that part"):
            RENDER.not_counted_ties(resolver, ["| Q2 cold | {{q2_cold}} | {{nc}} |"])

    def test_a_not_counted_token_of_another_row_s_part(self):
        resolver = self.resolver({"id": "WT-4", "host": "Linux", "part": "against QuestDB"})
        with self.assertRaisesRegex(RENDER.Refused, r"gives WT-4's part 'against QuestDB'"):
            RENDER.not_counted_ties(resolver, ["| Q2 | {{q2}} | {{nc}} |"])


class SetupMark(unittest.TestCase):
    """Review P1-27: a verdict not met in whole names every part met, those another setup beats
    before the setup mark and the rest after it, so each mark beside it has its part."""

    def value(self, parts, word=None):
        mark = RENDER.render_results.SHORT_SETUP + ", while another setup is faster"
        # The word by the parts' raw outcomes alone: the faster note here is a stand-in that
        # render_results.py's own marks would not read.
        word = word or RENDER.render_results.class_of([part[2] for part in parts])
        for name, value in (("verdict_parts", lambda *_: ({}, parts, None)),
                            ("marks_of", lambda *_: [(mark,)]),
                            ("verdict_class_of", lambda *_: word)):
            self.addCleanup(setattr, RENDER, name, getattr(RENDER, name))
            setattr(RENDER, name, value)
        return RENDER.verdict_value(None, "verdict:x", {"verdict": {}}), mark

    def test_every_part_met_is_named_beside_the_setup_mark(self):
        value, mark = self.value([("Q1 warm", None, False, None, None, {}),
                                  ("Q2 warm", None, True, None, None, {"faster": {"by": 1}}),
                                  ("Q5 cold", None, True, None, None, {})])
        self.assertEqual(value, f"missed in part; met on Q2 warm {mark}, and on Q5 cold")

    def test_a_part_met_and_not_counted_is_named_too(self):
        value, mark = self.value([("Q1 warm", None, False, None, None, {}),
                                  ("Q2 warm", None, True, None, None, {"faster": {"by": 1}}),
                                  ("Q5 cold", None, True, None, None,
                                   {"unconfirmed": [("QuestDB", True)]})])
        self.assertEqual(value, f"missed in part; met on Q2 warm {mark}, and on Q5 cold")

    def test_with_every_part_met_beaten_nothing_follows(self):
        value, mark = self.value([("Q1 warm", None, False, None, None, {}),
                                  ("Q2 warm", None, True, None, None, {"faster": {"by": 1}})])
        self.assertEqual(value, f"missed in part; met on Q2 warm {mark}")

    def test_a_row_missed_on_every_counted_part_says_so(self):
        # Review G1: where every counted part is missed and a part is met and not counted, the
        # word is of the counted parts, and the parts then named as met are the uncounted ones.
        parts = [("Q1 warm", None, False, None, None, {}),
                 ("Q2 warm", None, True, None, None, {"faster": {"by": 1},
                                                      "unconfirmed": [("QuestDB", True)]}),
                 ("Q5 cold", None, True, None, None, {"unconfirmed": [("QuestDB", True)]})]
        value, mark = self.value(parts, word="missed")
        self.assertEqual(value, f"missed on each counted part; met on Q2 warm {mark}, and on "
                         "Q5 cold")
        # With no part met, the word stands alone.
        value, _ = self.value([("Q1 warm", None, False, None, None, {})], word="missed")
        self.assertNotIn("counted", value)

class VerdictCarry(unittest.TestCase):
    """Review C4-3: a verdict's swap mark carries a query figure of the system, setup, query and
    kind it names (V4), and only a swap of this run, not of the replaced run alone (V2)."""

    def carried(self, earlier, label="Q2 warm"):
        part = (label, "1.0 ms", True, "x.json", {},
                {"swapped": [("questdb", "plain", earlier)]})
        phase = ("queries", "questdb", "plain", "warm", "Q2")
        resolver = types.SimpleNamespace(root=None, entries={"q2": {}, "verdict:x": {
            "verdict": {}}}, document_of=lambda path: {})
        for owner, name, value in (
                (RENDER, "verdict_parts", lambda *_: ({}, [part], None)),
                (RENDER, "rested_phases", lambda resolver, name: [(Path("x.json"), phase)]),
                (RENDER.render_results, "disturbance_entries", lambda root: []),
                (RENDER.render_results, "disturbed", lambda *_: False),
                (RENDER.render_results, "swapped_reads", lambda phases, document: True)):
            self.addCleanup(setattr, owner, name, getattr(owner, name))
            setattr(owner, name, value)
        RENDER.flags_carried(resolver, ["QuestDB took {{q2}} ms, {{verdict:x}}."],
                             {"q2": "283.8", "verdict:x": "met"})

    def test_a_verdict_s_swap_mark_carries_its_query_figure(self):
        try:
            self.carried(earlier=False)
        except RENDER.Refused as error:
            self.fail(f"a verdict's swap mark carries no query figure: {error}")
        with self.assertRaisesRegex(RENDER.Refused, r"\{\{q2\}\} shows a figure of x.json's "
                                                    r"queries questdb plain warm Q2"):
            self.carried(earlier=False, label="against QuestDB")

    def test_a_swap_of_the_replaced_run_alone_carries_nothing(self):
        with self.assertRaisesRegex(RENDER.Refused, r"\{\{q2\}\} shows a figure of x.json's "
                                                    r"queries questdb plain warm Q2"):
            self.carried(earlier=True)


class ShownReads(unittest.TestCase):
    """Review C4-1: every form is read through to what it takes, or names no timed phase, or
    is refused by name; none gives no reads unseen."""

    PATH = ["systems", "arcticdb", "variants", "h", "queries", "Q1", "warm", "median_us"]

    def reads(self, value, **entries):
        resolver = types.SimpleNamespace(entries={"x": {"value": value}, **entries},
                                         raw=lambda name: 1)
        return RENDER.shown_reads(resolver, "x")

    def test_each_operator_reads_its_items_and_filters(self):
        item = {"path": self.PATH}
        for key in RENDER.READ_THROUGH:
            with self.subTest(form=key):
                value = {"each": ["Q1"], "of": {"path": [*self.PATH[:5], "$", "warm",
                                                         "median_us"]}} if key == "each" \
                    else {key: [item, 2]}
                self.assertIn((self.PATH, "arcticdb", "h"), self.reads(value))
        for key in ("min", "max", "median"):
            for side in ("only_above", "only_below"):
                with self.subTest(form=key, filter=side):
                    self.assertIn((self.PATH, "arcticdb", "h"),
                                  self.reads({key: [{"constant": 1}], side: item}))

    def test_document_forms_and_counts_of_cases_read_what_they_take(self):
        self.assertEqual(self.reads({"items": self.PATH, "field": ["x"]}),
                         [(self.PATH, "arcticdb", "h")])
        self.assertEqual(self.reads({"where": self.PATH, "match": {}, "field": ["x"]}),
                         [(self.PATH, "arcticdb", "h")])
        self.assertEqual(self.reads({"count": self.PATH}), [(self.PATH, "arcticdb", "h")])
        self.assertEqual(self.reads({"count_cases": "k/w=*/avx2", "field": ["x"],
                                     "at_least": {"path": self.PATH}}),
                         [(["case", "k/w=*/avx2"], None, None), (self.PATH, "arcticdb", "h")])

    def test_a_form_that_reads_no_timed_phase_gives_nothing(self):
        for key in RENDER.NO_PHASE_FORMS:
            with self.subTest(form=key):
                self.assertEqual(self.reads({key: {}}), [])

    def test_a_form_the_rule_cannot_read_is_refused_by_name(self):
        with self.assertRaisesRegex(RENDER.Refused, r"x\}\}: the flag rule cannot tell what the "
                                                    r"form \['frob'\] rests on"):
            self.reads({"frob": [{"path": self.PATH}]})


class Prover(Tree):
    """Review WD-8: faults counted without the control, the record in its own terms."""

    PROVER = ('FAULTS = (\n    Fault("a-fault", "x"),\n    Fault("b-fault", "x"),\n'
              '    Fault("c-fault", "x"),\n    Fault("control", "x", control=True),\n)\n')

    def setUp(self):
        super().setUp()
        self.write("scripts/prove_checks.py", self.PROVER)
        self.record([("a-fault", "PROVEN"), ("b-fault", "UNDETECTED"), ("control", "UNDETECTED")])
        self.figures["kinds"]["proofs"] = {
            "what": "the prover's record", "files": {"any": "results/check-proofs.json"},
            "exception": {"why": "a run of its own", "says": "the prover's record",
                          "no_commit": True}}
        for count in ("listed", "covered", "proven", "narrowed", "controls_passed"):
            self.figures["figures"][f"proofs_{count}"] = {
                "what": f"the prover's {count}", "kind": "proofs", "host": "any",
                "value": {"prover": {"source": "scripts/prove_checks.py", "count": count}},
                "format": "{:d}"}
        self.figures["figures"]["proofs_controls_passed"].update(
            format=None, words={"true": "its control passed", "false": "its control failed"})
        del self.figures["figures"]["proofs_controls_passed"]["format"]
        self.save()
        self.insert("Of {{proofs_listed}} faults the record covers {{proofs_covered}}, "
                    "{{proofs_proven}} proven, {{proofs_narrowed}} on part of a step, and "
                    "{{proofs_controls_passed}}.")

    def record(self, entries, narrowed=()):
        self.write("results/check-proofs.json", json.dumps(
            {"faults": [{"fault_id": name, "verdict": verdict,
                         "whole_step": name not in narrowed}
                        for name, verdict in entries]}))

    def test_the_counts(self):
        self.assertIn("Of 3 faults the record covers 2, 1 proven, 0 on part of a step, and its control passed.",
                      self.renders())

    def test_a_control_caught(self):
        self.record([("a-fault", "PROVEN"), ("control", "PROVEN")])
        self.assertIn("Of 3 faults the record covers 1, 1 proven, 0 on part of a step, and its "
                      "control failed.",
                      self.renders())

    def test_a_record_of_faults_no_longer_listed(self):
        # The record covers what it covers of the list as it stands.
        self.record([("gone", "PROVEN"), ("a-fault", "PROVEN"), ("control", "UNDETECTED")])
        self.assertIn("Of 3 faults the record covers 1, 1 proven, 0 on part of a step, and its "
                      "control passed.",
                      self.renders())

    def test_the_faults_that_ran_part_of_their_step_are_counted(self):
        self.record([("gone", "PROVEN"), ("a-fault", "PROVEN"), ("b-fault", "PROVEN"),
                     ("control", "UNDETECTED")], narrowed=("gone", "a-fault"))
        self.assertIn("covers 2, 2 proven, 1 on part of a step, and", self.renders())

    def test_a_record_with_no_control(self):
        self.record([("a-fault", "PROVEN")])
        self.refused("the record holds no control")

    def test_the_committed_prover(self):
        faults, controls = RENDER.listed_faults(
            (REPO_ROOT / "scripts" / "prove_checks.py").read_text(encoding="utf-8"), "t")
        tree = ast.parse((REPO_ROOT / "scripts" / "prove_checks.py").read_text(encoding="utf-8"))
        names = [node.args[0].value for node in ast.walk(tree) if isinstance(node, ast.Call)
                 and getattr(node.func, "id", "") == "Fault" and node.args
                 and isinstance(node.args[0], ast.Constant)]
        self.assertEqual(sorted(faults + controls), sorted(names))
        self.assertEqual(controls, ["control-comment-only"])


class NotJudged(Tree):
    def pend(self):
        self.figures["kinds"]["later"] = {"what": "a file still to be measured",
                                          "pending": "it is measured at the freeze"}
        self.figures["figures"]["later_figure"] = {"what": "a figure still to come",
                                                   "kind": "later", "host": "any",
                                                   "format": "{:d}", "value": {"path": ["x"]}}
        self.save()
        self.insert("It took {{later_figure}} s.")

    def test_a_token_whose_kind_is_still_to_come_is_not_judged(self):
        self.pend()
        done = self.run_script("--check")
        self.assertEqual(done.returncode, RENDER.EXIT_UNJUDGED, done.stderr)
        self.assertIn("not judged: 1 of 9 tokens have no results file yet", done.stdout)
        self.assertIn("waiting, by kind of file: later (any) 1", done.stdout)
        self.assertFalse((self.root / "WRITEUP.md").exists())

    def test_a_missing_file_is_not_judged_until_the_page_exists(self):
        (self.root / RESULT).unlink()
        done = self.run_script("--check")
        self.assertEqual(done.returncode, RENDER.EXIT_UNJUDGED, done.stderr)
        self.assertIn("not judged: 5 of 8 tokens have no results file yet", done.stdout)
        self.assertIn("demo (macOS) 4", done.stdout)

    def test_a_missing_file_fails_once_the_page_exists(self):
        self.renders()
        (self.root / RESULT).unlink()
        done = self.run_script("--check")
        self.assertEqual(done.returncode, RENDER.EXIT_STALE)
        self.assertIn("WRITEUP.md exists, and 5 of its tokens have no results file", done.stderr)

    def test_not_judged_still_holds_every_rule_on_what_resolves(self):
        self.pend()
        self.insert("It ran 12 times.")
        self.refused("the template types the number '12' by hand")

    def test_list_exits_not_judged_with_tokens_waiting(self):
        self.pend()
        done = self.run_script("--list")
        self.assertEqual(done.returncode, RENDER.EXIT_UNJUDGED, done.stderr)
        self.assertIn("later_figure\twaits on later (any): it is measured at the freeze",
                      done.stdout)

    def test_a_draft_holds_what_resolves_and_the_waiting_tokens(self):
        self.pend()
        draft = self.root / "draft.md"
        self.assertEqual(self.run_script("--draft", str(draft)).returncode, RENDER.EXIT_UNJUDGED)
        text = draft.read_text(encoding="utf-8")
        self.assertIn("decodes at 1.23 ms", text)
        self.assertIn("It took {{later_figure}} s.", text)

    def test_check_sh_reports_not_judged_as_a_skip_and_a_failure_under_no_skips(self):
        tree = self.exported_copy()
        for name in ("docs/writeup", "results", "scripts/targets.json", "include",
                     "scripts/data_pins.json"):
            target = tree / name
            if target.is_dir():
                shutil.rmtree(target)
            elif target.exists():
                target.unlink()
        self.pend()
        for name in ("docs/writeup", "results", "include"):
            shutil.copytree(self.root / name, tree / name)
        shutil.copy2(self.root / "scripts/targets.json", tree / "scripts/targets.json")
        (tree / "WRITEUP.md").unlink(missing_ok=True)
        logs = self.root / "logs"
        env = dict(os.environ, CXX=os.environ.get("CXX", "c++"))
        script = str(tree / "scripts" / "check.sh")
        done = subprocess.run([script, "--log-dir", str(logs), "--only", "writeup-check"],
                              capture_output=True, text=True, env=env)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(summary(logs), {"writeup-check": "SKIP"})
        self.assertIn("not judged: 1 of 9 tokens have no results file yet", done.stdout)
        done = subprocess.run([script, "--no-skips", "--log-dir", str(logs), "--only",
                               "writeup-check"], capture_output=True, text=True, env=env)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertEqual(summary(logs), {"writeup-check": "FAIL"})

    def exported_copy(self):
        """This tree's tracked files, as test_check_sh.py copies them, under build/."""
        if check_hygiene.is_work_tree_top(REPO_ROOT):
            names = check_hygiene.tracked_files(REPO_ROOT)
        else:
            names = check_hygiene.exported_files(REPO_ROOT)
        tree = self.root / "tree"
        for name in names:
            source = REPO_ROOT / name
            if source.is_file():
                (tree / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, tree / name)
        (tree / "COMMIT").write_text("0" * 40 + "\n")
        return tree


def summary(logs):
    lines = (logs / "summary.tsv").read_text().splitlines()
    return {line.split("\t")[0]: line.split("\t")[1] for line in lines}


# A document of known answers for each form of the figure list (review WD-11). Each expected value
# is worked out in plain Python beside its expression, so the two compute it apart.
DOCUMENT = {
    "header": {"commit": COMMIT},
    "a": 7.5, "b": 2.0, "power": 4096, "exponent": 12, "word": "abcdefgh",
    "list": [3.0, 9.0, 1.0, 4.0], "flags": [True, False],
    "items": [{"name": "x", "v": 1.5, "kind": "p"}, {"name": "y", "v": 2.5, "kind": "q"},
              {"name": "z", "v": 6.0, "kind": "p"}],
    "columns": [
        {"name": "price", "codecs": [
            {"family": "pfor", "codec": "pfor_a", "exact": True, "bits": 9.0},
            {"family": "pfor", "codec": "pfor_b", "exact": True, "bits": 7.0},
            {"family": "pfor", "codec": "pfor_c", "exact": False, "bits": 1.0},
            {"family": "gorilla", "codec": "gorilla", "exact": True, "bits": 30.0}],
         "rows": 10},
        {"name": "size", "codecs": [
            {"family": "gorilla", "codec": "gorilla", "exact": True, "bits": 20.0}],
         "rows": 20}],
    "dods": {"values": 10, "zero": 4, "positive": {"2^0": 3, "2^3": 1},
             "negative": {"2^8": 1, "2^40": 1}},
    "far": {"values": 2, "zero": 1, "positive": {"2^48": 1}, "negative": {}},
    "short": {"values": 9, "zero": 1, "positive": {"2^0": 3}, "negative": {}},
    "wide": {"values": 1, "zero": 0, "positive": {"2^63": 1}, "negative": {}},
}
FORMS = [
    ("sub", {"sub": [{"path": ["a"]}, {"path": ["b"]}]}, 7.5 - 2.0),
    ("add", {"add": [{"path": ["a"]}, {"path": ["b"]}]}, 7.5 + 2.0),
    ("mul", {"mul": [{"path": ["a"]}, {"path": ["b"]}]}, 7.5 * 2.0),
    ("div", {"div": [{"path": ["a"]}, {"path": ["b"]}]}, 7.5 / 2.0),
    ("min", {"min": [{"path": ["a"]}, {"path": ["b"]}]}, 2.0),
    ("max", {"max": [{"path": ["a"]}, {"path": ["b"]}]}, 7.5),
    ("median", {"median": {"path": ["list"]}}, statistics.median([3.0, 9.0, 1.0, 4.0])),
    ("min only_above", {"min": {"path": ["list"]}, "only_above": {"path": ["b"]}}, 3.0),
    ("max only_below", {"max": {"path": ["list"]}, "only_below": {"path": ["a"]}}, 4.0),
    ("each", {"each": ["x", "z"], "of": {"path": ["items", {"name": "$"}, "v"]}}, [1.5, 6.0]),
    ("all", {"all": [{"above": [{"path": ["a"]}, {"path": ["b"]}]},
                     {"below": [{"path": ["b"]}, {"path": ["a"]}]}]}, True),
    ("all false", {"all": {"path": ["flags"]}}, False),
    ("any", {"any": {"path": ["flags"]}}, True),
    ("not", {"not": {"above": [{"path": ["a"]}, {"path": ["b"]}]}}, False),
    ("above", {"above": [{"path": ["b"]}, {"path": ["a"]}]}, False),
    ("below", {"below": [{"path": ["b"]}, {"path": ["a"]}]}, True),
    ("same", {"same": [{"path": ["b"]}, {"div": [{"mul": [{"path": ["b"]}, {"path": ["b"]}]},
                                                 {"path": ["b"]}]}]}, 2.0),
    ("log2", {"log2": {"path": ["power"]}}, 12),
    ("pow2", {"pow2": {"path": ["exponent"]}}, 4096),
    ("concat", {"concat": [{"path": ["word"]}, "-", {"path": ["word"]}]}, "abcdefgh-abcdefgh"),
    ("prefix", {"prefix": {"path": ["word"]}, "length": 3}, "abc"),
    ("is", {"is": [{"path": ["word"]}, "met"]}, False),
    ("name pick", {"path": ["items", {"name": "y"}, "v"]}, 2.5),
    ("items", {"items": ["items"], "field": ["v"]}, [1.5, 2.5, 6.0]),
    ("where", {"where": ["items"], "match": {"kind": "p"}, "field": ["v"]}, [1.5, 6.0]),
    ("count", {"count": ["items"]}, 3),
    ("count where", {"count": ["items"], "where": {"field": ["kind"], "equals": "q"}}, 1),
    ("codec_column", {"codec_column": "size", "field": ["rows"]}, 20),
    ("codec_columns", {"codec_columns": {"with_family": "gorilla", "except": ["size"]}},
     ["price"]),
    ("least", {"least": {"column": "price", "family": "pfor", "field": "bits"}}, 7.0),
    ("least not_family", {"least": {"column": "price", "not_family": "pfor", "field": "bits"}},
     30.0),
    ("codec", {"codec": "pfor_a", "column": "price", "field": ["bits"]}, 9.0),
    # Widths of 2, 10 and 42 bits: four zeros at 1 bit, three values at 2 + 2, the one that needs
    # 5 bits and the one that needs 10 at 3 + 10, and the one that needs 42 at 4 + 42.
    ("least_dod_bits", {"least_dod_bits": ["dods"]}, (4 * 1 + 3 * 4 + 2 * 13 + 46) / 10),
    # Past every width tried, a value takes 4 control bits and the 64-bit escape.
    ("least_dod_bits escape", {"least_dod_bits": ["far"]}, (1 + 68) / 2),
]


class Forms(unittest.TestCase):
    """Each form of the figure list on DOCUMENT, against an answer computed here."""

    def setUp(self):
        SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
        self.root = Path(tempfile.mkdtemp(dir=SCRATCH_ROOT))
        self.addCleanup(shutil.rmtree, self.root)
        self.figures = {"schema": RENDER.SCHEMA, "kinds": {"doc": {
            "what": "a document", "files": {"any": "results/doc.json"}}}, "figures": {}}
        (self.root / "results").mkdir()
        (self.root / "results" / "doc.json").write_text(json.dumps(DOCUMENT))
        (self.root / "src").mkdir()
        (self.root / "src" / "a.hpp").write_text("x\ny\n")
        (self.root / "src" / "b.hpp").write_text("z\n")
        (self.root / "src" / "c.txt").write_text(
            "BEGIN\nFault(1)\nFault(2)\nEND\nFault(3)\n")

    def value(self, expression):
        resolver = RENDER.Resolver(self.root, self.figures)
        entry = {"what": "a form", "kind": "doc", "host": "any", "value": expression}
        context = resolver.context("form", entry)
        return RENDER.evaluate(expression, context)

    def test_each_form(self):
        for name, expression, expected in FORMS:
            with self.subTest(form=name):
                self.assertEqual(self.value(expression), expected)

    def test_tree_forms(self):
        self.assertEqual(self.value({"lines": ["src/*.hpp", "src/a.hpp"]}), 3)
        self.assertEqual(self.value({"count_matches": r"^Fault\(", "source": "src/c.txt"}), 3)
        self.assertEqual(self.value({"count_matches": r"^Fault\(", "source": "src/c.txt",
                                     "between": ["^BEGIN$", "^END$"]}), 2)

    def test_figure_reference(self):
        self.figures["figures"]["base"] = {"what": "a", "kind": "doc", "host": "any",
                                           "value": {"path": ["a"]}}
        self.assertEqual(self.value({"sub": [{"figure": "base"}, {"path": ["b"]}]}), 5.5)

    def test_each_refusal_of_a_form(self):
        for expression, needle in (
                ({"same": [{"path": ["a"]}, {"path": ["b"]}]}, "and they differ"),
                ({"log2": {"path": ["a"]}}, "is not a power of two"),
                ({"pow2": {"path": ["a"]}}, "is no whole power"),
                ({"min": {"path": ["list"]}, "only_above": {"path": ["power"]}},
                 "no value to take the min of"),
                ({"each": [], "of": {"path": ["a"]}}, "which gives no items"),
                ({"all": {"path": ["list"]}}, "which are not true or false"),
                ({"not": {"path": ["a"]}}, "not of 7.5"),
                ({"concat": [{"path": ["a"]}]}, "is not text to join"),
                ({"prefix": {"path": ["a"]}, "length": 2}, "is not text"),
                ({"path": ["items", {"name": "nowhere"}, "v"]}, "0 items match"),
                ({"items": ["a"], "field": ["v"]}, "is no list of items"),
                ({"count": ["a"]}, "is no list to count"),
                ({"where": ["items"], "match": {"kind": "r"}, "field": ["v"]},
                 "no item of ['items'] matches"),
                ({"codec_columns": {"with_family": "gorilla", "except": ["volume"]}},
                 "are no gorilla columns"),
                ({"least": {"column": "size", "family": "pfor", "field": "bits"}},
                 "no exact codec of that family"),
                ({"codec": "nowhere", "column": "price", "field": ["bits"]}, "no one codec"),
                ({"least_dod_bits": ["short"]}, "do not add up to its 9 values"),
                ({"least_dod_bits": ["wide"]}, "wider than 64 bits"),
                ({"lines": ["src/*.cpp"]}, "matches no file"),
                ({"count_matches": "x", "source": "src/c.txt", "between": ["^NO$", "^END$"]},
                 "to count between"),
                ({"mystery": 1}, "unknown expression"),
                ({"sub": [{"path": ["word"]}, {"path": ["a"]}]}, "is not a number")):
            with self.subTest(expression=expression):
                with self.assertRaises((RENDER.Refused, RESULTS_CODE.TargetError)) as caught:
                    self.value(expression)
                self.assertIn(needle, str(caught.exception))

    def test_formats(self):
        for value, entry, expected in (
                (1234.5, {"format": "{:,.2f}"}, "1,234.50"),
                (1234.0, {"format": "{:,}"}, "1,234"),
                (1234, {"format": "{:d}"}, "1234"),
                (1234.5, {"format": "{:.1f}", "scale": 0.001}, "1.2"),
                ("parquet", {"format": "system"}, RESULTS_CODE.SYSTEM_LABEL["parquet"]),
                (["a", "b"], {"format": "list"}, "a, b"),
                ([], {"format": "list", "empty": "none"}, "none"),
                ("words", {"format": "text"}, "words"),
                (True, {"words": {"true": "yes"}}, "yes")):
            with self.subTest(entry=entry):
                self.assertEqual(RENDER.formatted(value, entry, "t"), expected)
        for value, entry, needle in (
                ("nowhere", {"format": "system"}, "is no system"),
                ([], {"format": "list"}, "an empty list, and no words for one"),
                ("two\nlines", {"format": "text"}, "is not one line of text"),
                (1, {"words": {"true": "yes"}}, "words for 1"),
                (False, {"words": {"true": "yes"}}, "is false on these results")):
            with self.subTest(entry=entry, value=value):
                with self.assertRaises(RENDER.Refused) as caught:
                    RENDER.formatted(value, entry, "t")
                self.assertIn(needle, str(caught.exception))

    def test_a_target_s_figure_is_the_targets_block_s(self):
        # The essay's figure for a part and render_results.py's are one computation.
        definitions = {"rows": [{"id": "T-9", "host": "any", "target": {"at_most": 8.0},
                                 "digits": 2, "unit": " bits", "parts": [
                                     {"label": "p", "file": "results/doc.json",
                                      "value": {"div": [{"path": ["a"]}, {"path": ["b"]}]}}]}]}
        (self.root / "scripts").mkdir()
        (self.root / "scripts" / "targets.json").write_text(json.dumps(definitions))
        resolver = RENDER.Resolver(self.root, self.figures)
        value = resolver.target_figure("t", {"target": {"id": "T-9", "host": "any",
                                                        "part": "p"}})
        self.assertEqual(value, 7.5 / 2.0)
        parts, _ = RESULTS_CODE.judged_parts(definitions["rows"][0], self.root)
        self.assertEqual(parts[0][1], "3.75 bits")


class Verdicts(unittest.TestCase):
    """Review WD-12: render_results.py's verdict code on hand-built parts, apart from both
    renderers."""

    def parts(self, *verdicts):
        return [(f"p{index}", "x", met, None, None) for index, met in enumerate(verdicts)]

    def test_verdict_class(self):
        unjudged = RESULTS_CODE.Unjudged("this code")
        for verdicts, expected in (
                ((True,), "met"), ((True, True), "met"), ((False,), "missed"),
                ((False, False), "missed"), ((True, False), "missed in part"),
                ((False, True), "missed in part"), ((unjudged,), "not judged"),
                ((True, unjudged), "not judged in part"),
                ((False, unjudged), "missed in part"), ((True, False, unjudged), "missed in part")):
            with self.subTest(verdicts=verdicts):
                self.assertEqual(RESULTS_CODE.verdict_class(self.parts(*verdicts)), expected)
        self.assertEqual(RESULTS_CODE.verdict_class(None), "not judged")

    def test_verdict_of(self):
        unjudged = RESULTS_CODE.Unjudged("this code")
        for verdicts, expected in (
                ((True, True), "met"), ((False, False), "missed"),
                ((True, False), "met on (p0); missed on (p1)"),
                ((False, True), "met on (p1); missed on (p0)"),
                ((unjudged,), "not judged on this code"),
                ((True, unjudged), "met on (p0); not judged on this code for (p1)"),
                ((None, None), "not judged: no published figure, reported as measured")):
            with self.subTest(verdicts=verdicts):
                self.assertEqual(RESULTS_CODE.verdict_of(self.parts(*verdicts)), expected)
        with self.assertRaises(RESULTS_CODE.TargetError):
            RESULTS_CODE.verdict_of(self.parts(True, None))


class TheList(unittest.TestCase):
    """The committed figure list and template, as the render reads them."""

    def setUp(self):
        self.figures = json.loads((REPO_ROOT / RENDER.FIGURES_PATH).read_text(encoding="utf-8"))
        self.template = (REPO_ROOT / RENDER.TEMPLATE_PATH).read_text(encoding="utf-8")

    def test_the_list_and_the_template_hold_every_rule_that_needs_no_results(self):
        RENDER.check_list(self.figures)
        body, _ = RENDER.body_of(self.template)
        names = RENDER.tokens_of(body)
        self.assertIsNone(RENDER.opening_problem(body))
        resolver = RENDER.Resolver(REPO_ROOT, self.figures)
        RENDER.check_entries(resolver, names, resolver.factors)
        self.assertEqual(RENDER.typed_numbers(body, self.figures["not_results"]), [])
        self.assertEqual(sorted(set(names) - set(self.figures["figures"])), [])
        self.assertLessEqual(RENDER.word_count(body), RENDER.WORDS_AT_MOST)

    def test_every_kind_has_a_commit_or_is_a_declared_exception(self):
        for kind, spec in self.figures["kinds"].items():
            exception = spec.get("exception")
            if exception:
                self.assertTrue(exception.get("why") and exception.get("says"), kind)

    def test_every_targets_pattern_is_one_kind(self):
        definitions = json.loads((REPO_ROOT / RENDER.TARGETS_PATH).read_text(encoding="utf-8"))
        resolver = RENDER.Resolver(REPO_ROOT, self.figures)
        for row in definitions["rows"]:
            for spec in ([row["lowest_of"]] if "lowest_of" in row else row.get("parts", [])):
                resolver.kind_of_pattern(spec["file"], row["id"])



class RecordOf(unittest.TestCase):
    """Review R-D1: a kind of one file a run, such as the disturbance records, takes the file at
    the commit of the kind whose run it records, so two records never make a token read two."""

    def setUp(self):
        SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
        self.root = Path(tempfile.mkdtemp(dir=SCRATCH_ROOT))
        self.addCleanup(shutil.rmtree, self.root)
        (self.root / "results").mkdir()
        for commit in ("aaaaaaaaaaaa", "bbbbbbbbbbbb"):
            (self.root / "results" / f"run-{commit}.json").write_text(
                json.dumps({"header": {"commit": commit + "0" * 28}}))
            (self.root / "results" / f"record-{commit}.json").write_text(
                json.dumps({"commit": commit + "0" * 28}))
        (self.root / "results" / "run-bbbbbbbbbbbb.json").unlink()

    def resolver(self, **record):
        kinds = {"run": {"what": "a run", "files": {"any": "results/run-*.json"}},
                 "record": {"what": "its record", "files": {"Linux": "results/record-*.json"},
                            "commit": ["commit"], **record}}
        return RENDER.Resolver(self.root, {"kinds": kinds})

    def test_the_record_of_the_runs_commit_is_read(self):
        path, _ = self.resolver(record_of="run").file_of("record", "Linux", "t")
        self.assertEqual(path.name, "record-aaaaaaaaaaaa.json")
        with self.assertRaisesRegex(RENDER.Refused, "matches 2 files"):
            self.resolver().file_of("record", "Linux", "t")


if __name__ == "__main__":
    unittest.main()
