"""A made-up ITCH 5.0 day, for the acceptance tests, and a way to run the built programs on it.

make_day() builds each message by hand from the ITCH 5.0 layouts, beside the row a query should
report for it. No project code makes either, so nothing here can agree with a bug by sharing it.
"""

import os
import random
import struct
import subprocess
import sys
from collections import namedtuple
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
from check_oracle import frame, header  # noqa: E402,F401

TOOLS = REPO_ROOT / os.environ.get("TICK_STORE_TOOLS", "build/dev/tools")
SECOND = 1_000_000_000

# A message as a query reports it: nanoseconds from midnight, prices in 1/10,000 dollar, and
# zero or empty where the message has no such field.
Row = namedtuple("Row", "seq ts msg_type locate order_ref side shares price stock")

# How often each order message comes, and the length of every other message type.
ORDER_WEIGHTS = {"A": 30, "F": 5, "E": 12, "C": 4, "X": 11, "D": 16, "U": 10, "P": 6}
OTHER_SIZES = {"S": 12, "R": 39, "H": 25, "Y": 20, "L": 26, "V": 35, "W": 12, "K": 28, "J": 35,
               "h": 21, "Q": 40, "B": 19, "I": 50, "N": 20, "O": 48}


def make_day(seed, count, malformed=0):
    """`count` messages and their rows. The last `malformed` of every 1,000 have a type or a length
    ITCH does not define, which the store must keep all the same."""
    rng = random.Random(seed)
    now, messages, rows = 34_199 * SECOND, [], []
    for seq in range(count):
        # Several messages often share a nanosecond, and a gap may cross a minute.
        now += rng.choice((0, rng.randrange(1_000), rng.randrange(50_000_000)))
        locate = rng.randint(1, 9)
        stock = b"SYM%-5d" % locate
        side, shares, price = rng.choice(b"BS"), rng.randint(1, 9_999), rng.randint(1, 5_000_000)
        new, ref = 1_000 + seq, 1_000 + rng.randrange(seq + 1)
        # Each type's body on the wire, then its order reference, side, shares, price and stock.
        orders = {
            "A": (struct.pack(">QBI8sI", new, side, shares, stock, price),
                  new, side, shares, price, stock),
            "F": (struct.pack(">QBI8sI4s", new, side, shares, stock, price, b"GSCO"),
                  new, side, shares, price, stock),
            "E": (struct.pack(">QIQ", ref, shares, seq), ref, 0, shares, 0, b""),
            "C": (struct.pack(">QIQcI", ref, shares, seq, b"Y", price), ref, 0, shares, price, b""),
            "X": (struct.pack(">QI", ref, shares), ref, 0, shares, 0, b""),
            "D": (struct.pack(">Q", ref), ref, 0, 0, 0, b""),
            "U": (struct.pack(">QQII", ref, new, shares, price), ref, 0, shares, price, b""),
            "P": (struct.pack(">QBI8sIQ", ref, side, shares, stock, price, seq),
                  ref, side, shares, price, stock),
        }
        if seq % 1_000 >= 1_000 - malformed:
            messages.append(rng.choice(b"Azz").to_bytes() + rng.randbytes(rng.randrange(60, 90)))
            # It has no time that can be read, so it takes the time of the message before it.
            rows.append(Row(seq, rows[-1].ts if rows else 0, messages[-1][0], 0, 0, 0, 0, 0, b""))
            continue
        if rng.random() < 0.05:
            kind = rng.choice(list(OTHER_SIZES))
            body, *fields = rng.randbytes(OTHER_SIZES[kind] - 11), 0, 0, 0, 0, b""
        else:
            kind = rng.choices(list(ORDER_WEIGHTS), ORDER_WEIGHTS.values())[0]
            body, *fields = orders[kind]
        messages.append(header(kind.encode(), locate, rng.randrange(65_536), now) + body)
        rows.append(Row(seq, now, ord(kind), locate, *fields))
    return messages, rows


def run(tool, *arguments, stdin=""):
    """Runs a built program and returns its exit code, stdout and stderr."""
    return subprocess.run([TOOLS / tool, *map(str, arguments)], input=stdin, capture_output=True,
                          text=True, timeout=300, check=False)


def ingest(source, store, segment_records):
    """Stores an ITCH file with the real program."""
    done = run("tick_roundtrip", "ingest", source, store, "--durability", "page_cache",
               "--segment-records", segment_records)
    assert done.returncode == 0, done.stdout + done.stderr
