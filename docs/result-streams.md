# Durable results for executor bindings

Text records retain the original layout. The kinds `applied`, `refused`
and `lost` carry one word or the reserved word `file` for a strict UTF-8
answer file. Binary records use separate versioned kinds in both `done`
and `resolved`. There is no guessing from the contents of a text answer.

| Kind | Result cell | File roles |
| --- | --- | --- |
| http1 | status:stored:total:sha256 | body-http |
| exit1 | exit-code:stored:total:sha256:stored:total:sha256 | stdout then stderr |

The counts are decimal byte lengths. The lowercase SHA-256 covers the
stored bytes, including an empty stream. A total greater than the stored
length indicates truncation. Status 401 is a response. Loss of the reply
still uses the admission protocol and does not authorize another send.

Each role is a separate file named `<instance>.<id>.<role>.v1` under the
instance owner. The provider bounds the capture before settlement. Write
and sync every capture before appending its reference. Recovery validates
the syntax of all records and verifies the selected files before returning
bytes. Missing data, a link, a length mismatch or a bad digest is an error.
Orphaned files without a confirmed record cannot settle an operation.

The files and journal share a trusted local owner. This check detects
accidental corruption. The journal itself is not authenticated by these
digests. The legacy CI probe handles text only and stops on a binary result.
