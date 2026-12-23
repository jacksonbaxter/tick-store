#!/usr/bin/env python3
"""Every byte of a stream that is stored comes back. Run after a build with:

    python3 -I tests/acceptance/test_round_trip.py
"""

import hashlib
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generated_day import frame, ingest, make_day, run  # noqa: E402


class RoundTrip(unittest.TestCase):
    def test_a_stored_stream_comes_back_byte_for_byte(self):
        for seed in range(1, 9):
            with self.subTest(seed=seed), tempfile.TemporaryDirectory() as folder:
                print(f"seed {seed}")
                rng = random.Random(seed)
                source, store = Path(folder, "day.itch"), Path(folder, "day.tsc")
                messages, _ = make_day(seed, rng.randint(1, 20_000), malformed=5)
                # The last message is cut short, as in a download that stopped.
                stream = b"".join(map(frame, messages)) + frame(messages[0])[:-1]
                source.write_bytes(stream)
                ingest(source, store, segment_records=rng.randint(1_000, 9_000))

                # This test hashes the stream itself, so verify cannot vouch for its own hash.
                wanted = hashlib.sha256(stream).hexdigest()
                done = run("tick_roundtrip", "verify", source, store, "--expect-sha256", wanted)
                report = json.loads(done.stdout)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(report["records"], len(messages))
                self.assertEqual(report["stored_sha256"], wanted)

                # And verify must notice when one bit of what was sent is not what was stored.
                changed = bytearray(stream)
                changed[rng.randrange(len(stream))] ^= 1 << rng.randrange(8)
                source.write_bytes(changed)
                self.assertEqual(run("tick_roundtrip", "verify", source, store).returncode, 1)


if __name__ == "__main__":
    unittest.main()
