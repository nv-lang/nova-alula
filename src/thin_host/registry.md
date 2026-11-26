# Host registry

registry_version: 2
alula_version: 0.33
language: en

## Types

```alula
type ExecResult { code int, stdout str }
```

## Tools

```alula
read_file(path str) volatile -> str
write_file(path str, content str) acting -> nothing
move_file(from str, to str) acting -> nothing
delete_file(path str) acting -> nothing
file_exists(path str) volatile -> bool
list_dir(path str) volatile -> []str
start_process(command str, dir str, log_path str) acting -> int>=1
stop_process(pid int>=1) acting -> nothing
process_running(pid int>=1) volatile -> bool
run_command(command str, dir str) acting -> ExecResult
acquire_lock(path str, token str) acting -> bool
parse_agent(instruction str, input str) volatile -> str
sha256(text str) -> str
```

## Tool metadata

| name | reads | writes |
|---|---|---|
| read_file | — | — |
| write_file | — | objects: the file |
| move_file | — | objects: the moved file |
| delete_file | — | objects: the deleted file |
| file_exists | objects: the file | — |
| list_dir | objects: the folder | — |
| start_process | — | objects: the process and its log |
| stop_process | — | objects: the process |
| process_running | objects: the process | — |
| run_command | — | — |
| acquire_lock | — | objects: the lock |
| parse_agent | service: the cheap agent | — |
| sha256 | — | — |
