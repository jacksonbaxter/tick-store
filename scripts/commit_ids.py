#!/usr/bin/env python3
"""Resolve a commit id that a committed file cites to a commit of this history, or refuse it.

    import commit_ids
    answer = commit_ids.Resolver(checkout).resolve("8616263b7561")
    answer.commit    # the full id to hand to git, or None
    answer.reason    # why not, where it is None

I rewrote this repository's history in December 2026, and every commit's id changed with it
while its tree stayed the same, so an id written before then names a commit of the earlier
history, which a clone of this one does not hold. Every id already written stays as written.
scripts/commit_ids.csv, the map, gives for each earlier commit a tracked file cites the commit of
this history with the same tree: a header `cited_id,commit,tree`, then one row an id, sorted by
the first column, `cited_id` the id in its longest cited form (7 to 40 hex digits), `commit` the
full id of this history's commit and `tree` that commit's tree.

Every script that hands a stored id to git asks this module first. A cited id resolves to a
commit only where
  (i) it names a commit that is HEAD or an ancestor of HEAD, or
  (ii) it is a form of exactly one row, equal to the row's `cited_id` or a prefix of it, and
       that row's commit is HEAD or an ancestor of HEAD and has the row's tree.
A row wins over (i) for a form it matches. Anything else is refused with its reason: a form of
two rows; a row whose commit is not in HEAD's history or has another tree; a row whose own id is
a form of a commit of HEAD's history, which would send that commit to another; and a commit that
is merely an object in this checkout's store, on another branch or left by a rewrite, which a
fresh clone of this history would not hold. A map that is not well formed resolves nothing.

What a clone of this history alone can verify is that each row's commit is in HEAD's history
and has the row's tree; that the earlier commit had that tree is the earlier history's to show.

An answer's state says which: RESOLVED; ABSENT, where no commit this checkout holds is named,
directly or through the row, or the form is the name of a ref, which git reads before an id and
which is not taken for one; OUTSIDE, where the commit named is held but is not in HEAD's
history; REFUSED, for every other reason. A shallow clone may lack a commit or cut HEAD's
history short of it, so callers take ABSENT and OUTSIDE there as not judged, as they did before
the map. A git command that fails raises GitFailed, an OSError naming the command.

Standard library only. tests/scripts/test_commit_ids.py shows each branch on repositories it
makes, and scripts/check_ties.py holds the map to its rules.
"""

import bisect
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

MAP = "scripts/commit_ids.csv"
HEADER = "cited_id,commit,tree"
FORM = re.compile(r"[0-9a-f]{7,40}")
FULL = re.compile(r"[0-9a-f]{40}")

RESOLVED = "resolved"
ABSENT = "absent"
OUTSIDE = "outside"
REFUSED = "refused"


class GitFailed(OSError):
    """A git command this module ran failed: named with its exit code and what git said."""


@dataclass(frozen=True)
class Row:
    cited_id: str
    commit: str
    tree: str
    line: int


@dataclass(frozen=True)
class Answer:
    """What a cited form names here. `commit` is the full id to hand to git, set only where the
    state is RESOLVED; `held` the commit the form names in this checkout, through its row or
    itself, where one is held; `row` the map's row it is a form of, if one; `reason` why it is
    not resolved; `note`, for ABSENT and OUTSIDE through a row, what the row names."""
    form: str
    state: str
    commit: str = None
    held: str = None
    row: Row = None
    reason: str = ""
    note: str = ""


def parse(text):
    """(rows, problems) of the map's text: every way it is not well formed, by line. None, for a
    map that is not there, is no rows and no problem."""
    if text is None:
        return [], []
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    else:
        return [], [f"{MAP}: does not end with a newline"]
    if not lines or lines[0] != HEADER:
        return [], [f"{MAP}:1: the header is not {HEADER}"]
    rows, problems = [], []
    for number, line in enumerate(lines[1:], 2):
        cells = line.split(",")
        if len(cells) != 3:
            problems.append(f"{MAP}:{number}: {len(cells)} columns, not 3")
            continue
        cited, commit, tree = cells
        wrong = [f"{name} {value!r} is not {shape}" for name, value, pattern, shape in (
            ("cited_id", cited, FORM, "7 to 40 lower-case hex digits"),
            ("commit", commit, FULL, "40 lower-case hex digits"),
            ("tree", tree, FULL, "40 lower-case hex digits")) if not pattern.fullmatch(value)]
        if wrong:
            problems.append(f"{MAP}:{number}: " + "; ".join(wrong))
            continue
        rows.append(Row(cited, commit, tree, number))
    for before, after in zip(rows, rows[1:]):
        if after.cited_id == before.cited_id:
            problems.append(f"{MAP}:{after.line}: {after.cited_id} is a second row for the id "
                            f"of line {before.line}")
        elif after.cited_id < before.cited_id:
            problems.append(f"{MAP}:{after.line}: {after.cited_id} is out of order: the rows "
                            "are sorted by cited_id")
    for row in rows:
        others = [other for other in rows if other is not row and other.cited_id != row.cited_id
                  and other.cited_id.startswith(row.cited_id)]
        for other in others:
            problems.append(f"{MAP}:{row.line}: {row.cited_id} is a form of line {other.line}'s "
                            f"{other.cited_id} too, so it names no one commit")
    return rows, problems


def git(repo, *arguments, data=None):
    """git's output, or GitFailed naming the command."""
    try:
        done = subprocess.run(["git", "-C", str(repo), *arguments], input=data,
                              capture_output=True, text=True, check=False)
    except OSError as error:
        raise GitFailed(f"git cannot be run: {error}") from error
    if done.returncode != 0:
        said = done.stderr.strip().replace("\n", "; ") or "nothing on stderr"
        raise GitFailed(f"git {' '.join(arguments)} exited {done.returncode}: {said}")
    return done.stdout


class Resolver:
    """The map of one checkout, as its working tree holds it, and HEAD's history, read once."""

    def __init__(self, repo):
        self.repo = Path(repo)
        # True where the checkout has no map at all, which a caller names as such.
        self.missing = False
        try:
            self.rows, self.problems = parse((self.repo / MAP).read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.rows, self.problems = parse(None)
            self.missing = True
        except (OSError, UnicodeDecodeError) as error:
            self.rows, self.problems = [], [f"{MAP} cannot be read: {error}"]
        self._firsts = [row.cited_id for row in self.rows]
        self._history = None
        self._sorted_history = None
        self._held = {}
        self.named_refs = set()

    def history(self):
        """Every commit that is HEAD or an ancestor of HEAD, with its tree, as this clone holds
        it: down to the cut in a shallow clone."""
        if self._history is None:
            listed = git(self.repo, "rev-list", "--no-commit-header", "--format=%H %T", "HEAD")
            self._history = dict(line.split() for line in listed.splitlines() if line.strip())
        return self._history

    def held(self, forms):
        """The full id of the commit each form names in this checkout's store, or None: git's
        reading of `<form>^{commit}` where it is a commit whose own id starts with the form, so
        a commit its prefix names alone. Where git reads the form as the name of a ref, a branch
        or a tag, which it reads before an id, its answer is a commit of another id, and that
        name is not taken for an id: None, and the form is kept in `named_refs`."""
        wanted = [form for form in dict.fromkeys(forms) if form not in self._held]
        if wanted:
            listed = git(self.repo, "cat-file", "--batch-check=%(objectname) %(objecttype)",
                         data="".join(f"{form}^{{commit}}\n" for form in wanted))
            for form, line in zip(wanted, listed.splitlines()):
                found = line.split()
                commit = len(found) == 2 and found[1] == "commit"
                self._held[form] = found[0] if commit and found[0].startswith(form) else None
                if commit and not found[0].startswith(form):
                    self.named_refs.add(form)
        return {form: self._held[form] for form in forms}

    def history_commit_of(self, row):
        """The commit of HEAD's history the row's own id is a form of, or None. Such a row would
        send that commit, which (i) resolves to itself, to the row's commit instead."""
        if self._sorted_history is None:
            self._sorted_history = sorted(self.history())
        index = bisect.bisect_left(self._sorted_history, row.cited_id)
        if index < len(self._sorted_history) and \
                self._sorted_history[index].startswith(row.cited_id):
            return self._sorted_history[index]
        return None

    def rows_of(self, form):
        """The rows a form is a form of: those whose cited_id it equals or is a prefix of."""
        index = bisect.bisect_left(self._firsts, form)
        found = []
        while index < len(self.rows) and self._firsts[index].startswith(form):
            found.append(self.rows[index])
            index += 1
        return found

    def row_problem(self, row):
        """Why a row does not hold, as an Answer's state and reason, or None: its commit is in
        HEAD's history and has its tree."""
        where = f"its row, {MAP}:{row.line}, names {row.commit[:12]}"
        history = self.history()
        if row.commit in history:
            if history[row.commit] != row.tree:
                return REFUSED, (f"{where}, whose tree is {history[row.commit][:12]}, not the "
                                 f"row's {row.tree[:12]}")
            return None
        if self.held([row.commit])[row.commit]:
            return OUTSIDE, f"{where}, which this checkout holds and HEAD's history does not"
        return ABSENT, f"{where}, which this checkout does not hold"

    @staticmethod
    def shadow_reason(row, commit):
        """Why a row whose own id is a form of a commit of HEAD's history holds nothing."""
        return (f"its row, {MAP}:{row.line}, has the id {row.cited_id}, a form of "
                f"{commit[:12]}, a commit of HEAD's history, which the row would send to "
                f"{row.commit[:12]}: a row is for an id of the earlier history alone")

    def resolve(self, form):
        if not isinstance(form, str) or not FORM.fullmatch(form):
            return Answer(str(form), REFUSED, reason="is not a commit id of 7 to 40 lower-case "
                                                     "hex digits")
        if self.problems:
            return Answer(form, REFUSED, reason=f"cannot be resolved: {MAP} is not well formed "
                                                f"({self.problems[0]})")
        rows = self.rows_of(form)
        if len(rows) > 1:
            return Answer(form, REFUSED, reason=f"is a form of {len(rows)} rows of {MAP} ("
                          + ", ".join(f"line {row.line}" for row in rows)
                          + "), so it names no one commit")
        if rows:
            row = rows[0]
            shadowed = self.history_commit_of(row)
            if shadowed is not None:
                return Answer(form, REFUSED, row=row, reason=self.shadow_reason(row, shadowed))
            problem = self.row_problem(row)
            if problem is None:
                return Answer(form, RESOLVED, commit=row.commit, held=row.commit, row=row)
            state, why = problem
            held = row.commit if state in (OUTSIDE, REFUSED) else None
            return Answer(form, state, held=held, row=row, reason=why, note=f"; {why}")
        full = self.held([form])[form]
        if full is None and form in self.named_refs:
            return Answer(form, ABSENT, reason="is the name of a ref here, which git reads before "
                                               "an id, and a ref's name is not taken for an id; "
                                               f"it has no row of {MAP}")
        if full is None:
            return Answer(form, ABSENT, reason=f"names no commit this checkout holds, and no row "
                                               f"of {MAP}")
        if full not in self.history():
            return Answer(form, OUTSIDE, held=full,
                          reason=f"names {full[:12]}, a commit this checkout holds that is not in "
                                 f"HEAD's history, and no row of {MAP}: an object merely in "
                                 "the store, which a fresh clone would not hold")
        return Answer(form, RESOLVED, commit=full, held=full)
