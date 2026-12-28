# tick-store: one day of Nasdaq ITCH in a columnar store

tick-store keeps a trading day of Nasdaq TotalView-ITCH 5.0, {{ss_records}} messages in
{{ss_source_gb}} GB, in a store {{ss_ratio}} times smaller than the feed, {{cmpL_ts_B_alloc_gb}} GB
on disk against {{glance_disk_other}} GB for Parquet's smallest setup, and rebuilds the feed from it.
On a 2018 four-core AMD Ryzen running Linux (the Ryzen), it answers an hour of a stock in
{{cmpL_ts_q2_warm_med_ms}} warm, against {{cmpL_arcps_q2_warm_med_ms}} ms {{glance_arcps_q2_flag}} ({{mark:flags}}) for ArcticDB with a table per stock, while a
second and a millisecond across every stock take it {{gap_ql4_q1_x}} and {{gap_ql4_q4_x}} times as long as
{{cmpL_q1_warm_best_system}} and {{cmpL_q4_warm_best_system}}, and the whole-day sum of a column {{gap_ql4_q5_x}} times as long as
{{cmpL_q5_warm_best_system}} {{glance_q5_other_flag}} does.
A single writer thread there ingests {{cmpL_ts_A_msg_rate_m}} before a flush, {{gap_wt2_linux_x}} times
short of Nasdaq's published peak rate.

## At a glance

The Ryzen, each system in its fixed setup except on disk; queries are warm medians.

| | tick-store | Quickest or smallest other system: its figure | tick-store over it, or verdict |
|---|---|---|---|
| Disk, GB, each system's smallest setup | {{cmpL_ts_B_alloc_gb}} | Parquet: {{glance_disk_other}} | {{glance_disk_x}} |
| Day write before a flush, s, total; engine-only | {{cmpL_ts_A_total_s}}; {{cmpL_ts_A_engine_s}} {{glance_write_ts_flag}} | {{glance_write_other_system}}: {{glance_write_other_s}}; {{cmpL_arctic_A_engine_s}} {{glance_write_other_flag}} | missed; inputs not alike |
| A second of every stock (Q1), ms | {{cmpL_ts_q1_warm_med_ms}} {{glance_q1_ts_flag}} | {{cmpL_q1_warm_best_system}}: {{cmpL_q1_warm_best_ms}} {{glance_q1_other_flag}} | {{gap_ql4_q1_x}} |
| An hour of a stock (Q2), ms | {{glance_ts_q2_ms}} {{glance_q2_ts_flag}} | {{cmpL_q2_warm_best_system}}: {{cmpL_q2_warm_best_ms}} {{glance_q2_other_flag}} | {{glance_q2_not_counted}} |
| Its per-minute aggregate (Q3), ms | {{glance_ts_q3_ms}} {{glance_q3_ts_flag}} | {{cmpL_q3_warm_best_system}}: {{cmpL_q3_warm_best_ms}} {{glance_q3_other_flag}} | {{glance_q3_not_counted}} |
| A millisecond of every stock (Q4), ms | {{cmpL_ts_q4_warm_med_ms}} {{glance_q4_ts_flag}} | {{cmpL_q4_warm_best_system}}: {{cmpL_q4_warm_best_ms}} {{glance_q4_other_flag}} | {{gap_ql4_q4_x}} |
| The day's sum of a shares column (Q5), ms | {{cmpL_ts_q5_warm_med_ms}} {{glance_q5_ts_flag}} | {{cmpL_q5_warm_best_system}}: {{cmpL_q5_warm_best_ms}} {{glance_q5_other_flag}} | {{gap_ql4_q5_x}} |

The write row is not like-for-like: tick-store's input was in memory before its clock, with {{cmpL_ts_A_device_b}} B read from the
device inside it, and the others read theirs from disk inside theirs, {{cmpL_others_A_device_min_b}} to
{{cmpL_others_A_device_max_b}} B. On Q2 and Q3 the host swapped memory while the named systems were timed, in this run
and the replaced run, an earlier measurement on older code, so neither confirms the other and neither part counts. ArcticDB with a table per stock is faster:
{{glance_arcps_q2_ms}} ms {{glance_arcps_q2_flag}} on Q2 and {{glance_arcps_q3_ms}} ms {{glance_arcps_q3_flag}} on Q3.

## How it was measured

**Data.** The reference day is 30 December 2019, from Nasdaq's public sample files, and a second
day is 30 October 2019; the round trip and the bit-flip check ran on both days on the M4, and the
round trip on the reference day on the Ryzen. The round trip compares the
SHA-256 of the rebuilt stream with the source's.

**Hosts.** Every pinned figure comes from the Ryzen: {{cap_cpu}},
{{cap_mem_gib}} GiB of memory. Each benchmark is pinned to a core, and
refused if the core's hyperthread sibling was over {{code:sibling_busy_limit_pct}}% busy. Context
figures come from an Apple M4 Max laptop, "the M4": unpinned, no hardware counters.

**Clock.** The Ryzen ran with frequency boost on and no fixed clock, so systems
timed hours apart may have run at different clocks; what that costs was not measured.

**The comparison.** Parquet, ArcticDB and QuestDB each ran the setup the comparison fixed for it in
advance, plus the setups a selection run on a slice kept, among them ArcticDB with a table per
stock. The others read the day as parsed columns this project exported, {{cmpL_others_input_gb}} GB;
tick-store, its ITCH file. The query clocks differ: tick-store's stops with the rows in its query
process's memory, QuestDB's after sending every row to Python and building an Arrow table, which Parquet and ArcticDB
build in process; this favours tick-store against QuestDB, mostly on Q1 and Q2, by an unmeasured amount. Each query ran {{cmpL_warm_runs}} times
warm, its processes proven to read nothing from storage, host swapping counted apart, and {{cmpL_cold_runs}} times cold, proven evicted. A
write without a flush (class A) returns when the data is in the page cache; a flushed write (class
B), after a proven flush to the device. Each write is judged on both clocks, total and
engine-only. {{cmpL_method_input_note}} This favours tick-store.

Every figure here from a results file the [figure list]({{path:figures}}) names was measured
at commit `{{measured_commit}}`{{commit_exceptions}}.

## Data layout

**The file, in bytes.** A store is a container file: a {{code:container_header_bytes}}-byte
header, the blocks' payloads, a footer, and a {{code:container_trailer_bytes}}-byte trailer ([container.hpp](include/tick_store/store/container.hpp)).
The footer gives each block a {{code:block_entry_bytes}}-byte entry, and each segment's first block
a summary of its times and a bitmap of its stocks, up to {{code:locate_bitmap_max_bytes}} bytes, so
a time or stock filter reads the footer alone.

**Segments and stored order.** Records are cut into segments of {{seg_records}} messages,
{{ss_segments}} on the day ([docs/store.md](docs/store.md)). Inside a segment, records are sorted by
stock locate, the day's 16-bit number for each stock, and kept in file order within each stock, so
a single-stock query reads a range of each of the {{code:column_count}} columns. The `locate`
column holds each record's position in the segment's file order: the
permutation, which a window across every stock must decode whole. Columns are cut into pieces of {{code:piece_values}} values, the unit read and
checked, each holding {{code:piece_codec_blocks}} codec blocks of {{code:column_block_values}}
values behind an {{code:block_frame_bytes}}-byte frame.

**Where the bytes go.** Of the store's {{ss_stored_bytes}} bytes, timestamps take {{ss_ts_mb}} MB,
{{ss_ts_share}}% of the column payloads; then come the permutation in the `locate` column
({{ss_locate_mb}} MB), new-order references ({{ss_creation_ref_mb}} MB), references to existing
orders ({{ss_ref_distance_mb}} MB) and message types ({{ss_type_mb}} MB)
([store sizes]({{path:ss}})).

**References as distances within the stock.** An execute, cancel, delete or replace names an order
by a 64-bit reference. The best codec measured needs {{ce_referenced_ref_bits}} bits for it in file
order, {{ce_ref_distance_min_bits}} to {{ce_ref_distance_max_bits}} as a distance back in the day's
orders, and {{ce_ref_locate_distance_min_bits}} to {{ce_ref_locate_distance_max_bits}}, by message
type, as a distance back in the stock's own list, so I chose the last ([codec evaluation]({{path:ce}})).
As built, with block metadata, those distances cost {{ss_ref_distance_bits}}. A distance of 0
is an import: the full reference of an order created before the segment, since no state crosses a
segment; the day holds {{ss_imports}}, at {{ss_import_ref_bits}} each.

**Prices as integers, per stock.** ITCH prices are integers in units of 10^-4 dollars. The store
groups add prices by stock and side and codes them with PFOR delta (patched frame of reference on
the deltas), trying each block at a few scales. The best codec needs {{ce_add_price_best_bits}} per
price in file order, {{ce_add_price_pl_best_bits}} per stock and {{ce_add_price_pls_best_bits}}
per stock and side; as built, prices cost {{ss_add_price_bits}}. Per-stock figures here leave out
the permutation, which the store pays {{ss_locate_bits}} bits a record for.

**Timestamps: delta, not delta-of-delta.** ITCH timestamps are irregular: the
ideal code for a delta in file order is {{ce_ts_ideal_delta_bits}} bits, for a delta-of-delta
{{ce_ts_ideal_dod_bits}}. PFOR delta reaches {{ce_ts_best_bits}}, its patches saving
{{ce_ts_patch_saving_bits}} bits. I keep timestamps per stock as
residuals from a `time_base` column, the earliest time of each {{code:time_base_records}} records
in file order, where they cost {{ss_ts_bits}} with that column's {{ss_time_base_mb}} MB and block metadata.

**Sorting by stock, in bytes.** By arithmetic on bits as built against the codec evaluation's in file order, times each
column's count, stock order costs timestamps {{sort_ts_cost_mb}} MB, new orders' references
{{sort_creation_cost_mb}} MB ({{ce_creation_ref_bits}} against {{ss_creation_ref_bits}}) and the permutation {{ss_locate_mb}} MB,
where file order, to code distances within the stock, would need {{sort_file_locate_all_mb}} MB, at the best
codec measured, for every message's stock; it saves prices {{sort_price_saving_mb}} MB. On these columns the sort costs {{sort_net_mb}} MB net. Distances within the stock are a code in file order too, so the sort does not buy the
references' {{ss_ref_distance_bits}}. The store's net was not measured: no committed file holds a store in file order.

**Segment size.** The comparison ran {{seg1_records}}-record segments beside the default
{{seg_records}}. At the default each stock's run is {{seg_run_ratio}} times as long: Q2 touches
{{cmpL_ts_q2_segments}} segments instead of {{cmpL_seg1_q2_segments}} and takes
{{cmpL_ts_q2_warm_med_ms}} warm against {{cmpL_seg1_q2_warm_med_ms}}, and the store takes
{{ss_stored_bytes}} bytes against {{cmpL_seg1_apparent_bytes}}. But a window across every stock
decodes its segment's whole permutation; Q4's {{cmpL_q4_rows}} rows decode
{{cmpL_ts_q4_values}} values over every column read at the default against {{cmpL_seg1_q4_values}}, so Q4 takes {{cmpL_ts_q4_warm_med_ms}} ms
against {{cmpL_seg1_q4_warm_med_ms}} {{seg1_q4_flag}} and Q1 {{cmpL_ts_q1_warm_med_ms}} against
{{cmpL_seg1_q1_warm_med_ms}}: on the Ryzen the default loses both to the smaller segments. I picked the
default by a rule written before any layout was timed: each layout small enough on disk scores
a point on each of Q1 to Q5, warm and cold, on the M4, where it is within a few percent of the
quickest, and the most points win. I did not pick again on the Ryzen.

## Codecs, and whether Gorilla lost

I built Gorilla, the codec Facebook published for time series: delta-of-delta for timestamps, its published
bit buckets widened and tuned on this feed in file order, and XOR of successive doubles for values. It {{verdict:gorilla_bits}} to plain integer codecs in size on
every column but the near-empty `mwcb_level`, where, with {{ce_mwcb_values}} values a day, it takes
{{ce_mwcb_gorilla_bytes}} bytes against {{ce_mwcb_best_bytes}} ([codec evaluation]({{path:ce}})).

| Column and order | Gorilla, bits per value | Gorilla over the best integer codec |
|---|---|---|
| Timestamps, file order | {{ce_ts_gorilla_bits}} | {{ce_ts_gorilla_over_best}}x |
| Timestamps, per stock*, file-order buckets** | {{ce_tspl_gorilla_bits}} | {{ce_tspl_gorilla_over_best}}x |
| Add prices, file order, dollar doubles | {{ce_price_xor_dollars_bits}} | {{cr5_add_file_dollars}} |
| Add prices, file order, integer-valued doubles | {{ce_price_xor_integer_bits}} | {{cr5_add_file_best}} |
| Add prices, per stock*, integer-valued doubles | {{ce_price_pl_xor_integer_bits}} | {{cr5_add_pl_best}} |

\* Without the permutation's cost.

\*\* Buckets tuned per stock would take about {{cn_tspl_gorilla_best_widths_bits}} bits, {{cn_tspl_gorilla_best_widths_x}}x,
by arithmetic on the [census]({{path:cn}}); not built.

A price with cents has a finite binary form only at .00, .25, .50 or .75, so successive dollar doubles XOR to many
significant bits; an integer-valued double avoids that. In decode time Gorilla
takes {{cdM_ds6_ts}} as long as the store's codecs on timestamps on the M4 and {{cdM_ds6_price}} on
prices, and {{cdL_ds7_ts}} and {{cdL_ds7_price}} on the Ryzen; why the timestamp ratio differs
between the hosts was not measured.

**What the writer chooses.** Each column has a fixed codec family: PFOR (plain, delta, head delta,
scaled), a dictionary, run-length, raw bytes, or ranked PFOR, and zstd over a piece where it saves
bytes. zstd still shrinks {{ss_add_price_zstd_blocks}} of {{ss_add_price_blocks}} PFOR-coded price
pieces, so PFOR leaves redundancy beyond a block-local code's reach.

## Decode: kernels and SIMD

**The vector layout.** A full PFOR vector is {{code:vector_values}} values at a bit width in
{{code:lanes}} lanes of {{code:lane_word_bits}}-bit words, value i in lane i mod {{code:lanes}}, so
a row unpacks from {{code:lanes}} consecutive words with a shift. Deltas
stay in value order, so the inverse delta is a prefix sum across each row's lanes.

**Which kernels the store calls.** On every instruction set the decoder calls the interleaved and
linear unpacks, the frame-of-reference add and the two-pass delta. On AVX2 it also fuses unpack,
base and prefix sum for a full delta vector with no exceptions; on NEON and scalar that fused
kernel is benchmarked, never called, like the narrow fused unpack, Stream VByte and the
delta-of-delta reconstruct everywhere.

**What SIMD bought.** On the M4, NEON over scalar, medians over widths: linear unpack
{{skM_linear_speedup}}x, two-pass delta {{skM_two_pass_speedup}}x, fused delta
{{skM_fused_speedup}}x and interleaved unpack {{skM_unpack_speedup}}x
([M4 kernels]({{path:skM}})). AVX2 over scalar: linear unpack {{skL_linear_speedup}}x, interleaved unpack
{{skL_unpack_speedup}}x, two-pass delta {{skL_two_pass_speedup}}x {{skL_two_pass_flag}} and fused {{skL_fused_speedup}}x {{skL_fused_flag}} on the Ryzen.

**What SIMD changes end to end.** The same binary at AVX2 on the Ryzen, against itself capped to scalar,
changes warm engine medians by {{d3_simd_q1_pct}}%, {{d3_simd_q2_pct}}%, {{d3_simd_q3_pct}}%,
{{d3_simd_q4_pct}}% and {{d3_simd_q5_pct}}% on Q1 to Q5, negative being time saved. A
query's own runs range {{cmpL_ts_warm_spread_min}}% to {{cmpL_ts_warm_spread_max}}% of their
median, so SIMD's effect is inside or near that spread
([counters run]({{path:d3}}) {{mark:diag-counters}}). SIMD cost {{simd_src_lines}} lines of kernels and dispatch, {{simd_src_share}}% of the
{{src_include_lines}} source lines.

**The store's price column.** Per piece, the reader inflates any zstd frame, allocates, decodes
PFOR with scale and patches, range-checks every value and appends. On the Ryzen those steps take
{{d4_zstd_pct}}%, {{d4_pfor_unpack_pct}}% (unpack), {{d4_pfor_decode_pct}}% (PFOR decode),
{{d4_range_append_pct}}% (range check and append) and {{d4_alloc_copy_pct}}% (allocation and copy;
copies resolved only to the C library, {{d4_libc_pct}}%, are not counted there) of
the decode's user cycles ([price-decode profile]({{path:d4}}) {{note:diag-price}}). The rest: {{d4_unresolved_pct}}% at
unresolved addresses, {{d4_unmatched_pct}}% in ungrouped functions ({{d4_read_patches_pct}}% `read_patches`) and
{{d4_codec_driver_pct}}% in the codec's column driver.

## Branch prediction and instruction counts

On the Ryzen, in user mode, Gorilla takes on the whole price column {{cdL_gorilla_xor_cycles}} cycles, {{cdL_gorilla_xor_instr}}
instructions and {{cdL_gorilla_xor_bm}} mispredicts per price, the store's price column
{{cdL_store_price_cycles}}, {{cdL_store_price_instr}} and {{cdL_store_price_bm}} at
{{cdL_store_price_ipc}} IPC. Over prices and timestamps, Gorilla's mispredicts are
{{ctr_bm_ratio_min}} to {{ctr_bm_ratio_max}} times the store's codecs' and its instructions
{{ctr_instr_ratio_min}} to {{ctr_instr_ratio_max}} times
([Ryzen column decodes]({{path:cdL}})).

## Memory

On the M4, in a run of tick-store alone, the writer's peak resident set, which counts the mapped
source file, is {{cmpM_seg4_rss_mb}} MB at segments of {{rtM_segment_records}} records and {{cmpM_seg1_rss_mb}} MB at
{{cmpM_seg1_records}}; in the round trip's write, at the first, the memory it owns
peaks at {{rtM_ingest_footprint_mb}} MB. On the Ryzen the query process, `tick_query`, peaks at
{{cmpL_tick_query_vmhwm_mb}} MB resident, mapped store pages included. QuestDB's day store, {{cmpL_questdb_B_alloc_gb}} GB, is larger than
the Ryzen's {{cap_mem_gib}} GiB of memory, so warm queries run a single system at a time.

## Writes and queries against three systems

**Writes.** In seconds, total; engine-only:

| Day write | tick-store | Parquet | ArcticDB | QuestDB |
|---|---|---|---|---|
| Without a flush | {{cmpL_ts_A_total_s}}; {{cmpL_ts_A_engine_s}} {{wr_ts_A_flag}} | {{cmpL_parquet_A_total_s}}; {{cmpL_parquet_A_engine_s}} {{wr_parquet_A_flag}} | {{cmpL_arctic_A_total_s}}; {{cmpL_arctic_A_engine_s}} {{wr_arctic_A_flag}} | {{cmpL_questdb_A_total_s}}; {{cmpL_questdb_A_engine_s}} {{wr_questdb_A_flag}} |
| With a flush | {{cmpL_ts_B_total_s}}; {{cmpL_ts_B_engine_s}} {{wr_ts_B_flag}} | {{cmpL_parquet_B_total_s}}; {{cmpL_parquet_B_engine_s}} {{wr_parquet_B_flag}} | {{cmpL_arctic_B_total_s}}; {{cmpL_arctic_B_engine_s}} {{wr_arctic_B_flag}} ({{pin:compare-replaced}} {{rpL_arctic_B_total_s}}; {{rpL_arctic_B_engine_s}}) | {{cmpL_questdb_B_total_s}}; {{cmpL_questdb_B_engine_s}} {{wr_questdb_B_flag}} |

The harness's reading and converting of the input takes {{cmpL_others_read_share_min}}% to
{{cmpL_others_read_share_max}}% of the others' unflushed totals; tick-store parses its ITCH file inside its engine clock.
Inputs are not alike; QuestDB's flushed write is {{verdict:questdb_B_like_for_like}} either: its flush proof on the day did not pass. With a single run
of each write, tick-store's totals with and without a flush are not resolved apart.

**Where the writer's time goes.** tick-store's engine-only time is its writer's own work:
{{d3_write_cycles_per_msg}} cycles and {{d3_write_instr_per_msg}} instructions a message at
{{d3_write_ipc}} IPC {{note:diag-counters}}. Of its user cycles, PFOR encoding takes
{{d1_pfor_encode_pct}}%, assembling segments {{d1_segment_assembly_pct}}%, the book state, each
open order's stock and price kept to code the messages that name it, {{d1_book_state_pct}}%,
dictionary encoding {{d1_dict_encode_pct}}%, sorting {{d1_sort_pct}}%, parsing {{d1_parse_pct}}%
and zstd {{d1_zstd_pct}}% ([writer profile]({{path:d1}}) {{note:diag-writer}}). If the others' engine-only clocks hold disk reads, they
overstate their engines' work.

**Queries.** ArcticDB with a table per stock takes {{cmpL_arcps_q1_warm_med_s}} s {{arcps_q1_flag}} on Q1. Q5 decodes {{cmpL_ts_q5_values}} values at
{{q5_ns_per_value}} ns each; of its sampled cycles, dictionary decoding takes {{d2_q5_dict_pct}}%,
the C library {{d2_q5_libc_pct}}% and the unpack kernels {{d2_q5_unpack_pct}}%
([query profile]({{path:d2}}) {{note:diag-query}}).

## Tried and not kept, and not done

I tried and did not keep Gorilla; delta-of-delta timestamps; references in file order or as
distances in the day's orders; {{seg1_records}}-record segments; NEON's fused delta; and Stream VByte. Not built: a stored
per-stock minute aggregate (Q3), a sum over dictionary counts that would skip Q5's decode, a time
index inside a run that would let Q1 and Q4 skip the permutation, and a second writer thread.

A store is a single day's file, published by rename, so a crash leaves the old file
or none ([format.md](docs/format.md)); it takes no appends and no live feed.

## Targets that held

On both days the store gives every message back bit-exact ({{verdict:g1}}), a flipped bit is caught
in a data block and the footer ({{verdict:g2}}), Gorilla is built and exact on the whole day
({{verdict:g4}}), and the store takes the least disk of the systems compared, each in its smallest setup ({{verdict:cr2}}).

## Missed targets

On the Ryzen unless the M4 is named, units as the bar's; "x" is how many times off the bar.
[BENCHMARKS.md](BENCHMARKS.md) classes nearly every bar as context, from other hardware or
workloads, proving nothing about this store. Nasdaq's peak rate is
a direct bar, and the rows against the other systems are relative. A "swap-in" mark
names systems timed while the host swapped memory.

| Asked | Bar (source) | Measured | Gap | Verdict | Why |
|---|---|---|---|---|---|
| Timestamps, store as built | {{bar:cr3}} (KX case study, NYSE quotes) | {{ss_ts_bits}}; per stock, codec alone, {{ce_tspl_best_bits}} | {{gap_cr3_store}}; {{gap_cr3_pl}} bits | {{verdict:cr3}} | File order: {{ce_ts_best_bits}} |
| Add prices, file order | {{bar:cr4}} (ALP paper, stock doubles) | {{ce_add_price_best_bits}} | {{gap_cr4_file}} bits | {{verdict:cr4}} | Per stock {{verdict:cr4_pl}} |
| Gorilla's bits over the integer codec's, file order | {{bar:cr5}} (2025 paper, Indian stocks) | add, replace, execution and trade prices, best Gorilla: {{cr5_best_file_missed_min}}x to {{cr5_best_file_missed_max}}x | {{gap_cr5_least}} to {{gap_cr5_worst}} | {{verdict:cr5}} | Cause unmeasured |
| References, store as built | {{bar:cr6}} (KX case study) | new orders' own references {{ss_creation_ref_bits}}; imports {{ss_import_ref_bits}} | {{gap_cr6_creation}}; {{gap_cr6_import}} bits | {{verdict:cr6}} | New orders: {{ce_creation_ref_bits}} in file order; imports are full references |
| Shares | {{bar:cr7}} (KX case study) | executions, trades, imbalances {{ce_shares_missed_min_bits}} to {{ce_shares_missed_max_bits}}; store, adds {{ss_add_shares_bits}}, reductions {{ss_reduce_shares_bits}} | {{gap_cr7_min}} to {{gap_cr7_max}} bits | {{verdict:cr7}} | Cause unmeasured |
| Gorilla decode, M4 | {{bar:ds1}} (mailing-list post, smooth synthetic values) | {{cdM_ds1_ns}} | {{gap_ds1_x}}x | {{verdict:ds1}} | Cause unmeasured |
| Gorilla decode in L1 | {{bar:ds2}} (ALP paper, Intel Ice Lake) | {{cdL_gorilla_l1_cycles}} | {{gap_ds2_x}}x | {{verdict:ds2}} | {{cdL_gorilla_l1_instr}} instructions a value |
| Delta decode, M4 | {{bar:ds3}} (FastLanes, Apple M1) | {{skM_two_pass_gvps}} | {{gap_ds3_pct}}% | {{verdict:ds3}} | {{skM_two_pass_widths_reaching}} of {{skM_two_pass_widths}} widths reach it |
| Delta decode | {{bar:ds4}} (FastLanes, Zen 3 server) | {{skL_fused_cycles}} | {{gap_ds4_x}}x | {{verdict:ds4}} | {{skL_fused_instr}} instructions a value |
| Price-column decode | {{bar:ds5}} (ALP, an AMD EPYC 9554 core) | {{cdL_ds5_mbps}}; M4 {{cdM_ds5_mbps}} | {{gap_ds5_linux_x}}x; {{gap_ds5_mac_pct}}% | {{verdict:ds5_linux}}; M4 {{verdict:ds5_mac}} | Steps under Decode |
| Store against Gorilla decode, prices, M4 | {{bar:ds6}} (third-party benchmark, Apple M2 Max) | {{cdM_ds6_price}} | {{gap_ds6_price}}x | {{verdict:ds6}} | Steps under Decode |
| Single-thread ingest | {{bar:wt1}} (QuestDB vendor figure, 32 workers) | {{cmpL_ts_A_rate_m}}; M4 {{cmpM_ts_A_rate_m}} | {{gap_wt1_linux_x}}x; {{gap_wt1_mac_x}}x | {{verdict:wt1_linux}}; M4 {{verdict:wt1_mac}} | A single thread; writer under Writes |
| Ingest above Nasdaq's peak rate | {{bar:wt2}} (Nasdaq bandwidth report) | unflushed {{cmpL_ts_A_msg_rate_m}}; flushed {{cmpL_ts_B_rate_m}} | {{gap_wt2_linux_x}}x; {{gap_wt2_B_x}}x | {{verdict:wt2_linux}} | Writer under Writes |
| Q2 warm median | {{bar:ql1}} (DuckDB on a small Parquet store, preprint) | {{cmpL_ts_q2_warm_med_ms}}; M4 {{cmpM_ts_q2_warm_med_ms}} | {{gap_ql1_linux_x}}x; {{gap_ql1_mac_ms}} ms | {{verdict:ql1_linux}}; M4 {{verdict:ql1_mac}} | {{q2_ns_per_row}} ns a row |
| Q3 warm median | {{bar:ql2}} (QuestDB vendor benchmark) | {{cmpL_ts_q3_warm_med_ms}}; M4 {{cmpM_ts_q3_warm_med_ms}} | {{gap_ql2_linux_x}}x; {{gap_ql2_mac_x}}x | {{verdict:ql2_linux}}; M4 {{verdict:ql2_mac}} | No stored aggregate |
| Q4 cold mean | {{bar:ql3}} (TimescaleDB, order-book preprint) | {{cmpL_ts_q4_cold_mean_ms}}; M4 {{cmpM_ts_q4_cold_mean_ms}} | {{gap_ql3_linux_x}}x; {{gap_ql3_mac_x}}x | {{verdict:ql3_linux}}; M4 {{verdict:ql3_mac}} | {{cmpL_ts_q4_cold_device_mb}} MB read cold |
| Lowest median and p99 of the fixed setups, each query | same machine | warm medians in the table at a glance | {{gap_ql4_q1_x}}x on Q1; {{gap_ql4_q4_x}}x on Q4; {{gap_ql4_q5_x}}x on Q5 | {{verdict:ql4_linux}} | Q1 to Q5 under Queries |

Writes against each other system, on both clocks, without a flush:
{{verdict:wt3_linux}}.

With a flush: {{verdict:wt4_linux}}. The [targets table](RESULTS.md#targets) gives both runs'
figures; the cause of ArcticDB's move between them was not measured and is not known.

## Not judged

With no published figure, or no comparison day on the M4: the store's decode speed-up over
Gorilla on the Ryzen ({{verdict:ds7_linux}}); delta-of-delta decode with bit parsing on the M4 ({{verdict:ds9_mac}}) and on the
Ryzen ({{verdict:ds9_linux}}); writes ({{verdict:wt3_mac}}) and queries ({{verdict:ql4_mac}}) against the other systems on the M4.

## Fuzzing and checks

Every parser and decoder ran {{code:fuzz_required_minutes}} minutes of fuzzing under
AddressSanitizer and UndefinedBehaviorSanitizer: {{g3_mac_clean}} of
{{g3_mac_targets}} targets ran clean on the M4 and {{g3_linux_clean}} of {{g3_linux_targets}} on the
Ryzen, the shortest run {{g3_shortest_s}} s ([fuzz results]({{path:fuzz}})). The fuzzing target is
{{verdict:g3}}.

The bound-seed gate checks fixed inputs, pass or fail. A login or a backup can take
executions from a fuzzing run, not hide a finding: the
[runs by target](RESULTS.md#g-3-runs-by-target) give each target's executions.

The README gives the checks and faults; the record covers {{proofs_covered}} of
{{proofs_listed}}, {{proofs_narrowed}} by running only part of a step.

## Limits

Performance comes from a pinned day on a single host, the Ryzen, whose {{cap_mem_gib}} GiB of memory
is smaller than the other systems' {{cmpL_others_input_gb}} GB of input, with each day write run
{{cmpL_write_reps}} time. A fair protocol would give every system its input resident before its
clock, or none, and repeat every write. The disturbance records hold {{disturbance:timed}} entries
inside the campaign's timed phases and {{disturbance:timed_fuzz}} inside the fuzz run's, an event
entered for each phase it fell in. The host's own scheduled jobs ran through every timed window
on the Ryzen and were not stopped: backups every 15 minutes and about hourly, a health collector and
watchers every 5, sync jobs every 10, and daily maintenance;
only the runs the logs place inside a phase are listed. Not measured: the cycles a mispredict
costs and any memory-level counter.
