# Measurements of the design of 0.36, section 5.2

`bench_dict.nv` is a program run by hand; the numbers below are its output on 2026-12-25 (Nova Oracle 0.1.19, a release build,
a host shared with other jobs, load 45–60: the smallest of 3–5 runs, a resolution of about a microsecond). They compare, they do
not time the product.

The original figures and compiler results below describe the release baseline. See the [indexed candidate](../../docs/section-5.2-candidate.md) for the value-record key, current results, and snapshot write costs.

## The dict on `IndexMap`: not built

The plan asks to compare `IndexMap[DictKey, Value]` with `IndexMap[Value, Value]` before replacing the dict on `[]DictEntry`.
Neither compiles on the pinned toolchain. `sh tools/bench/map_probe.sh [nova]` builds the two reproductions for Nova, each in a
project of its own: `map_hash.nv` is a `HashMap[UserId, int]` with the key of the documentation of the standard library (`type UserId
{ value u64 }`, `@equal`, `@hash`), `map_index.nv` the same on `IndexMap`. Both stop in the generated C of the standard library:

    error: unknown type name 'NovaValue_VecIter____Nova_Slot____Nova_UserId_p__nova_int_p'
    error: no member named 'idx' in 'struct Nova_Vec____Nova_Slot____Nova_UserId_p__nova_int_p'

A key of a tuple `(str, int)` does not link (`undefined symbol: Nova_str_method_hash`). Keys of primitives compile (`IndexMap[str,
Value]` is used by `src/host/env.nv`). A dict key is any value of the language (a text, a number, an enumeration, a tuple, a record),
so the move waits for the toolchain and for the decision of the owner; no index of its own is introduced.

## The dict of today: `[]DictEntry` with a linear search

Text keys of one length, `make_dict`, `dict_get` for every key, and a write to every key as a snapshot does it
(a copy of the list, then the place of each key by a search). Nanoseconds for the whole operation:

| n | build | read all keys | write all keys |
|---:|---:|---:|---:|
| 10 | 2 433 | 1 969 | 7 721 |
| 100 | 77 227 | 74 153 | 135 525 |
| 1 000 | 6 589 052 | 6 104 054 | 9 482 924 |
| 10 000 | 1 020 790 075 | 1 183 336 969 | 1 278 902 151 |

The cost is quadratic: a dict of 10 000 keys takes a second to build and a second to read every key, a dict of 100 keys takes
77 µs. `MAX_ITEMS` (10 000) permits the large one; the machines of the kit have dicts of a few keys.

## The fields of a record

Three, 10, 30, 100 and 1 000 fields: the sorted array of today (`make_record`, `record_get`), the array with a binary search over
the canonical order, and `IndexMap[str, Value]`. Nanoseconds for the whole operation, measured on 46dc12e (before the change below):

| n | build, names in order | build, names against the order | build, map | read all, linear | read all, binary | read all, map | write one field (a copy of the array) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 3 | 8 144 | 8 045 | 11 751 | 10 232 | 9 066 | 8 789 | 8 142 |
| 10 | 28 401 | 30 086 | 34 252 | 24 530 | 24 628 | 24 590 | 25 832 |
| 30 | 81 175 | 83 017 | 82 904 | 275 471 | 98 475 | 252 114 | 265 181 |
| 100 | 933 056 | 2 377 563 | 1 378 544 | 1 029 857 | 1 059 149 | 1 045 998 | 1 101 735 |
| 1 000 | 18 616 744 | 33 582 605 | 4 169 786 | 4 644 732 | 3 449 863 | 3 377 459 | 3 577 335 |

- Up to 10 fields (the records of the kit and of the machines of a user) the three do not differ: one operation is 8–30 µs, and
  the reading of a field is worth as much as the copy of the record that holds it.
- The building of the array was quadratic in the number of fields (`put_field` looked for the name in what it built and bubbled
  every field to its place): 0.9 ms at 100 fields, 18 ms at 1 000, 34 ms when the names come against the order.
- The reading of a field by a linear or a binary search is the same up to 100 fields; the map and the binary search are a third
  faster at 1 000 only.
- A write of one field is the copy of the array (about 3.5 µs a field): the representation does not change it.

Conclusion: the fields stay on the sorted array `[]RecordField`; the repeated quadratic sorting is gone. `sorted_fields` takes the
fields that already stand in the canonical order (every record, case and tuple of the language) as they are, and sorts the others
by the stable merge sort of the standard library (`sort_by`; `sort_by_of` is an insertion sort, 30 ms on a thousand names against
the order). Measured after the change:

| n | build, names in order | build, names against the order |
|---:|---:|---:|
| 100 | 205 156 | 222 266 |
| 1 000 | 1 958 194 | 2 181 954 |

`sorted_entries` (the comparison of two dicts whatever their order of insertion) is sorted the same way.

## The pushes of one step

`bench-dict series-<tag> <n> <repeats>` runs one step of the machine `/tmp/series-<tag>-<n>.json` whose row is a loop of `n` turns
(`для и из 1..=n`): `push` adds to a list (`список.добавить(и)`), `assign` writes a number (`число = и`). Nanoseconds for the step,
the smallest of three:

| n | push, 46dc12e (a copy of the list and a check of the whole datum per push) | push now | assign |
|---:|---:|---:|---:|
| 1 000 | 6 534 280 | 8 583 000 | 9 739 000 |
| 10 000 | 370 432 462 | 79 538 000 | 80 454 000 |

Now the first push of a step into a list copies it once (the snapshot of the step and the earlier states keep what was); every next
push of the same step goes to the end of the list the datum holds, with a check of the one element: a series of 10 000 pushes costs
one copy of the empty list, before it cost 49 995 000 copies of elements. A push costs as much as a write of one number in the same
loop (the table: 79.5 ms against 80.4 ms at 10 000 turns). What grows there is the turn of the loop itself: its cost is the same for
a push, a write of a number and a write of a constant, and does not depend on the size of the data (1 000 turns of a loop over
9 001..10 000 cost the same 4.8 ms as over 1..1 000); it is the work of the run time per turn, not a copy of a list.
