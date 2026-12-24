# tick-store benchmarks and targets

Status: what is done and what is open is in [docs/TASKS.md](docs/TASKS.md#phase-4-final-review-and-done-criteria), Phase 4. The measured code is `ede0176`, the freeze: none of the code the benchmarks and the comparison build and run changed after that commit. The fuzz harness is judged at `8616263`, where the library code measured at `ede0176` is identical: only `fuzz/`, two unit-test files and `scripts/coverage.sh` differ. Every verdict is in [RESULTS.md](RESULTS.md#targets).

Every source figure below is a published figure, or
arithmetic on one, used as a target or as context. The exceptions are the file facts in CR-1 and Data, which come from the downloaded
files. Each source was opened, and the `Checked` column records that it was opened a second time and any derived figure
recomputed from the raw values. [docs/NOTES.md](docs/NOTES.md#how-the-sources-were-read) says how they were read.

Full evidence, with quotes and locations, is in `research/evidence/`.

## How to read this file

- **Direct**: measured on Nasdaq ITCH data, or a fact about it.
- **Context**: measured on other hardware or another workload. It shows what good looks like and proves nothing about this
  target. Almost every target here is context, because no published source measures columnar storage of ITCH.
- **Relative**: the target is to beat a comparison system on the same harness, so the number comes from our own run.
- **UNCONFIRMED**: no source supports a number. The row says where I looked. No figure has been invented to fill the gap.
- **Derived**: arithmetic on published figures, shown in the row. The source does not state the result.
- A missed target stays in this file, and targets are not lowered to fit. Its measured number is in
  [RESULTS.md](RESULTS.md#targets), and the number, the gap and, where it was measured, the reason are in
  [WRITEUP.md](WRITEUP.md#missed-targets).

## Hosts

Results from the two hosts are kept apart and never mixed.

| Label | Machine | Measurement limits |
|---|---|---|
| macOS | Apple M4 Max, 12 P and 4 E cores, 64 GiB, macOS 27.2, APFS on internal SSD | No pinning. 24 MHz timer, about 42 ns per tick. Results are unpinned and have no hardware counters. NEON only: no SVE, no bit-deposit instructions. Run under the machine's measurement lock (`measure.sh`): the machine's wrapper that runs one measurement at a time, with the governor set on Linux. It is not in this repository; [README.md](README.md#benchmarks) states what such a wrapper must do. |
| Linux | AMD Ryzen Embedded V1605B (Zen 1), "the Ryzen" on this page, 4 cores and 8 threads, 2.0 GHz base, 4 MB L3, 15.33 GiB RAM (`host.mem_total_bytes` in `results/fullday-capacity-12302019.json`), Debian 13, kernel 6.12 | Pin with `taskset -c 4`. Nothing keeps its SMT sibling, `cpu5`, idle: each run records how busy `cpu5` was, case by case or system by system, and the validators refuse a run with it over 5% busy in any of them. Boost stays on and the clock is free to move, so no run used a fixed clock; the reported benchmark runs at `ede0176` averaged 2.74 to 3.57 GHz in their timed passes, case by case. TSC resolution about 10 ns. `perf` `:u` events only. AVX2 runs as two 128-bit halves; PEXT and PDEP are microcoded. Run under the host's measurement lock (`measure.sh`). Headline pinned numbers come from here. |

## Definitions

- **Record**: one ITCH message of the source file.
- **Source bytes**: the decompressed ITCH stream, including the 2-byte length prefix on every message. The `.gz` is not the baseline.
- **Data**: the reference day is `12302019.NASDAQ_ITCH50.gz`, 3,524,013,057 bytes compressed, 8,251,407,909 decompressed, 268,744,780
  messages. The second day is `10302019.NASDAQ_ITCH50.gz`, 3,872,931,242 bytes compressed, 9,035,016,843 decompressed, 293,989,079
  messages. Both days' figures are measured from the files. The SHA-256 pins are in `scripts/data_pins.json`.
- **Ratio**: source bytes divided by stored bytes. Stored bytes include everything needed to re-serialise the source exactly:
  indexes, permutations, exceptions and metadata. Every system is measured against the same baseline.
- **Durability class A**: returns once data is in the OS page cache. **Class B**: returns after a flush to the device.
  Classes are never compared with each other. See `research/evidence/column-systems.md` section 2.4.
- **Warm**: the files a query reads are proven resident, not assumed. **Cold**: proven evicted. See `docs/TASKS.md` for the methods.
- **Query set**: Q1 one second of all symbols at the open; Q2 one hour of one symbol; Q3 per-minute aggregate of one symbol over
  one hour; Q4 one millisecond of all symbols; Q5 full-day scan of one column. Rows returned and bytes decoded are reported with
  each latency.

## Correctness gates

These come from the project's brief, written before any measurement, so they need no published source. Each one must pass before any speed number counts.

| ID | Gate | Check |
|---|---|---|
| G-1 | Every record of the full pinned day round-trips bit-exact | Re-serialise every record, compare bytes with the source across the whole day, and also compare the SHA-256 of the whole stream |
| G-2 | The check catches corruption | An injected single-bit corruption is detected, with the location reported |
| G-3 | Every parser and decoder is fuzzed | Each libFuzzer target runs clean for 30 minutes under the heavy-job lock (`heavy.sh`) |
| G-4 | Gorilla is built and measured | Delta-of-delta timestamps and XOR floats exist and run on this data, whatever the result |

G-3's `heavy.sh` is the machine's wrapper that holds heavy jobs back while a measurement runs. It is
not in this repository; [README.md](README.md#benchmarks) states what the measurement wrapper it
waits on must do.

G-2 is judged on the flips `scripts/g2_plan.py` plans for each pinned day's store: bit 1 of the
middle byte of the middle segment's first timestamp block, and bit 1 of the footer's middle
byte, moved on past a block or section entry's CRC32C, each with CRCs on and off. Its verdict
holds for those flips, not for any flip. What other flips do is known from two small stores,
every bit of every byte flipped in turn (`tests/scripts/oracle_fixtures/all-bit-sweep.json`,
held by `tests/scripts/test_check_oracle.py`): with CRCs on, every flip is caught; with them
off, the entries' CRC32Cs and the trailer's footer CRC32C, which nothing then reads, pass, and so
do 0.96% and 0.33% of the two stores' block payload bit positions, each leaving every record
intact. The data flip is not steered away from such bits.

## Compression targets

Ratio does not depend on the host.

| ID | Target | Source value | Source | Measured on | Fit | Checked |
|---|---|---|---|---|---|---|
| CR-1 | Whole store ratio beats the pinned file's own `.gz`: at least 2.3415 on 12302019 | 8,251,407,909 decompressed / 3,524,013,057 `.gz` = 2.34148, so 2.3415 is the floor rounded up to exceed it. Second day, 10302019: 2.333, from 9,035,016,843 / 3,872,931,242. Derived | Sizes measured from the downloaded file, whose gzip trailer agrees; https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/ | That file. gzip level not stated. Sibling days: 2.314 to 2.341 | **Direct**. A floor, not an ambition. The only whole-file ratio published on ITCH | 12302019 downloaded and measured 2026-10-30. 10302019 downloaded and measured 2026-10-30 |
| CR-2 | Whole store is smaller than Parquet, ArcticDB and QuestDB, each tuned per its docs | None | Our harness | Same records, same machine | **Relative**. No published ratio exists on ITCH for any of them | n/a |
| CR-3 | Timestamp column at most 20.0 bits per value | `Time` 31.3% of an 8-byte timespan at zstd 1. 20.0 bits is derived | KX, https://code.kx.com/q/kb/compression/fsicasestudy/ | NYSE TAQ `quote` table, one day in 2022, 1.78 B rows, parted by symbol, 128 KB blocks. Vendor | Context. Real US equity timestamps under a generic codec, so a dedicated codec should beat it. ITCH file order differs from per-symbol order | opened 2026-10-30 |
| CR-4 | Add-order price column at most 7.9 bits per value | ALP 7.9 bits/value on Stocks-USA, against a 64-bit baseline | ALP, Table 4, PDF p. 9, https://ir.cwi.nl/pub/33334/33334.pdf | INFORE stock prices as doubles, 282 M values, 2 decimal places. Ratios are independent of hardware | Context. Closest published data to tick prices, but not ITCH and not integers | opened 2026-10-30 |
| CR-5 | Best integer scheme at least 1.53x smaller than Gorilla XOR on the same price column | 1.82x vs 1.19x. 1.53 is derived | BOS, ICDE 2025, Fig. 10(a), printed p. 1384, https://sxsong.github.io/doc/25ICDE-BOS.pdf | Nifty-Stocks, same harness, granularity unknown | Context. The closest XOR vs integer result on stock prices. If integer loses, that is a finding | opened 2026-10-30 |
| CR-6 | Order reference columns at most 11.2 bits per value | `Sequence_Number` 35.1% of a 4-byte `int` at zstd 14. 11.2 bits is derived | KX, same page | Same table. Its order-0 entropy is 26.2 bits | Context. A sequence number, not an order reference, and stated in bits because the columns differ in width: ITCH references are 8 bytes. They are the largest byte class in ITCH, 28 to 32% | opened 2026-10-30 |
| CR-7 | Shares columns at most 3.8 bits per value | `Offer_Size` 11.8% of a 4-byte `int` at zstd 22. 3.8 bits is derived | KX, same page | Same table | Context | opened 2026-10-30 |

CR-2 is judged on QuestDB's table as its queries read it, 22,897,786,880 B on the full day. QuestDB can also convert a day's
partition to Parquet, which left 5,626,335,232 B after the queries, by the same results file. That form's read-back was not proven
on the full day, and it is still larger than tick-store's 1,758,240,768 B, so CR-2's verdict is the same against either.

Gorilla XOR on ITCH prices is measured and reported beside CR-4 and CR-5. For scale, published Gorilla on stock doubles is 37.7
bits/value (ALP Table 4, Stocks-USA), and the original 1.37 bytes per point is on regular monitoring data (see Reference numbers).

## Decode targets

| ID | Target | Host | Source value | Source | Measured on | Fit | Checked |
|---|---|---|---|---|---|---|---|
| DS-1 | Sequential Gorilla XOR decode of doubles at most 2.12 ns/value | macOS | 2.12 ns/value, batched scalar, format unchanged | TsFile dev list, http://www.mail-archive.com/dev@tsfile.apache.org/msg00679.html | "ARM64 macOS", chip not stated, 500,000 smooth synthetic values, single stream. Not peer reviewed | Context. ITCH prices will mispredict more | opened 2026-10-30 |
| DS-2 | Sequential Gorilla decode at most 21.3 cycles/value, from `perf` `cycles:u` | Linux | 0.047 tuples/cycle. 21.3 is derived | ALP, Table 5, PDF p. 10, https://ir.cwi.nl/pub/33334/33334.pdf | Ice Lake 8375C 3.5 GHz, all data sets, L1 resident | Context. A newer core; a gap on Zen 1 is expected and will be stated (written before the measurement; the measured figure is in [RESULTS.md](RESULTS.md#targets)) | opened 2026-10-30 |
| DS-3 | 64-bit block delta decode, unpack plus prefix sum, at least 3.6 G values/s | macOS | 0.335 + 0.551 = 0.886 cycles/value at 3.2 GHz. Derived | FastLanes raw CSVs, github.com/cwida/FastLanes commit f0edc10, `publications/data_parallelized_encodings/fls_pub/results/m1/` | Apple M1 NEON, T=64, L1 resident, median across widths. Two passes, not one kernel | Context. M1, not M4 Max. Our kernel benchmark must match the L1-resident setup | opened 2026-10-30 |
| DS-4 | Same kernel at most 0.377 cycles/value on AVX2 | Linux | 0.191 + 0.186 = 0.377. Derived | Same commit, `results/zen3/` | Zen 3 EPYC 7R13 AVX2, T=64, L1 resident | Context. Zen 1 splits 256-bit operations, so a miss is expected. Keep the target and state the gap (written before the measurement; the measured figure is in [RESULTS.md](RESULTS.md#targets)) | opened 2026-10-30 |
| DS-5 | Price block decode at least 4,605 MB/s of 8-byte values, on one core | macOS, Linux | ALP 4,605 MB/s on Stocks-USA | VIREL, Table I, p. 9, https://arxiv.org/pdf/2607.22433 | AMD EPYC 9554, one core. Preprint | Context. A real-data decode, unlike DS-3. Zen 1 will fall short (written before the measurement; the measured figure is in [RESULTS.md](RESULTS.md#targets)) | opened 2026-10-30 |
| DS-6 | SIMD layout decodes the same column at least 14x faster than the sequential Gorilla stream | macOS | 5.920 / 0.423 µs per 1,000 values = 14x. Derived | apache/datafusion discussion 24935, https://github.com/apache/datafusion/discussions/24935 | Apple M2 Max, third-party Rust benchmark by the fastalp author, three data sets | Context. Vendor-style, and ALP against Gorilla rather than our layout | opened 2026-10-30 |
| DS-7 | SIMD layout speedup over the Gorilla stream | Linux | None | **UNCONFIRMED** | Looked at ALP Table 5 and Fig. 4, FastLanes raw data, Arrow PRs. The 55x in ALP Table 5 is AVX-512 on Ice Lake, which this host lacks; nothing covers AVX2 on Zen 1 | Report the measured figure and the ISA | n/a |
| DS-8 | Delta-of-delta reconstruct kernel at least 8.20 GB/s of 32-bit values, with no bit parsing | macOS | 8.20 GB/s pipelined; 3.65 GB/s naive | Ashton Six, https://github.com/ashtonsix/perf-portfolio/tree/main/delta, README Results | Neoverse V2, NEON, 4 KiB, single thread, L1 hot. One unreviewed author | Context. The only delta-of-delta kernel figure found | opened 2026-10-30 |
| DS-9 | Delta-of-delta decode including bit parsing | Both | None | **UNCONFIRMED** | Looked at Gorilla, Chimp, Elf, ALP, FastLanes, Sprintz Fig. 6 (plot only), TurboPFor, Beringei. Gorilla states no per-core rate | Report the measured figure | n/a |

### How each decode target is measured

Written before the first reported run. Two binaries hold every case, each run through `scripts/run_bench.py` under the
host's `measure.sh`, one process per case (README.md, "Benchmarks"). `bench/simd_kernel_bench` times kernels on seeded
input, one vector of 1,024 values in L1, as FastLanes and Ashton Six measure. `bench/column_decode_bench` builds two
columns of real data from the pinned slice `12302019-open` and times their decode, after the slice matches its pin and
each decode gives its column back bit for bit. The price column is the store's own add-order price column, 3,153,991
values grouped by (locate, side) as the store's segments keep them; the timestamp column is the slice's 6,125,294
timestamps in file order. Every rate is the median of ten timed passes.

| ID | Cases | Figure | Host |
|---|---|---|---|
| DS-1 | `gorilla_xor/add_price`: the price column as dollar doubles, price / 10^4, one Gorilla XOR stream in blocks of 4,096 | ns a value, 10^9 over the median values a second | macOS |
| DS-2 | `gorilla_xor_l1/add_price`: the same coding, as many 1,024-value vectors evenly spaced through the column as fit 16 KiB encoded, one block each, decoded in turn, so input and output stay in Zen 1's 32 KiB L1 | `cycles:u` over values decoded, from the same timed passes | Linux |
| DS-3 | `pfor_delta_two_pass/w=0..64/neon`, unpack then inverse delta, the form the NEON set uses; `pfor_delta_fused/w=0..64/neon` beside it | G values a second, the median across the 65 widths, FastLanes' own statistic | macOS |
| DS-4 | `pfor_delta_fused/w=0..64/avx2`, the form the AVX2 set uses; `pfor_delta_two_pass/w=0..64/avx2` beside it | `cycles:u` a value, the median across the 65 widths | Linux |
| DS-5 | `store_decode/add_price`: the store's chunks of the price column from `encode_column`, PFOR delta with an adaptive scale and zstd where smaller, decoded by `decode_column` piece by piece as the reader does | MB/s of 8-byte values, the median values a second times 8 | both |
| DS-6 | Timestamps: `gorilla_dod/timestamp` against `pfor_delta/timestamp`, the same values. Prices: `gorilla_xor/add_price` against `store_decode/add_price`, the same values | Gorilla's ns a value over the layout's, from one results file. Judged on each column | macOS |
| DS-7 | As DS-6 | As DS-6, with the instruction set | Linux |
| DS-8 | `dod_reconstruct/scalar`: `delta_of_delta_decode`, the two running sums PFOR's delta-of-delta transform runs after unpacking, a transform the store's writer never chooses, on 1,024 values, no bit parsing. Each call restores its input from a copy, and `restore_copy/scalar` times that copy alone | GB/s counted as 32-bit values, values a second times 4, since the source counts 32-bit values and ours are 64-bit lanes | macOS |
| DS-9 | `gorilla_dod/timestamp`, Gorilla's bit parsing; `pfor_dod/timestamp`, delta-of-delta on the vector layout | ns a value and values a second, with the instruction set | both |

### Measured decode results

At `ede0176`, the freeze, the cases above through `scripts/run_bench.py` under each host's `measure.sh`:
`TICK_STORE_MEASURE=<measure.sh> python3 -I scripts/run_bench.py build/bench/bench/column_decode_bench`, and the same for
`simd_kernel_bench`. macOS is the M4 Max, NEON, unpinned, no counters, at load 1.40 to 3.99 at the start of a case. Linux is the Ryzen,
AVX2, pinned to cpu4 with `cycles:u`, at load 0.44 to 1.11 at the start of a case, cpu5 at most 3.92% busy. Results: `results/bench/macOS-column_decode-ede0176b10bb.json`,
`results/bench/macOS-simd_kernel-ede0176b10bb.json`, `results/bench/Linux-column_decode-ede0176b10bb.json`, `results/bench/Linux-simd_kernel-ede0176b10bb.json`.
The Linux kernel file is the third of three runs at `ede0176`, the first whose every case kept the sibling rule: the first two were
refused for cpu5 over 5% busy, in 2 and in 4 of 314 cases (docs/NOTES.md, "The freeze's results"). Before them, two complete runs at
`bcbf873` were refused in 19 and in 11 of 314 cases (docs/NOTES.md, "Decode targets under measure.sh"), and three at `b053aff` in 9, 7
and 13 (docs/NOTES.md, "DS-4: three more refusals"). Gaps and reasons are there too.

Each decode target's verdict, with its measured figure and the file it comes from, is in [RESULTS.md's targets table](RESULTS.md#targets), and every case's figures are under
[Benchmarks](RESULTS.md#benchmarks) there. Gorilla is scalar code, so DS-1 and DS-2 time the same code in every build,
and DS-8's kernel is scalar code in every instruction set.

## Write targets

Every write number states its durability class and flush granularity.

| ID | Target | Host | Source value | Source | Measured on | Fit | Checked |
|---|---|---|---|---|---|---|---|
| WT-1 | Full-day ingest, class A, one thread, at least 8.59 M records/s | Both | QuestDB 8.59 M rows/s at 100,000 hosts | https://questdb.com/blog/clickhouse-vs-questdb-comparison/ ingestion table | Vendor. r8a.8xlarge, 32 vCPU, 32 workers, TSBS `cpu-only`, uncompressed hot tier, default `nosync` | Context. Theirs is 32 workers on a server with no compression. Ours is one thread with compression, so Linux may fall short (written before the measurement; the measured figure is in [RESULTS.md](RESULTS.md#targets)) | opened 2026-10-30 |
| WT-2 | Sustained ingest above 2,732,762 messages/s, the highest TotalView rate published | Both | `1ms_mps` 2,732,762, Dec 2024, row `Nasdaq TotalView-ITCH (FPGA)`. The plain `Nasdaq TotalView` row is 2,547,190 for Nov and 2,439,000 for Dec | Nasdaq bandwidth report, sheet `BandwidthDec24`, https://web.archive.org/web/20250123185610/https://www.nasdaqtrader.com/content/technicalsupport/specifications/dataproducts/bandwidthreport.xls | Nasdaq live feed. The file calls these figures an average trading day in continuous trading, warns the open can run significantly higher, and does not define the columns | **Direct** for the domain. A floor, not a true peak | opened 2026-10-30 |
| WT-3 | Class A ingest at least as fast as each comparison system | Both | None | Our harness | Rows visible to queries, not rows sent | **Relative** | n/a |
| WT-4 | Class B ingest at least as fast as each comparison system, at stated flush granularity | Linux | None | **UNCONFIRMED** for any absolute figure | Looked at QuestDB docs and blogs: no throughput under `sync`. ArcticDB: no ingest figure. Arrow: no fsync in the writer | **Relative**. macOS class B is not like-for-like, because LMDB uses `F_FULLFSYNC` and QuestDB plain `fsync` | n/a |

WT-3 and WT-4 are judged on both of a write's clocks, the total and engine-only, the total less
`python_seconds` (`compare/README.md`, "A write's two times"). Their inputs are not alike on the
Linux day. tick-store's input, the day's ITCH file, is made resident in memory before its write
clock starts: in `results/compare/Linux-12302019-full-ede0176b10bb.json` each of its writes has
`input_resident_pages_at_start` equal to `input_pages`, 2,014,504, and `device_bytes_read` of
250,916,864 B (class A) and 274,239,488 B (class B) for the headline. The other systems' input, the
day's export, 23,861,669,888 bytes in 5,825,603 pages, was taken as the page cache held it and read
from the device inside the clock: at the headlines' clock start 2,259,585 (Parquet), 2,373,595
(ArcticDB) and 2,533,467 (QuestDB) of its pages were resident for class A and 4,033 for class B,
and `device_bytes_read`, the block device's sectors read machine-wide over the call, was
19,501,752,320, 18,411,094,016 and 21,521,625,088 B for class A and 23,846,309,888,
23,850,713,088 and 24,631,062,528 B for class B. Engine-only takes out reading the input and putting
it in the form the system's call takes, but the device bytes are counted over the whole clock, so
engine-only may hold them as well. Since this run's records show those device reads inside every
other system's clock, the two-clock rule does not take the asymmetry out. Between the replaced run
and this one, ArcticDB's class B total went from 123.6 s to 381.4 s and its engine-only time from
42.6 s to 291.8 s; the cause of that move was not measured and is not known. This run's record shows
that write starting with 4,033 of its input's 5,825,603 pages resident and reading 23,850,713,088 B
from the device inside the clock. The replaced run's record keeps, of the class B writes, an input
residency figure for tick-store's write (`input_resident`, 2,014,504 of 2,014,504 pages resident)
and none for Parquet's, ArcticDB's and QuestDB's, and no device-read figure for any write; and of
their read-backs, every system's: that the day's ITCH file and its export were evicted before it,
with 0 of their 7,840,107 pages resident after (`inputs_evicted_before`). So that record cannot show
what the cache held when ArcticDB's write started or how much it read. Each figure comes from one host, whose 15.33 GiB of memory is less than the export, and one write per class.
A fair protocol would start every system's clock with its input in the same proven state: on this
host every input evicted before the clock, tick-store's included, or on a host that can hold them
every input resident, as on the slice, with more than one write per class. RESULTS.md gives these
inputs beside each write verdict against another system.

## Query targets

Warm and cold are reported separately, with how cold was achieved and proven.

| ID | Target | Host | Source value | Source | Measured on | Fit | Checked |
|---|---|---|---|---|---|---|---|
| QL-1 | Q2 warm median at most 16.9 ms | Both | 0.0169 s, hour slice, single ticker | tse_tick, Table 6, PDF p. 10, https://arxiv.org/abs/2608.23053 | DuckDB on Hive-partitioned Parquet, i5-14400F, 1.5 M-row store, 52 rows returned. Preprint | Context. Far smaller store | opened 2026-10-30 |
| QL-2 | Q3 warm median at most 0.41 ms | Both | 0.41 ms, `single-groupby-1-1-1` | https://questdb.com/blog/clickhouse-vs-questdb-comparison/ query table | Vendor. r8a.8xlarge, TSBS, two days of 4,000 hosts, median of 3, warm, `--workers=1` | Context. The closest published shape to a filtered short-range aggregate | opened 2026-10-30 |
| QL-3 | Q4 cold mean at most 10 ms | Both | 10 ms, TimescaleDB, `O-T`: top of the book at a random time. kdb+ on-disk 11, InfluxDB 124, ClickHouse 706. kdb+ in-memory 5 is not a cold read | Barez et al., Table 6, PDF p. 23, https://arxiv.org/pdf/2301.12561 | i7-1065G7 PC, 16 GB, SSD, 33 M order-book records, mean of 10 executions, standby list cache cleared before each. Versions not stated. Preprint | Context. The only published cold-cache point lookup on order-book data | opened 2026-10-30 |
| QL-4 | Lowest median and p99 of the four systems on every query, warm and cold | Both | None | Our harness | Same queries, same machine, same run conditions | **Relative** | n/a |

## Measured results for the other targets

The Targets block of `RESULTS.md` is generated from `scripts/targets.json` and the committed results
files, and `scripts/check.sh` fails if it goes stale. The decode
targets are under "Measured decode results". Linux figures are pinned to cpu4, from
`results/compare/Linux-12302019-full-ede0176b10bb.json`, at `ede0176`, the freeze. The day it
replaced, at `67ae574`, is kept in `results/compare/replaced/`, and a comparison verdict is judged
on both: where they differ, RESULTS.md gives both runs and counts the less favourable. macOS
figures are unpinned, from `results/compare/macOS-12302019-full-tickstore-ede0176b10bb.json`, a
full day of tick-store alone at `ede0176`. The CR figures come
from `results/codec-eval-12302019.json` and `results/store-size-12302019.json`.

Each of these targets' verdicts, with its measured figures, the marks set beside it and, for a
write against another system, where each system's input was, is in
[RESULTS.md's targets table](RESULTS.md#targets). G-3 is judged at `8616263`, where the library code
measured at `ede0176` is identical.

## Reference numbers

These are context only. They are recorded so the write-up can cite them, and are not targets. Each source was opened.
The TritanDB, KX, ALP, VIREL and datafusion rows were opened a second time, but not Gorilla, Lemire, Stream VByte,
Agner Fog or TSM-Bench, since no target rests on them.

| Value | Counted | Source | Measured on |
|---|---|---|---|
| 23.2 bits per timestamp, derived from 35.9 MB over 12.4 M rows | Delta-of-delta at nanosecond resolution; 5.2 bits at milliseconds | TritanDB, Table 5, https://arxiv.org/pdf/1801.07947 | Shelburne data, regular with jitter. Preprint |
| Bid price 3.6 to 4.9 bits/value, from 5.6 to 7.6% of an 8-byte `float`. Trade price 4.9 to 6.5, from 15.2 to 20.2% of a 4-byte `real`. Derived | zstd 22 down to zstd 1, generic codec | KX, https://code.kx.com/q/kb/compression/fsicasestudy/ | NYSE TAQ, parted by symbol. Bid prices repeat heavily, unlike add orders, so these bracket CR-4 rather than replace it |
| 1.37 bytes per point, 12x | Timestamp plus value, against 16 raw bytes | Gorilla, Sec. 2.1, https://www.vldb.org/pvldb/vol8/p1816-teller.pdf | Facebook monitoring data, fixed intervals |
| 96.39% of timestamps in 1 bit | Delta-of-delta zero case | Gorilla, Fig. 3 | 440,000 regular timestamps |
| Gorilla 37.7, Chimp128 12.2, Elf 8.8, Zstd 7.8 bits/value | Stocks-USA, 64-bit baseline | ALP, Table 4 | INFORE stock doubles |
| Gorilla decode 766 MB/s, ALP 4,605 MB/s | One core, Stocks-USA | VIREL, Table I | EPYC 9554. Preprint |
| 5.92 ns/value Gorilla decode | Average of three data sets | apache/datafusion discussion 24935 | M2 Max, third party |
| 3.9 scalar, 3.6 naive, 8.9 fast billion values/s | 32-bit prefix sum, 1,000 values all 1 | https://lemire.me/blog/2026/03/08/prefix-sums-at-tens-of-gigabytes-per-second-with-arm-neon/ | Apple M4 4.5 GHz, NEON |
| 39.6 / 32.0 / 36.2 GB/s | Stream VByte decode, random 32-bit, no delta | https://fast-pack.github.io/streamvbyte/ | Apple M4 Max, NEON |
| PEXT latency 18, reciprocal throughput 18 | Cycles, Zen 1 | Agner Fog instruction tables, p. 90, https://www.agner.org/optimize/instruction_tables.pdf | Ryzen 7 1800X |
| 18.4 M and 2.9 M points/s | ClickHouse and QuestDB 6.2.1 bulk load | TSM-Bench, Table 3, https://www.vldb.org/pvldb/vol16/p3363-khelifati.pdf | Xeon E5-2620 v4, HDD, synthetic. Peer reviewed |

## Code-quality bar

Drawn from reading Beringei, Prometheus chunkenc, ClickHouse, DuckDB, cwida/ALP, streamvbyte, simdcomp, FastPFor, Arrow, Highway,
ArcticDB and QuestDB, with file and line evidence pinned to commits. No single project read meets every item, so the bar is
stricter than any of them. A reviewer fails a change if an item is unmet. The full list, with the check for each item and the
code it traces to, is `research/evidence/code-quality.md` section 16.

- **Decoding (D1-D11)**: one bounds-checked reader; typed errors carrying field, offset, expected and actual; every size checked
  before use; XOR window validated before any shift; unsigned delta arithmetic; widths 0 and 64 explicit in every backend; size
  arithmetic that cannot overflow; allocations bounded before trusting a count; exact count or an error; truncation at every byte
  length raises; unknown ids and widths rejected.
- **On-disk format (F1-F7)**: fixed header with magic, version and size; explicit little-endian; per-block CRC32C verified by
  default; one codec registry with retired ids reserved; old files of a released format stay readable; golden bytes both ways;
  incomplete files detected. Versions 1 and 2 of the ITCH store were never released, and are not read
  ([docs/store.md](docs/store.md#sections)).
- **API (A1-A3)**: spans and `[[nodiscard]]` results; a written over-read contract; view lifetimes tied to the mapping.
- **SIMD (S1-S7)**: forcible scalar path; one shared prolog, kernel and tail driver; exact-size buffers under ASan; every width,
  offset and tail per kernel; a direct scalar-vs-kernel `memcmp`; no silent skips; no typed unaligned loads.
- **Tests (T1-T4)**: corrupt fixtures for the validated fields, but for those
  [docs/NOTES.md](docs/NOTES.md#refusals-no-unit-test-names) lists as named by no unit test; bit-exact float comparison; boundary
  lists at every bucket edge; encoded size pinned.
- **Fuzzing (Z1-Z7)**: raw bytes reach decoders below the checksum; decode, re-encode, compare oracle; memory capped; seeds from the
  real encoder; reach measured; crashers become tests; at least 4 minutes per target on each change.
- **CI (C1-C2)**: ASan and UBSan with no recover on all tests; TSan on concurrent tests; warnings as errors; every matrix axis
  changes the build.
- **Mmap and durability (M1-M9)**: data durable before the commit point; atomic metadata replace; sync failure is fatal;
  `F_FULLFSYNC` on macOS; mapped length proved at open; torn-write tests; a written SIGBUS stance; named durability modes; `munmap`
  checked with the mapped length.
- **Benchmarks (B1-B6)**: seeded stable inputs; verify before measuring; elision prevented; ratio plus counters from the same run,
  with unavailable counters marked; production path measured; predictor not trained on one input.
