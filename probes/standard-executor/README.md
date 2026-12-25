# CI and timer contract probe

[Design](../../docs/alula-036.md) · [Проект](../../docs/alula-036.ru.md)

From the repository root with a 0.35 CLI on PATH:

    alula check probes/standard-executor/poll.alula.md
    alula test probes/standard-executor

The runner uses the adjacent registry. No credentials, real timer or network access are required. The fixture supplies the service replies, including an explicit wake after a simulated restart. The input field interval_ms is a positive integer. The CI provider must scope its answer to the requested revision. The timer provider must deliver a successful answer only when due.

| Case | Expected observation |
|---|---|
| immediate | CI already passed, no open request remains |
| pass | pending, restart with timer-1, wake, read ci-2, pass |
| duplicate-wake | the second timer-1 answer leaves ci-2 open |
| still-pending | the second pending response ends in refusal |
| unknown-status | unrecognized status never approves the build |
| timer-failure | failure ends in refusal without a second read |

Проба проверяет переходы таблицы на поданных ответах. Она не запускает часы и сеть. Сценарий restart восстанавливает машину внутри испытателя. Устойчивое хранение, фактическое время срабатывания и отсутствие повторных внешних вызовов надо проверить отдельно.
