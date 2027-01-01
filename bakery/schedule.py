"""R2: the Friday clock table. Pure functions; every duration is data."""
from datetime import date, timedelta

# stage: (label, default minutes, known). known=False: the requirements do not state
# this value; it is a developer placeholder chosen so the stated clock times line up.
STAGES = {
    "mix1": ("Mix 1, per batch", 15, True),
    "wait_mix2": ("Wait before mix 2", 0, False),
    "mix2": ("Mix 2, per batch", 15, False),
    "wait_inclusion": ("Wait before inclusions", 40, False),
    "inclusion_fold": ("Inclusions, per batch", 10, True),
    "wait_step4": ("Wait before step 4", 30, False),
    "fold": ("Stretch-and-fold, per batch", 5, False),
    "coil_fold": ("Coil fold (country), per batch", 5, False),
    "wait_step5": ("Wait before step 5", 30, False),
    "wait_lamination": ("Wait before lamination", 25, False),
    "lamination": ("Lamination, per batch", 10, False),
    "wait_preshape": ("Wait before first preshape", 0, False),
    "preshape": ("Preshape, per batch", 15, True),
    "rest": ("Rest, preshape to final shape", 20, True),
    "shape": ("Final shape to fridge, per batch", 15, True),
}
DEFAULTS = {k: v[1] for k, v in STAGES.items()}
LATEST = 26 * 60 + 30  # 02:30 Saturday, in minutes from Friday 00:00


def build(batches, d, mix_start="18:00"):
    """batches: {batch_no: style}; d: {stage: minutes}. Returns rows in time order.

    One pair of hands, so no two rows overlap. Empty batch slots still take their
    time: a smaller bake keeps the same dough times instead of fermenting less.
    Preshape and shape run in pairs (1-2, then 3-4), the arrangement that gives the
    required batch 4 times without two jobs at once.
    """
    h, m = map(int, mix_start.split(":"))
    t = h * 60 + m
    rows = []

    def add(no, step, action, stage):
        nonlocal t
        if no in batches:
            rows.append({"batch": no, "style": batches[no], "step": step, "action": action,
                         "start": t, "end": t + d[stage], "known": STAGES[stage][2]})
        t += d[stage]

    def block(step, action, stage, wait=None):
        nonlocal t
        t += d[wait] if wait else 0
        for no in range(1, 5):
            coil = stage == "fold" and batches.get(no) == "country"
            add(no, step, "Coil fold" if coil else action, "coil_fold" if coil else stage)

    block(1, "Mix 1", "mix1")
    block(2, "Mix 2", "mix2", "wait_mix2")
    block(3, "Inclusions", "inclusion_fold", "wait_inclusion")
    block(4, "Stretch-and-fold", "fold", "wait_step4")
    block(5, "Stretch-and-fold", "fold", "wait_step5")
    block(6, "Lamination", "lamination", "wait_lamination")
    t += d["wait_preshape"]
    for pair in ((1, 2), (3, 4)):
        ready = {}
        for no in pair:
            add(no, 7, "Preshape", "preshape")
            ready[no] = t + d["rest"]
        for no in pair:
            t = max(t, ready[no])
            add(no, 8, "Final shape, then fridge", "shape")
    return rows


def project(rows, done):
    """When each remaining step should happen. rows: from build(); done: {(batch, step): finished minute}.

    A container keeps its planned wait, counted from when its last step really finished. One pair of
    hands: if two steps fall due together, the one due first goes first and the other follows it.
    A step that was skipped over (a later one is done) gets no time. Returns {(batch, step): (start, end)}.
    """
    left, ready = {}, {}
    for no in {r["batch"] for r in rows}:
        mine = sorted((r for r in rows if r["batch"] == no), key=lambda r: r["step"])
        last = max((i for i, r in enumerate(mine) if (no, r["step"]) in done), default=None)
        todo = mine if last is None else mine[last + 1:]
        if todo:
            left[no] = todo
            ready[no] = todo[0]["start"] if last is None else (
                done[no, mine[last]["step"]] + todo[0]["start"] - mine[last]["end"])
    hands = max(done.values(), default=min((r["start"] for r in rows), default=0))
    out = {}
    while left:
        no = min(left, key=lambda n: (ready[n], left[n][0]["start"]))
        r = left[no].pop(0)
        start = max(ready[no], hands)
        hands = start + r["end"] - r["start"]
        out[no, r["step"]] = (start, hands)
        if left[no]:
            ready[no] = hands + left[no][0]["start"] - r["end"]
        else:
            del left[no]
    return out


def finish(rows):
    return max((r["end"] for r in rows), default=None)


def clock(minutes):
    return f"{minutes // 60 % 24:02d}:{minutes % 60:02d}"


def plain_text(rows, bake_date, names):
    fri = date.fromisoformat(bake_date) - timedelta(days=1)
    out = [f"FRIDAY SCHEDULE  {fri:%a %Y-%m-%d} into Saturday", ""]
    for r in rows:
        out.append(f"{' ' if r['known'] else '~'}{clock(r['start'])}-{clock(r['end'])}  B{r['batch']}  "
                   f"{names[r['style']]:<13} {r['step']}. {r['action']}")
    end = finish(rows)
    out += ["", f"Last dough in fridge {clock(end)}"]
    if end > LATEST:
        out.append("WARNING: finishes after 02:30")
    if any(not r["known"] for r in rows):
        out.append("~ uses a placeholder duration; check it against your process")
    return "\n".join(out)
