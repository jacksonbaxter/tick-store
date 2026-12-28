# How the results pages are checked

What three of `scripts/check.sh`'s steps hold the results pages, the essay and the results files
to, beyond the steps the README's "Checks" section lists, and what each does not check.

`render_results.py --check` also holds the first screen to its rules. The pitch, headings
included, runs to at most `max_words` words, 100; a line is a heading only as GitHub shows one,
so `#It` is prose. Each figure in it is the one the results give now, and any other number is a
text `scripts/targets.json` lists with its reason, found once. Such a number is compared with no
results file: the check holds it to its listing and its count alone. A figure read from a timed
phase in which the records list a disturbance, or flag a page swapped in, must stand with that
phase's mark in brackets beside it, as the first screen gives such a mark. Each heading and
sentence is one of three things: a claim, a whole sentence listed under `claims` that must hold on
the results, holds the words its target lists for its bar and names the one machine it is judged
on, so a new results file that turns a verdict stops the check at the sentence to change; a
sentence holding a figure; or a text listed as stating no result, with its reason. A claim that
pairs figures or names the fastest is held on the replaced run's file as well wherever one is
kept, and one marked `on_replaced` is refused if none is; a claim that names the replaced run's
file as its own is refused. No claim rests on a part met by the rule and not counted: a claim on
that part's target, or one comparing two figures that part compares, is refused, and so is one
ranking tick-store below or ahead of a system on that part's query and kind, whatever the
variants. A claim ranking two other systems on such a part is refused too, though it favours
neither side: the rule fails safe. A word that ranks or judges, such as fastest, least, below, less, ahead or keeps up,
must sit inside a claim or a figure's words, headings included. Each table row says what it is,
then its bar and the bar's source, then what was measured, from a template whose figures are
named values read from the results files: a template that types a figure, names a value it is not given, or is given one it does not name
stops the render, and a lowest of the other systems takes every other system the comparison
ran. The list under the table, under its own heading, opens with a lead-in giving the targets
shown and the count of other rows, then names every part of a target with a row on the screen that
the table leaves out, one item a verdict class, the met parts too, and counts every other
target-and-machine row by verdict, a row's class taken from its counted parts alone, so a part met by the rule and not
counted makes no row met or missed in part. It names parts that carry the same marks together,
each mark once, under their machine and setup, and opens the class of parts met and not counted
with a gloss that fits their reasons; there a not-counted mark stands in for the swap mark of the
same systems, and names beside it each side only the earlier run flags, so the screen names every
side either run flags, as RESULTS.md does. It is checked apart from the code that writes it, by verdict classes of its own: each
such part named whole, with each of its marks, under its machine and nothing else named, the
gloss the one its parts' reasons give, each count the targets' own, the lead-in the one the
screen's targets and count give,
each target asked for named under its own count, and what is shown, named and counted adding up
to the whole table; the sentence under the table must give its row's verdict. A plain name is
one target's, and one part's, on a machine. The table must hold a miss. The whole screen names
no target id and no query's name, introduces each machine once, by what it is, holds no
character a reader cannot see and no figure in a character other than digits, and ends at the
first heading after the table. What it does not check is that the prose is true beyond those
figures and claims: a sentence with a figure, or one listed as stating no result, is read only
for ranking words, so it can mislead without one, as can a number written in words; a claim's
words beyond those its target lists, a plain name that misdescribes its target, or a bar whose
words drift from its target in `BENCHMARKS.md` would all pass.

`render_results.py --check` also holds a comparison verdict to the run it replaced. A comparison
file a later run replaced stays, bytes unchanged and pinned by its SHA-256 under
`replaced_comparison_files`, in `results/compare/replaced/`, and each comparison target is judged on
it as well; where it lacks a figure, the part is judged on the clock it keeps and the row says
so. Where the two outcomes differ, the row gives both runs' figures and outcomes and says beside
the verdict whether the change favours tick-store, and every count, claim and line of the first
screen takes the less favourable, which the checks work out from both runs apart from the code
that writes the verdict. A write verdict against other systems says, from each write's record,
whose input was in memory before the clock started and whose was read from disk inside it, the
bytes read from the device inside the clock, what engine-only holds, and that engine-only does
not take the reads out. A verdict that rests on a timed phase in which
`results/disturbances-<commit>.json` records something else running, such as a login or the
host's backup job, says so beside it, with the replaced run's figure there; the file's shape,
spans and places in the documents are checked. RESULTS.md's benchmark tables mark each row that
holds such a case " (disturbed)" beside its case or kernel, the mark covering every figure in the
row, a kernel row's medians, range, spread and counters among them, as the block's legend says;
its comparison tables mark each timed figure they show from such a phase. So an entry is marked
on the verdicts and figures the generated pages show; an entry in a phase no page shows, such as
a slice setup no table gives, is in the record only. A figure typed by hand on
`compare/README.md` or `BENCHMARKS.md` is not held to the disturbance records: nothing checks
that one quoted from a phase with an entry says so. A part met by the rule whose swap or disturbance
mark falls on another system's side, and which the replaced run does not confirm, keeps its word
and its mark and is counted nowhere; its mark names every side either run flags as swapped in, in
RESULTS.md with each run's pages read from both records and on the first screen by system, a side
only this run flags by its swap mark and one only the earlier run flags as such, and a write side gives the pages both runs swapped in over the whole
write phase, which is wider than the clock, so the swapping is not placed inside the timed write. No results page, the essay included, may hold a
sentence saying tick-store writes faster than a system whose write read its input from disk inside
its clock: the rule reads the whole prose of `README.md`, `RESULTS.md`, `BENCHMARKS.md`,
`compare/README.md` and `fuzz/README.md`, a wrapped sentence whole, and names the page and line.
With no replaced file and no disturbance file, nothing is marked. What it does not check
is the disturbance list itself, made by hand from the host's logs: an event left out of it marks
nothing, and a faster write said in other words than the rule's passes. Nor does it read
`docs/NOTES.md`, `docs/TASKS.md`, `docs/REVIEW.md` or `research/`, the working record, which quotes
each run's verdicts as they stood.

`render_writeup.py` holds the essay to `docs/writeup/figures.json`, its figure list; the
template, the page and `scripts/targets.json` are fixed in the script, not chosen by the list. No
digit stands in `docs/writeup/WRITEUP.template.md` outside a token of the list, a host's name or a
text the list declares no result, with its reason and the places it may stand, and a declared text
holding a number with a unit is refused. A token names its results file by kind and host, by a
pattern under `results/` with one `*` where the commit goes, so a file measured again still
resolves and two files of a kind stop the render. Every value reaches a results file, a count of
the tree, a constant read from the code with its comments blanked, or a bar; a number written into
the list must be one of its declared factors, such as bytes in a GB. A token may not read what its
results file lists as not established, as a diagnostic summary lists what its run's raw output
did not show. A verdict is
`render_results.py`'s own; a bar is the target's value, shown exactly with its sign; a target's
figure is the row's own part, printed on the same side of its bar as its verdict; and a gap is
never printed as none. Every file a token reads names one measured commit, but for the exceptions
the list declares with their reasons, which the essay names through a generated token. A file
measured at another commit is taken only where every path that the files read at the measured
commit measure, by `check_ties.py`'s own kinds, and their input pins are the same at both
commits, as `git diff` shows, each commit resolved first as below, through
`scripts/commit_ids.py`; that is not judged in a tree with no history. A file under a pin of `scripts/data_pins.json` is read only
through a kind that declares the pin, and each paragraph showing its figures says so. A word that
compares, ranks or judges, or a number in words, must sit inside a claim of the list whose
condition reads the figures its sentence prints, or be carried by a token; the Missed targets and
Not judged sections hold exactly the rows of those verdicts; every verdict carries each mark RESULTS.md sets beside it, taken from render_results.py's own
functions and held as its rule for a hand-written quote holds the other pages: an outcome the
replaced run judges otherwise in full, a disturbed or swapped-in phase in full or in the short
form the README's first screen uses, and, for a write against other systems, the clause saying
whose input was in memory and whose was read from disk inside the clock, with the bytes read; a
verdict the replaced run judges otherwise rests no claim; and render_results.py's rules that no
sentence says tick-store writes faster than a system whose clock holds its disk reads, that a move
between the replaced run and this one is said with its cause not measured and not known, and that
what the replaced record keeps is said as its fields give it, hold on the essay as on the other
pages. A verdict missed on every part it counts while a part is met by the rule and not counted
reads "missed on each counted part", so the parts it then names as met are those not counted. A
figure read on one host must be
described as that host's. The essay must run 2,500 to 4,060 words as macOS's `wc -w` counts the
rendered page in the C locale, its tables, marks and generated line included, and a page that
macOS's `wc -w` in a UTF-8 locale counts otherwise is refused, as that count ends a word at a dagger
with no space after it. GNU coreutils 9.12's `wc -w`, run here, counted the essay as macOS's does
in the C locale, but it too ends a word at a byte 0xA0 there, so `x†y` is two words to it: it
agrees only on a page the UTF-8 rule takes ([R8-1](REVIEW.md#the-final-reviews-ci-run-at-a6ff17f-r7)).
The `wc -w` on GitHub's ubuntu-24.04 runner counted a test's page one word fewer, its one run with
no printable ASCII character being a `≤` standing alone; that it counts no run without a printable
ASCII character is a reading of that one count, as no other mark went through it, and it gives no
count of the essay ([R8-2](REVIEW.md#the-final-reviews-ci-run-at-a6ff17f-r7)). The test asks the
host's `wc` whether it counts a lone `≤` and holds it to the count of that answer's kind. It opens with one paragraph of three sentences, each holding a token. Two marks stand only
through their own tokens and are typed nowhere: a diagnostic kind's note mark and the flag's
dagger, each defined once, by its token, in the first block it stands in, the note mark only in a
block showing its kind's figures. A flag stands straight after a token whose figure rests on what
it flags: a query and kind or a class's write, of its system and, where both name one, its
variant, or a bench case; a figure whose expression fixes no system is not beside it. Every
figure from a phase the disturbance records place a disturbance in, or the record flags as timed
while pages were swapped in, carries in its sentence or table row a flag of that phase or the
verdict whose marks name it, through whatever its expression reads: each item and filter of a
ratio, product, sum, difference, minimum, maximum, median or other operator, a results file's
items, and every bench case a median or count over cases takes, a same held to its first item
and a minimum or maximum of figures with no filter to the one it takes. A form that reads the
code, the targets or a codec or size field names no timed phase, and a form the rule cannot read
is refused by name. A sentence ends at ., ! or ? before a letter of either case, a token, a bold
lead-in, a code span, a bracket or a quote mark, so one starting "tick-store" stands alone. A
verdict's swap mark carries a query figure of its system, setup, query and kind, and only a
swap of this run. A write verdict's input
clause may stand short, its bytes kept, only where it points to the method section and that section
says what engine-only may still hold; the section gives `render_results.py`'s input note whole,
through a token that gives the note alone. A not-counted token stands in the sentence or table row
of a figure of the query and kind, or write, of the part it names. A verdict judged on the replaced
run's figures names that run, at its own commit, in the commit sentence. Until every file it reads
is committed there is no `WRITEUP.md`, and the step is not judged, naming how many tokens and checks
wait and on what, which is a failure under `--no-skips`; once the page exists, a missing file or a
page that differs from a fresh render fails. In a tree exported with git archive, as the Linux
host holds it (`check_hygiene.exported_tree`, the rule `check.sh` uses), the commit sentence's two
tokens, the measured commit and its exceptions, wait for git history. Where nothing else waits,
the step holds the rest of the page to a fresh render character by character, each of those
tokens to one text wherever it stands, and the bound and the UTF-8 count to the page as it stands,
then skips, as check-ties and render-check do there for the same lack, a failure under
`--no-skips`. What the commit sentence says, and git's comparison of the commits behind it, is not
checked in an export. The two tokens stand side by side, so in an export the whole of that line
from "at commit `" to its last full stop is free text, but for one literal backtick that must
still stand between the two tokens' texts ([R10-3](REVIEW.md#the-final-reviews-ci-run-at-a6ff17f-r7)): another commit there, or a word dropped
from it, still gives the skip, held only by the bound and the UTF-8 count, and only a checkout
checks it ([R9-3](REVIEW.md#the-final-reviews-ci-run-at-a6ff17f-r7)). Any other refusal or waiting token fails there as in a checkout. There
too the script tests that need this repository's own history skip, each with its reason:
`test_render_check_names_how_the_g3_file_is_tied`, the three of `EveryFaultApplies`, which clone
HEAD, and `test_git_env.py`'s decoy test, as an exported tree has no history to make a decoy of
([R7-4, R7-5](REVIEW.md#the-final-reviews-ci-run-at-a6ff17f-r7), [R9-2](REVIEW.md#the-final-reviews-ci-run-at-a6ff17f-r7)). What it does not check is that the prose is true
beyond its figures, claims and verdicts: a sentence that misleads with no judging word, a verdict
token set beside the wrong target, a line of the list that misdescribes what its entry reads, a
number after a letter, as in a version, and the content of the profiler and counter summaries in
`results/diag/`, which no separate validator re-reads, would all pass. Nor does it compare a flag's
file and host with its figure's; hold a flag to the side of a ratio it marks; hold a figure of a
fuzzing or gate run, a read-back or a capacity part to a flag, though their verdicts carry the
marks; tie a not-counted token of a query part to the part's system, only to its query and kind;
check the words an exception that names its own commit gives; hold a flag that prints no mark
to carry nothing by a test, which the page's own check does on today's data; or hold the sort's net, whose guard
that it is a cost lives in the list's `only_above` and in no check. "Straight after" is the token before the flag in
its cell or sentence, so words between them pass, and an abbreviation's stop before a word ends a
sentence too; the essay has none. Two right pages are refused: a flag in a table
column of its own, not straight after its figure, and the input note after a lead-in such as "On
inputs:", which joins it to other words.

`results/fuzz-gate-8616263b7561.json` holds the fuzzing's bound-seed gate: each named seed of
`fuzz/bound_seeds.txt` run alone through its fuzz target five times on each host, 310 runs, with
each run's exit, findings, executed units, time an execution, wall time and load, and on Linux each
processor's busy share, the processes started and whether the sibling core's busy process ran at its
start and its end. `scripts/gate_results.py` assembled it after the runs, from each host's raw
records, on 2026-11-25 and again on 2026-11-26, when one sentence of its header was reworded; it
times nothing, and a record that disagrees with the runner's own table or the gate's verdicts
stops it. `scripts/check_gate.py` refuses a file whose shape or name is not the
assembler's, that holds a machine's path or name, or whose bar is not half of `fuzz/launch.txt`'s
timeout; a run field not of the form the assembler writes there: a count that is not a whole number,
a time an execution or a load that is not a finite number of at least 0, -0.0 included, a start or
end that is not a real UTC time or an end before its start, a busy share outside 0 to 100 or past
one decimal, and a target not its seed's own; a header whose words are not the assembler's, whose
list is not the tree's `fuzz/bound_seeds.txt` by its SHA-256, or whose day of assembly is before its
last run's; a file that misses a seed or a run, gives other than exactly five runs a seed or numbers
them otherwise; a time an execution that is not its own fields'; a run marked pass or fail contrary
to the gate's rule; or a summary its runs do not give, in value, in type and in the order of its
keys; and a disturbance entry in a gate run that names no run of the file, whose span is not two UTC
times, start first, or misses its run. `render_results.py` runs that check before it renders the
gate's block in `fuzz/README.md`, and `--check` fails when the block differs from a fresh render.
`check_ties.py` gives the file a kind of its own, `fuzz-gate`: the fuzz binaries and their inputs at
the file's commit, without the fuzzing runs' launcher, which did not run the gate, its assembler
compared from the commit that wrote the file. What they do not check: the raw records, which are not
in the repository, so the file is held to the assembler's reading of them and to its own sums, and a
repeated line in a host's step log, which only the assembler could see and which it takes the last
of (docs/TASKS.md keeps it open); a run's fields against each other, so a wall time shorter than its
libFuzzer time, a span far from its wall time, runs that overlap in time, an extra cpu's busy share
or a load of 1e308 would pass; a day of assembly after today, which only the clock could refuse,
making the check's result depend on the day it runs; the busy shares, the load and the processes
started, which the gate held to no rule and the file keeps unjudged; and the untracked runner that
ran the gate, which no kind ties.

`check_ties.py` examines every file under `results/`, and fails one of no kind. It refuses a
commit that does not resolve, by the rules below, a symbolic link git tracks in a compared path, and any git command
that fails, naming it: a missing object, a `.git` git cannot read (named so whether or not a
checkout holds the tree), a folder inside a checkout
given as the checkout, or a results folder outside it. A pin names its file by its exact path
under `results/`, from a set fixed in the script, and a line in the pins file for any other name
is refused. A results file not committed as it is is not judged against what assembled it, but
told to be committed first, a skip, which `--no-skips` fails. A committed result that another
file copies figures from ties that file through the fields its assembler reads, compared by
value, not through its bytes: the store-size files and the store estimate read the capacity
file's day and, on that day only, each compared system's stored bytes (with the variant and
outcome, for the store-size file). Each field is a JSON path written out in the script beside
the assembler's lines, and a test runs each assembler on a probe that notes every key it reads.
A moved field unties the file, a field nothing reads does not, and the second day's store-size
file is tied to the day alone. What it does not check: what
assembled a file is compared with the last commit that wrote the file, so any later commit of
the file, by hand or not, resets that comparison, and nothing shows the bytes are what the
assembler wrote; a new file this checkout's own excludes hide is not seen; and it compares the
work tree, which CI's clean checkout makes the commit.

Commit ids written before I rewrote this repository's history in December 2026 name commits of
the earlier history, which a clone of this one does not hold (docs/NOTES.md, Commit ids written
before the rewrite). `scripts/commit_ids.py` resolves each stored id a check or a render hands to
git: to the commit itself where it is HEAD or an ancestor of HEAD, or, where the id is a form of
exactly one row of `scripts/commit_ids.csv`, the row's `cited_id` or a prefix of it of at least 7
hex digits, to that row's commit, which must be HEAD or an ancestor of HEAD and have the row's
tree. A row wins over the history for a form it matches. Anything else is refused with its
reason: a form of two rows, a row whose commit is outside HEAD's history or has another tree, a
row whose own id is a form of a commit of HEAD's history, which would send that commit elsewhere,
and a commit merely in the store, on another branch or left by the rewrite, which a fresh clone
would not hold. A form that is also a ref's name, which git reads first, is not taken for an id,
and the reason says so. `check_ties.py` resolves each results file's commit and each pin's before it asks git
anything, and names the id as the file carries it. `render-check` runs G-3's validator,
`scripts/check_fuzz.py`, unchanged, through `scripts/check_fuzz_resolved.py`, which hands its git
calls the resolved commit and answers one the resolver refuses as git answers for a commit it
does not hold, so `check_fuzz.py` prints its own refusal, with the resolver's reason beside it,
in a shallow clone too where the resolver refused. `writeup-check` resolves the two commits it
compares before `git diff`, and where the page exists and a token waits, it prints what the
token waits on with the reason. `check-ties` also holds the map, a line for each problem:
it is well formed (the header `cited_id,commit,tree`, three columns, the hex lengths, sorted, no
id twice, no row's id a form of another's); each row's commit is in HEAD's history with the row's
tree; no row's id is a form of a commit of HEAD's history; each row's id stands as a whole word
in a tracked file other than the map, so no row stays that nothing cites; and no hex word of a
tracked text file is a form of two rows. 488 of the map's 500 rows are 7 hex digits, so a later
commit whose id happens to begin with one of them, about two in a million for each commit, would
make `check-ties` fail by the rule on a row's id; that commit is then made again before it is
published, so that its id differs. A missing map is named in a line of its own where an
id is refused for want of it. Where an id must
resolve, each that does not fails: a commit key's value anywhere in a results file, the id in a
results file's name where its kind's pattern carries one, the id in each name a pin of the pins
file gives, and every hex word of 7 to 40 characters holding a letter and a digit, not after `0x`, in the
tracked text files under `scripts/`, `tests/`, `faults/`, `.github/`, `compare/`, `fuzz/`,
`bench/`, `src/`, `include/` and `cmake/`, but the Markdown, the map and a patch's `index` lines.
A word there that is no commit of this repository stands in `check_ties.py`'s `NOT_IDS` with its
reason, and an entry no scanned file holds fails. In a shallow clone a commit the clone lacks or
cuts short of is not judged, as before the map, and in an exported tree only the map's form is
held. What it does not check: that an earlier commit had the tree its row gives, which only the
earlier history can show; an id written in digits alone, or a hex word in prose, which cannot be
told from a number or a word, so such an id is held through its row only; under the strict
folders, an id glued to a letter g to z or to an upper-case letter before or after it, an id in
upper case, an id of the letters a to f alone, a run of more than 40 hex characters, and an id in
a tracked file's name, as the scan reads the files' text, so those too are held through their
rows only; and the scripts run by
hand that record or compare commits, `compare/run.py`, `scripts/fuzz_results.py`,
`scripts/gate_results.py` and `scripts/diag_summary.py`, which do not resolve through the map.

The fault proof record, `results/check-proofs.json`, is kept by the content of what it proves,
not by a commit's id. `scripts/prove_checks.py` writes it in the schema
`tick-store-check-proofs-3` with `content_key`, `sha256:` and 64 hex digits: the SHA-256 over the
mode, blob id and path of every file of HEAD's tree outside its `NOT_CODE` (the record itself,
`results/coverage.json`, every `*.md` file, `faults/` and the prover), read from the tree with
git's own pathspecs, the paths `git rev-list -1 HEAD -- . <NOT_CODE>` looks at. No commit id,
date or name enters it, so two commits with the same tree have the same key. The prover keeps a
stored record only if it is of that schema and its key is the one computed now; a record of the
old schema, with no key or with another key counts for nothing. `source_commit` stays in the
record, the last commit that changed a keyed file, for its reader: the README's proofs paragraph
prints it. `check-ties` holds the record the same only if its key equals the one the prover's
own function computes from HEAD's tree and no keyed path differs from HEAD or is new; otherwise
it differs, with a line that says which. Its `source_commit` must still resolve, as every commit
a results file names, but no longer decides: the record carries it as information, and
`check-ties` only resolves it. The key is blind to the history: it holds the keyed files' modes,
blobs and paths at HEAD and nothing else, so a record is kept at any commit whose keyed tree is
the same, whatever its history. At `7880c813e`, the first tip of this history, whose tree is the
earlier tip's, CI's repo jobs failed `py-scripts`, `check-ties`, `render-check` and
`writeup-check`, so a record kept by content and made at the earlier tip would have been kept
where those baselines fail. The prover runs a fault's step unfaulted first and says BASELINE
FAILED when that fails (`prove` in `scripts/prove_checks.py`); at that commit that is the case
for a fault judged on one of those four steps, and a fault judged on a step that passed there is
put through the proof there as anywhere, its baseline passing. A verdict already stored under
the key, PROVEN or a control's UNDETECTED with the fault's own fingerprint, is not run again
unless `--force` is given, so the record read alone would not show those four baselines failing.
The steps that read the history, `check-ties`, `render-check` and `writeup-check`, and
`check-ties`' rule that the record's key is HEAD's (`key_problems` in `scripts/check_ties.py`)
run in the same `scripts/check.sh`, whose `ALL_STEPS` lists all three, so a passing run of it at
a commit shows the baselines there and the record kept there together; the record read alone
does not show the baselines. I chose to keep the history out of the key, because a key that
holds commit ids is what a rewrite voids.
The five excluded classes are outside the key, and each fault's fingerprint holds its fields and
patch, the code of its mutation and of the prover's verdict path, the committed content of each
file its patch edits, and of each tracked file whose whole path stands as a string literal with
no space in the code of its mutation or of a function of the prover that code reaches. A file a
mutation reaches through a module constant, as `scripts/commit_ids.csv` through `COMMIT_MAP`, or
finds by a pattern adds nothing to the fingerprint; the map is a keyed file, held by the content
key instead.
`prove_checks.py --key` prints the key and the source commit, and `--fingerprints` each
listed fault's fingerprint as the prover, run as a program, holds it; neither proves anything.

### The proof in parallel jobs

`.github/workflows/proof.yml` runs the proof as parallel jobs on GitHub's hosted runners. It starts
only by hand, uses no secret, and has read permission alone, so it changes nothing here: its
result is an artifact. `scripts/proof_shards.py` splits the listed faults into shards, a function
of the fault list and a table of rough times, so every job works out the same split.

The proof has three parts, which can run one after another: the six faults in sources only an arm64
build compiles are a shard of their own, `macos-01`; the Linux faults outside `py-scripts` are the
shards `linux-NN`; and those of `py-scripts` are `scripts-NN`. A part's shards are the same whether
it is planned alone or with the others, so runs of the parts at one commit join into one record. A
fault that is not proven stops the proof at its part, and what puts it right is a new commit, at
which every part is made again. The proof does not depend on GitHub's macOS runners, which are
sometimes not to be had: `macos-01` can also run on a local Mac. An entry made on a local
machine has a null `ci_run`, and the statement and the README's paragraph count such entries. The
joiner takes them as it takes any other, only at this tree's content key and commit and with the
faults' fingerprints as they are now. `ci_run` is the prover's own report of what its environment
said, which it believes only where `GITHUB_ACTIONS` is `true`: nothing checks with GitHub that the
run was made, and a person can set both. "Which commit a run proved", below, says how to check.

**Narrowed faults did not run the whole step.** A fault of `py-scripts` whose expected string
names one test, as most do, runs only the test file that holds the test, once clean and once
faulted (`prove_checks.py --narrow`, by `check.sh --py-files`). The verdict is judged as any
other: the clean run must pass, and the faulted one must fail with the expected exit code and
string. A failure there is a failure of the whole step, because the step runs each file in a
process of its own, puts each one's output in its log, and exits 1 when any fails. What it does
not show is the whole step run with that fault applied. It assumes that no other test file changes
what this one does; the whole step's clean run, which every shard makes before it narrows
anything, shows only that the files pass together on the clean tree. A fault whose text names no
one test runs the whole step.

Other steps' faults run the whole step too, but for those whose own arguments narrow it: to the
tests `--test-regex` picks, or the source files `--tidy-files` names. Their clean run is of that
part alone, and nothing in the record shows their whole step passing. So is their faulted run, but
in two, `tidy-file-in-no-build` and `check-sh-no-tests`, where asking for something else is part of
the fault: their `fault_arguments` say for what. The fuzz faults run each target for 45 s from its
seeds, longer than `check.sh`'s own 20 s.

Each entry of the record says what it ran: `narrowed_to` is the file or null, `arguments` is what
`check.sh` was given for both runs, `fault_arguments` what the faulted run alone was given besides,
and `whole_step` is false where the arguments leave part of the step unrun. It also names its own
commit, platform, compiler, GitHub Actions run, null for one made outside CI, and shard.
`whole_step_clean` lists the whole step's clean runs, and `statement` counts the entries whose
`whole_step` is false, of each kind. Each fault keeps a clean run of its own: one shared by a
shard's faults would show less, since a test that fails now and then, or a machine that changes
during the job, is seen by a run beside each fault and not by one at the start.

**A string the clean run printed proves nothing.** ctest names the tests that pass as well as
those that fail, so a fault that expects a bare test name could be PROVEN by another test's
failure. A fault that names a ctest test therefore expects `<name> (Failed)`, and in every step the
prover looks for the expected string in the clean run's log first. If it is there the fault is not
proven, whatever it breaks, and the entry's `in_clean_log` says which it was.

**ctest runs four tests at once in a shard.** `check.sh` alone runs them one at a time, and two
whole runs of `dev-test` in one job would then come too near GitHub's six hours. The build, the
tests and what each must print are the same, each test is a process of its own either way, and the
clean run and the faulted one are made alike. A test that passes only when it runs alone would fail
the clean run, which proves nothing rather than too much. The entry's `test_jobs` and the statement
say so. Two other ways to save the time were left out because each shows less: an optimised build
is not the build the step checks, whose assertions and undefined behaviour differ, and a clean run
in another job is on another machine than the fault it stands beside.

The joiner judges each entry again from its fields. It refuses records of different content keys,
entries of another commit than HEAD, an entry whose fingerprint, description, check or expected
result is not the fault's now, a fault that is unproven, in two places or missing, an entry made in
another shard or on another platform than the split gives its fault, a `ci_run` that is neither a
run id nor null, an entry not narrowed as its fault is or that says otherwise of what it ran, and a
narrowed one with no clean run of the whole step from its own shard and commit; then it writes
nothing. The commit has to match because the whole step reads the faults, the prover and the pages,
which the content key leaves out: entries that agree with one another at an older commit say nothing
of HEAD's own steps. One difference is let through, because committing the record makes it: the
record itself, and the text the two pages make from it. That text is compared by making it again
from the committed record, not by the files' names, so a hand edit of either page is refused, as is
any other file's change. For the same reason a fault that edits `README.md` has in its fingerprint
the page without the proofs paragraph.

`ties-measured-code-changed` is the one fault a joined record may lack, and the
record names it in `left_for_last`: its step, `check-ties`, passes only on a tree whose committed
record is of the tree's key. So the full proof takes these steps:

```sh
# All at one commit. First the arm64 shard on a local Mac, with the toolchain in the environment:
scripts/check.sh --only clang-tidy --tidy-files src/itch/frame.cpp  # fetches the pinned sources
python3 -I scripts/proof_shards.py run macos-01 --record build/arm64/check-proofs.json
# or on GitHub, with -f part=macos, as check-proofs-macos.

# Then the Linux faults outside py-scripts, and those of py-scripts once the first are proven:
gh workflow run proof.yml --ref <branch>
gh run download <run id> -n check-proofs-linux -D build/linux
gh workflow run proof.yml --ref <branch> -f part=scripts
gh run download <run id> -n check-proofs-scripts -D build/scripts

python3 -I scripts/proof_shards.py join build/arm64/check-proofs.json \
    build/linux/check-proofs.json build/scripts/check-proofs.json --output results/check-proofs.json
python3 -I scripts/render_results.py && python3 -I scripts/render_writeup.py
git add README.md WRITEUP.md results/check-proofs.json && git commit

python3 -I scripts/proof_shards.py last   # proves the last fault, and joins it with the rest
python3 -I scripts/render_results.py && python3 -I scripts/render_writeup.py
git add README.md WRITEUP.md results/check-proofs.json && git commit

python3 -I scripts/proof_shards.py check  # the committed record is the whole proof at HEAD
```

`last` proves its fault in a record of its own and joins that with the committed one, so every
other entry is judged again, as by any join; `prove_checks.py --only` refuses to add it. `check`
judges the committed record the same way, needs every listed fault, and requires the record to be
what its entries make, word for word. None of the files committed is in the content key, so the
record stays that of the tree. `check` is of the commit that ends the proof: a later change of any
other file, prose too, makes it refuse, and `check-ties` is what holds the record to the code then.

`check` cannot judge what it has nothing to compare with. Besides a wrong run id in `ci_run`, it
passes a record with a field it does not know added to an entry, with a clean run of the whole step
added to `whole_step_clean` that no entry needs, with an entry's `test_jobs` changed from null to 1,
which the statement words alike, or with any text as the `compiler` of an entry that was not narrowed
to one test file.

**A record is published only after `check` passes.** After a commit that changes only documents, a
plain `prove_checks.py --narrow`, with no `--only`, proves the narrowed faults again at the new
commit and keeps the others from the old one, as the content key is the same. The record it writes
holds every fault, and `check-ties` and the README's paragraph take it for whole, but it is of two
commits, and `check` refuses it.

**Which commit a run proved.** GitHub starts `proof.yml` by hand only once the file is on the
default branch. Until then a run is started by pushing a tag, `proof-<part>-<commit>`, on a commit
that no branch holds: the proven commit with one file added, `.github/workflows/proof-by-tag.yml`.
That file is `proof.yml` with these changes and no other: its name, title and opening comment say
what it is; it starts on that tag's push; the two inputs are constants, no fault ids and the part;
its concurrency group and its artifact are named by the part; and its three checkouts have a `ref`,
the proven commit's full id. So the run that an entry's `ci_run` leads to,
`https://github.com/jacksonbaxter/tick-store/actions/runs/<ci_run>`, is listed under the tag's
commit and not under the entry's `commit`. To check what it proved:

- the run's title names the proven commit and the part, and the run's page the tag's commit;
- `git diff <proven commit> <tag>` shows the one file added, and
  `git diff <tag>:.github/workflows/proof.yml <tag>:.github/workflows/proof-by-tag.yml` its changes;
- each job's log shows the commit it checked out.

The tag needs no branch and stays when the branches are deleted. The logs do not: GitHub keeps a
public repository's logs and artifacts for 90 days at most. After that the record, the tag and this
text are what there is, and the way to check an entry is to run its fault again.

`scripts/check.sh` before its first step, each script test that runs git, before it does,
`prove_checks.py` before it clones anything, and `check_ties.py`, `check_hygiene.py`,
`render_results.py` and `render_writeup.py`, which no results file is tied to but the proof record, whose kind takes the whole tree and which is measured again at the final head, first
thing in `main`, drop the variables `git rev-parse --local-env-vars` prints, git's own list of a
repository's variables (`GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE`, `GIT_OBJECT_DIRECTORY`,
`GIT_ALTERNATE_OBJECT_DIRECTORIES`, `GIT_COMMON_DIR`, `GIT_PREFIX` and the rest, as the git that
runs prints them), and `GIT_NAMESPACE`, which that list leaves out. The list includes `GIT_CONFIG_PARAMETERS` and
`GIT_CONFIG_COUNT`, so settings a caller passes with `git -c` through the environment do not
reach the steps either. Git exports them to hooks and
to `git rebase --exec`, and inherited they turned the tests' own `git init`, commits, resets and
config writes on the caller's repository, and a `git status`, or a `git diff` of a commit against
the work tree, refreshes the caller's index and writes it back ([R6-1](REVIEW.md#the-final-reviews-git-variables-r6) to [R6-3](REVIEW.md#the-final-reviews-git-variables-r6),
[R6-5](REVIEW.md#the-final-reviews-git-variables-r6)). `tests/scripts/test_git_env.py` sets them to a decoy repository of its own and
requires every file of the decoy, its work tree's and its `.git`'s, unchanged byte for byte after
one repository-making test of each script test that makes one, check.sh's hygiene step with a
stand-in that makes a repository, the prover's clone, and each of those four scripts run on its
own against a clone of this tree as the decoy, which must also give the output it gives with no
variables set; and it requires the text `["git", "rev-parse", "--local-env-vars"]` in every
script test whose text runs git. What
this does not cover ([R6-4](REVIEW.md#the-final-reviews-git-variables-r6), [R6-5](REVIEW.md#the-final-reviews-git-variables-r6)): the measured code and the scripts tied to results
files are not edited, and run on their own, not through check.sh, under a caller whose variables
name another repository, they act on that one. `cmake/GenerateBuildInfo.cmake`, at configure
time, records that repository's HEAD as this build's commit and its `git status --porcelain` as
the build's dirty state, which every results file's build facts carry, and the `git status`
writes its index; `compare/run.py` runs `git status --porcelain`, writing its index and recording
its state as this tree's; `fuzz_g3.py` records its HEAD as the run's commit, and `check_fuzz.py`'s
`git diff` of a commit against the work tree, which `fuzz_g3.py` runs too, writes its index;
`run_bench.py` and `coverage_report.py` record its HEAD as the run's commit, and
`coverage_report.py` its file list; `fuzz_results.py` compares two commits in its history. The test's
limits: a script test that runs git only through a script in a child relies on that script's own
clearing; the test's list of what runs git is a pattern of the calls the tests make today; the
test over the test files finds the clearing call's text somewhere in the file, not where it
stands or that it runs, so a commented-out call would pass; and for `check_hygiene.py` and
`render_writeup.py`, which write no index, the caller that sets `GIT_DIR` alone cannot fail, since
the decoy is a clone of this tree and the work tree is still this one, so the two agree and the
output is the same: only the caller that also sets `GIT_WORK_TREE` shows either reading another
tree.

The same file holds the repositories the tests and scripts make still. A `git commit`, `merge`,
`fetch`, `am`, `rebase`, `pull`, or a push into the repository, starts git's detached `git
maintenance run --auto`, which can still be writing under `.git` when a test removes or copies
the repository ([R18-1](REVIEW.md#a-test-that-failed-by-chance-at-42b8c60-r18), FL-1). Its
`HeldStill` reads every script test, comparison test and script under `scripts/`, fails, naming
the file, the function, the setting and the line, where a repository is made and not held still,
and requires more than 20 calls of `git init` or `git clone` across the files. What it reads: a
git call is a call with a list or tuple literal that starts with `"git"`, or a call of a helper
with "git" in its name; its words are its string literals. A making is such a call with the word
`init` or `clone`. The next two calls in the making's own function, calls inside a call's
arguments aside, must be git calls that set `gc.auto` 0 and `maintenance.auto` false, or the
next one a call of a function of the file that sets both and nothing else; any other call
between, git or not, readable or not, fails. The places listed in the test by file and function
with the reason, the hygiene check's repository in `scripts/check_hygiene.py` and its test's in
`tests/scripts/test_check_hygiene.py`, give theirs neither, and are allowed only in a file that
names no command that starts maintenance: a word `commit`, `merge`, `fetch`, `am`, `rebase`,
`pull`, `push`, `cherry-pick` or `revert` in any `str` literal or f-string of the file but a
docstring, in a git call or not, fails each making listed there; and a place listed that makes
none fails. A word `init` or `clone` written as a string literal of its own anywhere but as a
word of a git call it reads fails, naming the place. In any other `str` literal or f-string but
a docstring, each command, a piece of the text between line ends, `&&`, `||`, `;` and `|`, in
which the word `git` comes before the word `init` or `clone`, in any form, is a making, whose
next two commands with the word `git` must set the two settings; the places listed by name with
the reason, the prover's descriptions of its faults and their expected strings, hold such text
that is never run ([R19-5, R19-6 and
R19-10](REVIEW.md#the-outside-read-of-the-scratch-repositories-fix-r19)). What it does not read:
which repository each git call names, so a setting given to another repository right after the
making counts; another file, so a class there that inherits from a listed place's class, or a
function there that is handed its repository, is not read with it; a word, `init`, `clone` or
one that starts maintenance, put together at run time, as `"in" + "it"`, or read from a file or
from outside the text; a docstring; a bytes literal, which none of this reads
([R19-13](REVIEW.md#the-outside-read-of-the-scratch-repositories-fix-r19)); and copies, as a
repository copied with its `.git` keeps its `.git/config`, so a copy of a held repository is
held; the one copy the tests make so, in `test_check_ties.py`, is of a held repository and is
held again. The prover's own clone gets both settings on every preparation, which a test holds
([R19-2](REVIEW.md#the-outside-read-of-the-scratch-repositories-fix-r19)).
`tests/scripts/test_check_fuzz.py` makes its repository at a fixed path,
`build/test_check_fuzz/repo`, when it is imported, as `test_check_fuzz_resolved.py` and
`test_git_env.py`'s runs of one of its tests import it, so two runs of the script tests in one
tree at the same time can collide there; `check.sh` runs the files one after another
([R19-4](REVIEW.md#the-outside-read-of-the-scratch-repositories-fix-r19)).
