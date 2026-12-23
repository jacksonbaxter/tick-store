#!/usr/bin/env python3
"""Run scripts/check_fuzz.py, unchanged, with each commit id it hands to git resolved first.

    python3 -I scripts/check_fuzz_resolved.py [--content-only] [check_fuzz.py's arguments]

check_fuzz.py validates G-3's results file and ties it to the code it judged, by handing git the
commit the file names: `git cat-file -e <commit>^{commit}`, then `git diff --name-only <commit>`.
That commit is an id of the history from before I rewrote it, which a clone of this history does
not hold, and check_fuzz.py stays byte for byte as it is, since the fuzz record is tied to it.
So render_results.py runs it through this entry. The entry imports check_fuzz.py as it is and
replaces its git() alone: an argument that is a commit id, alone or as <id>^{commit}, goes to
git as the commit scripts/commit_ids.py resolves it to, a commit of HEAD's history or, through
the one row of scripts/commit_ids.csv it is a form of, that row's commit. Where the resolver
refuses, git's answer is a failure, exit 128 with the resolver's reason, as git answers for a
commit it does not hold, so check_fuzz.py prints its own refusal, or in a shallow clone its own
words for a file it cannot judge; the resolver's reason is printed beside it, in a shallow clone
only where the resolver refused (a form of two rows, a row with a false tree), which no want of
history explains: there check_fuzz.py's exit, that of a file it cannot judge, stands. Every other
git call goes through unchanged, and what check_fuzz.py prints names the id as the file carries
it.

--content-only checks what the file says of its own run, and not whether that run is of today's
code: neither the tie to the commit nor the comparison with today's fuzz/CMakeLists.txt. Only
`scripts/check.sh --fast` asks for it, through render_results.py.

Standard library only. tests/scripts/test_check_fuzz_resolved.py shows it on repositories of its
own, a commit merely in the store among them.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_fuzz  # noqa: E402
import commit_ids  # noqa: E402

AN_ID = re.compile(r"([0-9a-f]{7,40})(\^\{commit\})?")


def resolving(git):
    """check_fuzz.py's git, with every commit id among its arguments resolved first."""
    resolvers, told = {}, set()

    def resolved_git(repo, *arguments):
        found = [(index, match) for index, argument in enumerate(arguments)
                 if (match := AN_ID.fullmatch(argument))]
        if not found:
            return git(repo, *arguments)
        resolver = resolvers.setdefault(str(repo), commit_ids.Resolver(repo))
        handed = list(arguments)
        for index, match in found:
            try:
                answer = resolver.resolve(match.group(1))
            except OSError as error:
                return subprocess.CompletedProcess(["git", *arguments], 128, "",
                                                   f"fatal: {error}\n")
            if answer.commit is None:
                shallow = git(repo, "rev-parse", "--is-shallow-repository").stdout.strip()
                # A shallow clone may merely lack what an ABSENT or OUTSIDE answer names, which
                # check_fuzz.py's own words say; a refusal is no want of history, so its reason
                # is printed there too.
                said = shallow == "false" or answer.state == commit_ids.REFUSED
                if said and answer.form not in told:
                    told.add(answer.form)
                    print(f"check_fuzz_resolved: {answer.form[:12]} {answer.reason}",
                          file=sys.stderr)
                return subprocess.CompletedProcess(["git", *arguments], 128, "",
                                                   f"fatal: {answer.form[:12]} "
                                                   f"{answer.reason}\n")
            handed[index] = answer.commit + (match.group(2) or "")
        return git(repo, *handed)

    return resolved_git


def clear_git_variables():
    """Git exports GIT_DIR and its kin to hooks and to `git rebase --exec`. Inherited, they
    would turn check_fuzz.py's git calls, its `git diff` against the work tree among them, which
    writes the index, on the caller's repository. git's own list of a repository's variables
    goes, and GIT_NAMESPACE, which that list leaves out."""
    try:
        listed = subprocess.run(["git", "rev-parse", "--local-env-vars"], check=False,
                                capture_output=True, text=True).stdout.split()
    except OSError:
        listed = []
    for variable in (*listed, "GIT_NAMESPACE"):
        os.environ.pop(variable, None)


# check_fuzz.py's own functions, as they are, which each run replaces and puts back.
GIT, CHECK_FILE, CHECK_TIE = check_fuzz.git, check_fuzz.check_file, check_fuzz.check_tie


def check_content(path, targets):
    """check_file's problems, less those with today's list of fuzz targets."""
    return [problem for problem in CHECK_FILE(path, targets)
            if "fuzz/CMakeLists.txt" not in problem]


def main(argv=None):
    clear_git_variables()
    argv = sys.argv[1:] if argv is None else argv
    check_fuzz.git = resolving(GIT)
    if "--content-only" in argv:
        argv = [argument for argument in argv if argument != "--content-only"]
        check_fuzz.check_file = check_content
        check_fuzz.check_tie = lambda commit, repo: ([], None, "its content only, not its tie")
    try:
        return check_fuzz.main(argv)
    finally:
        check_fuzz.git, check_fuzz.check_file, check_fuzz.check_tie = GIT, CHECK_FILE, CHECK_TIE


if __name__ == "__main__":
    sys.exit(main())
