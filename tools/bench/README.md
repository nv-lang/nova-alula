# Measurements of the design of 0.36, section 5.2

`bench_dict.nv` is a program run by hand; the numbers below are its output on 2026-12-25 (Nova Oracle 0.1.19, a release build,
a host shared with other jobs, load 45–60: the smallest of 3–5 runs, a resolution of about a microsecond). They compare, they do
not time the product.

## The dict on `IndexMap`: not built

The plan asks to compare `IndexMap[DictKey, Value]` with `IndexMap[Value, Value]` before replacing the dict on `[]DictEntry`.
Neither compiles on the pinned toolchain: `imap_probe.nv` is a `HashMap[UserId, int]` with the key of the documentation of the
standard library (`type UserId { value u64 }`, `@equal`, `@hash`), and the compiler stops in the generated C of the standard map:

    error: unknown type name 'NovaValue_VecIter____Nova_Slot____Nova_UserId_p__nova_int_p'
    error: no member named 'idx' in 'struct Nova_Vec____Nova_Slot____Nova_UserId_p__nova_int_p'

The same for `IndexMap[K1, int]` with a key of one `int` field (the first probe of the benchmark, `/tmp/imap`); a key of a tuple `(str, int)` does not link (`undefined symbol:
Nova_str_method_hash`). Keys of primitives compile (`IndexMap[str, Value]` is used by `src/host/env.nv`). A dict key is any
value of the language (a text, a number, an enumeration, a tuple, a record), so the move waits for the toolchain.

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
the canonical order, and `IndexMap[str, Value]`. Nanoseconds for the whole operation:

| n | build, names in order | build, names against the order | build, map | read all, linear | read all, binary | read all, map | write one field (a copy of the array) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 3 | 8 144 | 8 045 | 11 751 | 10 232 | 9 066 | 8 789 | 8 142 |
| 10 | 28 401 | 30 086 | 34 252 | 24 530 | 24 628 | 24 590 | 25 832 |
| 30 | 81 175 | 83 017 | 82 904 | 275 471 | 98 475 | 252 114 | 265 181 |
| 100 | 933 056 | 2 377 563 | 1 378 544 | 1 029 857 | 1 059 149 | 1 045 998 | 1 101 735 |
| 1 000 | 18 616 744 | 33 582 605 | 4 169 786 | 4 644 732 | 3 449 863 | 3 377 459 | 3 577 335 |

- Up to 10 fields (the records of the kit and of the machines of a user) the three do not differ: one operation is 8–30 µs, and
  the reading of a field is worth as much as the copy of the record that holds it.
- The building of the array is quadratic in the number of fields (`put_field` looks for the name in what it built): 0.9 ms at
  100 fields, 18 ms at 1 000. The map builds 1 000 fields in 4 ms.
- The reading of a field by a linear or a binary search is the same up to 100 fields; the map and the binary search are a third
  faster at 1 000 only.
- A write of one field is the copy of the array (about 3.5 µs a field): the representation does not change it.

Conclusion: the fields stay on the sorted array `[]RecordField`; a record of 30 and more fields is not a case of the language
(a record is declared by a person in `## Types`), and the map would cost a conversion at every construction, comparison and JSON.
