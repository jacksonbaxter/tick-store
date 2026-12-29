"""A made-up ITCH 5.0 day, for the acceptance tests, and a way to run the built programs on it.

make_day() builds each message by hand from the ITCH 5.0 layouts, beside the row a query should
report for it. Only the length prefix and the common header come from project code, frame() and
header() in scripts/check_oracle.py, which build them from the layouts too. No C++ code makes
either the messages or the rows, so nothing here can agree with a bug in the programs by sharing it.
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
HOUR = 3_600 * SECOND

# The most a query can report, though 4 and 8 bytes on the wire go twice as high: shares and prices
# to 2^31 - 1, a price of $214,748.3647 where ITCH's own most is $200,000, and order references and
# match numbers to 2^63 - 1. A message past either is stored exactly, and in a query it has no
# locate, shares or price, so a query for its stock leaves it out. compare/README.md, "Raw", has
# the rule.
LIMIT_32, LIMIT_64 = 2**31 - 1, 2**63 - 1

# A message as a query reports it: nanoseconds from midnight, prices in 1/10,000 dollar, and
# zero or empty where the message has no such field.
Row = namedtuple("Row", "seq ts msg_type locate order_ref side shares price stock")

# How often each order message comes, and the length of every other message type.
ORDER_WEIGHTS = {"A": 30, "F": 5, "E": 12, "C": 4, "X": 11, "D": 16, "U": 10, "P": 6}
OTHER_SIZES = {"S": 12, "R": 39, "H": 25, "Y": 20, "L": 26, "V": 35, "W": 12, "K": 28, "J": 35,
               "h": 21, "Q": 40, "B": 19, "I": 50, "N": 20, "O": 48}


def make_day(seed, count, odd=0):
    """`count` messages and their rows, from 04:00 to 20:00, with values up to the most a query
    can report. The last `odd` of every 1,000 are messages that a query reports only as a type,
    malformed ones and ones past that limit, which the store must keep whole all the same."""
    rng = random.Random(seed)
    locates = [*rng.sample(range(1, 65_535), 4), 65_535]
    now, messages, rows = 0, [], []
    for seq in range(count):
        # Bursts through the whole session, where several messages often share a nanosecond.
        if seq % 100 == 0:
            now = 4 * HOUR + 16 * HOUR * seq // count
        now += rng.choice((0, rng.randrange(1_000), rng.randrange(SECOND // 2)))
        locate = rng.choice(locates)
        stock, side = b"SYM%-5d" % locate, rng.choice(b"BS")
        shares, price = (rng.randint(1, rng.choice((9_999, LIMIT_32))) for _ in range(2))
        new, ref = (LIMIT_64 // count * (n + 1) for n in (seq, rng.randrange(seq + 1)))
        match = rng.randrange(LIMIT_64)
        is_odd = seq % 1_000 >= 1_000 - odd
        past_limit = is_odd and rng.choice(("", "shares", "price", "new"))
        if past_limit == "shares":
            shares += LIMIT_32 + 1
        elif past_limit == "price":
            price += LIMIT_32 + 1
        elif past_limit == "new":
            new += LIMIT_64 + 1
        # Each type's body on the wire, then its order reference, side, shares, price and stock.
        orders = {
            "A": (struct.pack(">QBI8sI", new, side, shares, stock, price),
                  new, side, shares, price, stock),
            "F": (struct.pack(">QBI8sI4s", new, side, shares, stock, price, b"GSCO"),
                  new, side, shares, price, stock),
            "E": (struct.pack(">QIQ", ref, shares, match), ref, 0, shares, 0, b""),
            "C": (struct.pack(">QIQcI", ref, shares, match, b"Y", price),
                  ref, 0, shares, price, b""),
            "X": (struct.pack(">QI", ref, shares), ref, 0, shares, 0, b""),
            "D": (struct.pack(">Q", ref), ref, 0, 0, 0, b""),
            "U": (struct.pack(">QQII", ref, new, shares, price), ref, 0, shares, price, b""),
            "P": (struct.pack(">QBI8sIQ", ref, side, shares, stock, price, match),
                  ref, side, shares, price, stock),
        }
        if past_limit:
            kind = rng.choice("AF")
            body, *fields = orders[kind]
        elif rng.random() < 0.05:
            kind = rng.choice(list(OTHER_SIZES))
            body, *fields = rng.randbytes(OTHER_SIZES[kind] - 11), 0, 0, 0, 0, b""
        else:
            kind = rng.choices(list(ORDER_WEIGHTS), ORDER_WEIGHTS.values())[0]
            body, *fields = orders[kind]
        if is_odd and not past_limit:
            kind, body = rng.choice("Azz"), rng.randbytes(60)  # a wrong length or an unknown type
        messages.append(header(kind.encode(), locate, rng.randrange(65_536), now) + body)
        if is_odd:
            # No locate, no fields, and the time of the row before it.
            rows.append(Row(seq, rows[-1].ts if rows else 0, ord(kind), 0, 0, 0, 0, 0, b""))
        else:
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
