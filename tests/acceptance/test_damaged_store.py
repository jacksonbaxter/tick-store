#!/usr/bin/env python3
"""A damaged store file is refused, and the programs say what is wrong. Run after a build with:

    python3 -I tests/acceptance/test_damaged_store.py
"""

import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generated_day import frame, ingest, make_day, run  # noqa: E402

SEED = 1
# Such as "container: structure (bad checksum: footer at offset 5120: expected 7, have 9)".
ERROR = r"container: .+ \(.+ at offset {}: expected \d+, have \d+\)"
SMALLEST_STORE = 64  # bytes: a header, a footer and a trailer with nothing between them
QUESTIONS = "\n".join(json.dumps(query) for query in (
    {"kind": "rows", "start_ns": 0, "end_ns": 1 << 60}, {"kind": "column_sum"}))


class DamagedStore(unittest.TestCase):
    def setUp(self):
        print(f"seed {SEED}")
        self.rng = random.Random(SEED)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source, self.store = Path(folder.name, "day.itch"), Path(folder.name, "day.tsc")
        self.source.write_bytes(b"".join(map(frame, make_day(SEED, 3_000)[0])))
        ingest(self.source, self.store, segment_records=1_000)
        self.good = self.store.read_bytes()
        self.layout = json.loads(run("tick_roundtrip", "layout", self.store, "--blocks").stdout)
        self.right = self.ask()
        self.assertEqual([list(answer) for answer in self.right], [["rows", "sha256"]] * 2)

    def ask(self):
        """What tick_query answers, less how it got there. A store it will not open is an error."""
        done = run("tick_query", self.store, "--day", "12302019", stdin=QUESTIONS)
        if done.returncode != 0:
            return [{"error": done.stderr}] * 2
        return [{key: answer[key] for key in ("rows", "sha256", "error") if key in answer}
                for answer in map(json.loads, done.stdout.splitlines()[1:])]

    def error_at(self, at):
        """The error for damage at this byte: it names where the block or footer that holds it
        starts. In the rest, under 200 bytes of small sections and marks, any place will do."""
        footer, end = self.layout["container"]["footer_offset"], len(self.good)
        parts = [(block["payload_offset"], block["payload_bytes"])
                 for block in self.layout["block_list"]]
        parts.append((footer, end - self.layout["container"]["trailer_bytes"] - footer))
        return ERROR.format(next((start for start, size in parts if start <= at < start + size),
                                 r"\d+"))

    def test_a_flipped_bit_is_refused(self):
        for _ in range(300):
            at, bit = self.rng.randrange(len(self.good)), self.rng.randrange(8)
            damaged = bytearray(self.good)
            damaged[at] ^= 1 << bit
            self.store.write_bytes(damaged)
            with self.subTest(byte=at, bit=bit):
                done = run("tick_roundtrip", "verify", self.source, self.store)
                self.assertEqual(done.returncode, 1)
                self.assertRegex(json.loads(done.stdout)["store_error"], self.error_at(at))
                # A query that never reads the damaged part may answer, but only correctly.
                for answer, right in zip(self.ask(), self.right, strict=True):
                    if answer != right:
                        self.assertRegex(answer.get("error", ""), self.error_at(at), answer)

    def test_a_cut_end_is_refused(self):
        sizes = [0, 1, len(self.good) - 1, *self.rng.sample(range(len(self.good)), 100)]
        for size in sizes:
            self.store.write_bytes(self.good[:size])
            # The closing mark is missing from the last 8 bytes, or nothing but a stub is left.
            error = ERROR.format(size - 8 if size >= SMALLEST_STORE else 0)
            with self.subTest(bytes_left=size):
                for done in (run("tick_roundtrip", "verify", self.source, self.store),
                             run("tick_query", self.store, "--day", "12302019")):
                    self.assertEqual(done.returncode, 1, done.stdout)
                    self.assertRegex(done.stdout + done.stderr, error)


if __name__ == "__main__":
    unittest.main()
