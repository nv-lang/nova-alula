# Machine: Pin

- machine: Pin
- revision: 1
- alula_version: 0.38
- language: en

## Types

```alula
Decision enum Match | Different | Malformed
```

## Input

| name | type | note |
|---|---|---|
| expected | str | From the protected release record |
| observed | str | Computed over the delivered bytes |

## States

- Initial state: Compare

### Compare — fork

| Condition | Actions | To |
|---|---|---|
| !is_lower_hex(input.expected, 64) | | Invalid |
| !is_lower_hex(input.observed, 64) | | Invalid |
| input.expected == input.observed | | Equal |
| else | | Changed |

### Invalid — end

### Equal — end

### Changed — end

## Output

- Result: Decision

| end | when | response |
|---|---|---|
| Invalid | true | Response(Decision.Malformed) |
| Equal | true | Response(Decision.Match) |
| Changed | true | Response(Decision.Different) |
