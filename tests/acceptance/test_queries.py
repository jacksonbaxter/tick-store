#!/usr/bin/env python3
"""tick_query gives the answers a plain loop over the messages gives. Run after a build with:

    python3 -I tests/acceptance/test_queries.py
"""

import collections
import datetime
import hashlib
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generated_day import SECOND, Row, frame, ingest, make_day, run  # noqa: E402

MINUTE = 60 * SECOND
MIDNIGHT = int(datetime.datetime(2019, 12, 30, tzinfo=datetime.timezone.utc).timestamp()) * SECOND


def rows_digest(rows):
    """The digest tick_query prints for rows (query_cli.hpp): column by column, each its name and
    then its values, integers as 8 little-endian bytes and stocks each ended by a zero byte."""
    digest = hashlib.sha256()
    for name in Row._fields[:-1]:
        values = (getattr(row, name) + (MIDNIGHT if name == "ts" else 0) for row in rows)
        digest.update(name.encode() + b"".join(value.to_bytes(8, "little") for value in values))
    digest.update(b"stock" + b"".join(row.stock + b"\0" for row in rows))
    return digest.hexdigest()


def naive_answer(rows, query):
    """The parts of the answer that hold the result, from every row, one at a time."""
    if query["kind"] == "column_sum":
        return {"rows": 1, "answer": [[len(rows), sum(row.shares for row in rows)]]}
    inside = [row for row in rows if query["start_ns"] <= row.ts < query["end_ns"]]
    if query["kind"] == "busiest_locate":
        counts = collections.Counter(row.locate for row in inside if row.locate != 0)
        busiest = min(counts, key=lambda locate: (-counts[locate], locate), default=0)
        return {"locate": busiest, "locate_rows": counts[busiest]}
    if query["locate"] != -1:
        inside = [row for row in inside if row.locate == query["locate"]]
    if query["kind"] == "rows":
        return {"rows": len(inside), "sha256": rows_digest(inside)}
    minutes = {}
    for row in inside:
        if chr(row.msg_type) in "AF":
            minutes.setdefault(row.ts // MINUTE, []).append(row)
    return {"rows": len(minutes), "answer": [
        [minute * MINUTE + MIDNIGHT, len(adds), sum(row.shares for row in adds),
         min(row.price for row in adds), max(row.price for row in adds)]
        for minute, adds in sorted(minutes.items())]}


def random_queries(rng, rows):
    """Every kind of query, over windows from empty to the whole day, that start and end at,
    just before or just after a message."""
    queries = [{"kind": "column_sum"}]
    locates = sorted({row.locate for row in rows}) + [1]
    for _ in range(60):
        start, end = sorted(rng.choice(rows).ts + rng.randint(-1, 1) for _ in range(2))
        window = {"start_ns": max(start, 0), "end_ns": max(end, 0)}
        locate = rng.choice(locates)
        queries += [{"kind": "rows", "locate": -1, **window},
                    {"kind": "rows", "locate": locate, **window},
                    {"kind": "minute_aggregate", "locate": locate, **window},
                    {"kind": "busiest_locate", **window}]
    return queries


class Queries(unittest.TestCase):
    def test_answers_equal_a_naive_calculation(self):
        # The odd seeds' days hold malformed messages and ones past the most a query can report,
        # LIMIT_32 and LIMIT_64. Such an order is missing from its stock's rows and minutes, and
        # counts as 0 shares in the sum: a limit of the queries, which this test holds them to.
        for seed in range(1, 5):
            with self.subTest(seed=seed), tempfile.TemporaryDirectory() as folder:
                print(f"seed {seed}")
                rng = random.Random(seed)
                source, store = Path(folder, "day.itch"), Path(folder, "day.tsc")
                messages, rows = make_day(seed, 20_000, odd=seed % 2)
                source.write_bytes(b"".join(map(frame, messages)))
                ingest(source, store, segment_records=rng.randint(4_000, 9_000))

                queries = random_queries(rng, rows)
                done = run("tick_query", store, "--day", "12302019",
                           stdin="\n".join(map(json.dumps, queries)))
                self.assertEqual(done.returncode, 0, done.stderr)
                _, *answers = map(json.loads, done.stdout.splitlines())
                self.assertEqual(len(answers), len(queries))
                for query, answer in zip(queries, answers):
                    wanted = naive_answer(rows, query)
                    self.assertEqual({key: answer.get(key) for key in wanted}, wanted, query)


if __name__ == "__main__":
    unittest.main()
