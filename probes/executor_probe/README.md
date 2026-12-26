# The standard executor on the machine of the CI poll: the proof on real processes

[Design](../../docs/alula-036.md) · [Проект](../../docs/alula-036.ru.md)

From the repository root with the SDK of Oracle 0.1.19 on `PATH` (the output path is absolute: `nova build` writes it as given):

    (cd probes/executor_probe && nova build main.nv -o "$PWD/../../target/executor_probe")
    bash probes/executor_probe/proof.sh target/executor_probe      # bash: the proof uses process substitutions

The program is the executor of the design on one machine — [the CI poll](../standard-executor/poll.alula.md), kept on 0.35 as the check of compatibility. One run is `run <dir> <machine.md> <registry.md> <input.json> [token]`:

1. the lock of the instance is taken for the whole run (`src/durable/lock.nv`);
2. the machine is translated and loaded, the engine starts over the files of the instance or resumes from them (`src/durable/engine_disk.nv`);
3. the engine commits every step (journal, snapshot, then the sends). The send is made inside `Link.send`, under the admission, and the engine marks the request `request_sent` when it returns — the order of rule 13 (commit, send, mark) holds for the real call;
4. every request is performed once under the admission of the owner (`admit_as_owner` of `src/durable/admit.nv`): the provider is called, the result is recorded, the answer is fed. The walk over the open requests at a resume is for recovery only: the engine does not send again what it marked, and the answer may not have been fed;
5. an unknown outcome — admitted or lost without a recorded result — stops the run; nothing more goes out of it. It goes on only through the lookup of the provider by the key of the intention, and the lookup's answer is first a line of the admission journal — `resolved <id> <kind> <answer> <evidence>` — and only then the answer fed. A lookup that holds nothing repeats nothing.

The provider `timer` is the real one — another process: the same program as `alarm <dir> <id> <due> <generation>`. Under the admission the executor writes the term into the admission journal — `due <id> <unix-ms> <generation>`, once, between `admit` and `done` (`OwnerPermit.arm`, `due_of` of `src/durable/admit.nv`) — starts the alarm and waits for it. The alarm answers at the due moment by the file `<dir>/timer-fire-<id>` holding the generation (the pid of the executor that armed the wait and the moment of the term: one generation for one arming, the same on every resume; the pair is not unique by itself — two timers of one executor are told apart by the id and the folder, never by the generation alone). So:

- after a restart the term is the same one: the wait is not counted anew, and the resume finds the id unknown and looks it up by the term;
- a fire of another generation is a stale event of the intention: it is not the answer before the term and not after it (checked apart from the clock); with no fire, the term that passed is the evidence by itself;
- the alarm outlives an executor killed with 9 (it is a child waited for while the executor lives; the SDK has no detached child, D492), and writes its fire later, to the disk;
- a cancelled wait is a resolution by refusal (`cancel <dir> <id>` → `resolved <id> refused cancelled due=cancelled`): nothing is written for the id after it, and its late answer is the answer of nothing.

The provider `ci` has two forms, chosen by the configuration of the instance:

- **files** (no `<dir>/executor.toml`): the n-th line of `<dir>/ci-answers` answers the n-th call, and the calls are counted in `<dir>/ci-calls`.
- **HTTP** (the table `[ci]` of `<dir>/executor.toml`: `origin`, `route` with `{revision}`, `status_route` with `{call}`, `token_file`): one GET to the route of one allowed origin, the secret of the file in the header of authorization (the client of `probes/http_probe`: the origin is in the allow-list, redirects are not followed, the body is bounded, the exchange is bounded in time). A status that is not 2xx is a refusal `status=<code>`; no status is a loss (`closed`, `timeout`, `connect`...). The secret is read from its file at every call and goes to the server only. A configuration that names a file of the secret and no file is there is a withdrawn right: nothing is asked of the provider, neither the call nor the lookup; the call is recorded as the refusal `right-withdrawn`.

Before a call the ci provider records the KEY of the request under the id of the intention — `<dir>/ci-call-<id>`: the number of the call for the provider of files; over HTTP the stable key, the identifier of the instance and the id (`<instance>-<id>`). The identifier of the instance is made once, `<dir>/inst.id`, written whole and read back; it is never made by a resume. A new poll is a new intention, so a new key even for the same revision; two instances may both have a `ci-1`. `<dir>/ci-calls` is a measurement of the stand alone. Over HTTP the lookup is one GET to `status_route` under the same key — after the key on the disk is checked against the identifier of the instance already there and the id; another's key stops the resume before anything is asked. Only a status that is an answer (a 2xx with a body) closes the unknown: a 404, a 401 or 403, any other status, an empty body, a lost reply — the lookup failed, and that is not a refusal of the request; its status is the evidence of the resolution.

| Case | What is shown |
|---|---|
| 1 | a direct run: pending, the real timer, passed, `Done`; two calls of ci; every intention intended, admitted and recorded |
| 2 | killed after the result was recorded and before it was fed: the next run resumes, feeds the recorded answer and does not call the provider again |
| 3 | killed after the provider answered and before the record: unknown, nothing repeated; the lookup lets it go on without a second call |
| 4 | killed before the provider was called: unknown, nothing repeated; a lookup that holds nothing is no answer — the instance waits |
| 5 | a lost reply: recorded as lost, not repeated, reconciled by the lookup of that call |
| 6 | two executors: the second is refused by the lock while the first waits on the timer |
| 7 | the same on the timer: the lookup answers when the due moment on the disk has passed |
| 8 | the lookup is bound to the key of the intention: killed before ci was called for ci-2, the call made for ci-1 is not its answer — the instance waits |
| 9 | killed after ci answered ci-2 and before the record: the lookup by the key of ci-2 lets it go on, no third call |
| 10 | killed after the lookup answered and before the line of resolution: the next resume looks the provider up again and settles it, no second call |
| 11 | killed after the line of resolution and before the feeding: the next resume feeds the recorded resolution — no lookup, no call |
| 12 | the runs with the kills end as the direct run does: the same codes of the events of the engine in order and the same snapshot (the trace, the times and the numbers of the steps normalised — a resume is a step of its own), the same number of the real calls |

| 13 | the ci provider over HTTP: pending, the timer, passed, `Done`; two requests to the route of the revision, each answered by its status; the same end as with the files (case 12 compares so) |
| 14 | a 502 of the check is a refusal that names the status; the machine ends in its error state, the check was asked once |
| 15 | a connection closed without an answer is a loss, not a refusal: the run stops; the next one asks the status of that call by its number, writes the resolution with the status as its evidence, ends in `Done` — and the lost check is not asked again |
| 16 | the secret is sent to the server (`auth=yes` in its hits) and is in no file of the instance: not in the journal of the admission, of the engine, nor in the snapshot |
| 17 | an answer of several words over HTTP goes whole into the file of the answer (`done ci-1 applied file`): the journal holds one word and stays readable |
| 18 | the timer killed after the term was written and the alarm started: the alarm goes on, answers at the moment of the term with the generation of the wait; the resume looks the same term up, settles the wait by it (`resolved timer-1 applied elapsed due=<the moment>`), and the machine ends in `Done` |
| 19 | a fire of another generation put under the intention is not the answer of the wait — before the term and after it: the run stops, the journal decides nothing by it; the alarm's own fire settles it |
| 20 | the owner cancels an open wait: a resolution by refusal; the machine ends in its error state, and the late answer of the cancelled wait, and a second run after it, change nothing |
| 22a | the descriptor of the lock is not inherited by the alarm: with the alarm alive after the executor was killed, another process takes the instance at once, long before the term; the alarm still answers at its moment. (The lead's check of 9c24a91; the flags of the lock are not changed without a confirmation.) |
| 21 | two executors over two folders: two instances of one machine run at once, each over its own timer (two generations), its own journal and its own two calls of ci |
| 25 | the reconciliation over HTTP against the direct run (step 0). A deterministic stand-in binds the answer to the key of the request. The reply of the first check is lost; the resume asks the status under the same key and is answered what the check said. The allowed differences are named first and each checked apart (technical marks; one line of the resume; `lost` + `resolved` against `done`; one request of the status); everything else is compared. A key of another instance under the intention stops the resume itself before any request. The negative controls: a substituted key, a duplicated effect, a changed answer each make the comparison fall |
| 25b | a failure of the lookup is not a refusal of the request: a 503, 401, 403 or an empty answer of the status settles nothing — the journal keeps the loss alone; the status that answers settles the wait at last |
| 25c | a crash between the key and the counter: the key is on the disk, the counter is not, nothing was asked; the lookup finds the provider holding nothing and settles nothing — a lost count, never a lost key |
| 25d | two instances with one local id `ci-1`: two identifiers, two keys; the first instance looks its own key up, never the second's, and is answered what its own check said |
| 25e | the identity of the instance is not confirmed (its file cannot be written): the run says so and stops before anything is asked |
| 22 | killed after the admission of ci-2, before the call; the secret is withdrawn (its file is gone): the resume sends nothing — not the call, not the lookup — and the instance waits for a person |
| 23 | the secret is withdrawn while the machine waits on the timer: the next call is not asked, the refusal `right-withdrawn` is recorded, the machine ends in its error state |
| 24 | the executor is killed with the request on the way (the server holds its reply): the request reached the check, so the resume does not ask it again — it asks the status of that call and settles by it; the check was asked once |

The journal is compared exactly; the due moment and the generation (the clock and a pid) are written `AT` and `GEN` in the expectations.

The cases 13–17 need `python3`: the server is the stand-in of CI, `probes/http_probe/server.py`, started by the proof on a free port of `127.0.0.1`.

Not shown here: a real CI behind the HTTP provider (the server of the proof is a stand-in), and the other providers of `docs/executor-providers.md` — they are checked only by the table. Over HTTP the kills are the cases 22 and 24; the kills of the cases 2–11 are made around the provider of files.
