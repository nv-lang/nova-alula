# Synthetic wide thread-log fixture for the reviewer double (Alula #200, pilot040).
# review_turn.py inserts this source in the pinned double before it is launched.
# Only the event structure comes from BB. Identifiers and texts are synthetic.

MODES = (
    'wide', 'wide-second-answer', 'wide-second-turn', 'wide-foreign-thread', 'wide-cancelled',
    'wide-late-input', 'wide-duplicate-seq', 'wide-foreign-turn', 'wide-wrong-request',
    'wide-reject', 'wide-mentions', 'wide-final-conflict', 'wide-late-cancel',
)

# Only event kinds, sequence positions and scope kinds from a real single-turn
# trace. No agent messages, user input, commands or identifiers are copied.
THREAD = "thr_r"
SHAPE = [
    (1, "client/turn/requested"), (2, "client/thread/start"),
    *((n, "system/thread-provisioning") for n in range(3, 9)),
    (9, "thread/identity"), (10, "thread/extensionState/updated"),
    (11, "thread/extensionState/updated"), (13, "provider.env-resolved"),
    (15, "turn/started"), (17, "turn/input/accepted"), (18, "thread/extensionState/updated"),
    (19, "item/started", "reasoning"), (20, "item/reasoning/textDelta"),
    (23, "item/completed", "reasoning"), (24, "item/started", "commandExecution"),
    (25, "item/completed", "commandExecution"), (26, "item/started", "fileRead"),
    (27, "item/completed", "fileRead"), (28, "item/started", "fileRead"),
    (31, "item/completed", "fileRead"), (32, "item/started", "reasoning"),
    (33, "item/reasoning/textDelta"), (97, "item/completed", "reasoning"),
    (98, "item/started", "commandExecution"), (99, "item/completed", "commandExecution"),
    (100, "item/started", "reasoning"), (101, "item/reasoning/textDelta"),
    (105, "item/completed", "reasoning"), (106, "item/started", "agentMessage"),
    (107, "item/agentMessage/delta"), (146, "thread/contextWindowUsage/updated"),
    (147, "item/completed", "planSteps"), (148, "thread/tokenUsage/updated"),
    (149, "item/completed", "agentMessage"), (150, "turn/completed"),
    (151, "thread/name/updated"),
]


def widen(obj, mode):
    if mode not in MODES:
        raise ValueError(mode)
    turn = obj[1]["scope"]["turnId"]
    core = {1: obj[0], 15: obj[1], 17: obj[2], 149: obj[3], 150: obj[4]}
    events = {}
    for seq, kind, *item in SHAPE:
        scope = dict(kind="turn", turnId=turn) if 15 <= seq <= 150 and seq != 18 else dict(kind="thread")
        data = dict(core[seq]["data"]) if seq in core else {}
        if item and seq not in core:
            data["item"] = dict(type=item[0])
        if seq == 1:
            data["input"] = [dict(data["input"][0], mentions=[])]
        if scope["kind"] == "turn":
            data["providerThreadId"] = "provider"
        events[seq] = dict(seq=seq, id=f"event-{seq}", createdAt=1000000+seq,
                           threadId=THREAD, scope=scope, type=kind, data=data)
    if mode == "wide-second-answer":
        events[147]["data"]["item"] = dict(events[149]["data"]["item"])
    if mode == "wide-second-turn":
        events[151].update(type="turn/started", scope=dict(kind="turn", turnId="t-2"))
    if mode == "wide-foreign-thread":
        events[18]["threadId"] = "thr_other"
    if mode == "wide-cancelled":
        events[150]["data"]["status"] = "cancelled"
    if mode == "wide-late-input":
        events[17], events[149] = events[149], events[17]
        events[17]["seq"], events[149]["seq"] = 17, 149
    if mode == "wide-duplicate-seq":
        events[17]["seq"] = 15
    if mode == "wide-foreign-turn":
        events[27]["scope"]["turnId"] = "t-2"
    if mode == "wide-wrong-request":
        events[17]["data"]["clientRequestId"] = "other"
    if mode == "wide-mentions":
        events[1]["data"]["input"][0]["mentions"] = [{"id": "other"}]
    if mode == "wide-final-conflict":
        events[149]["data"]["item"] = dict(type="agentMessage", text="different")
    if mode == "wide-late-cancel":
        events[151].update(type="turn/cancelled", scope=dict(kind="turn", turnId=turn))
    assert len(events) == 40
    return list(events.values())
