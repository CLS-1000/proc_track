"""Verification gate. Exit 0 = the change is safe. Exit 1 = revert it.

    python scripts/check.py            # 2025R1, default thresholds
    python scripts/check.py 2025R1 100 30

Enforces the two invariants that make this project meaningful:

  1. COVERAGE must not regress. Every measure in the baseline session must
     still replay. A dropped measure means a rule you added is greedy and is
     swallowing a real transition out of a longer row.

  3. UNCLAIMED TEXT must not grow. A row that matches one rule but carries
     other words no rule claimed passes those words through silently (e.g.
     "Filed with Secretary of State without Governor's signature" matched only
     the filing). Until every leftover is claimed and replay can halt on
     them, the per-session count is a ceiling: lower it as rules claim text,
     never raise it.

  2. FALSE-ACCEPT must not regress. Adjacent-swap rejection must stay at or
     above the recorded floor. If coverage held but swap rejection fell, you
     widened the transition graph to paper over a mapping bug. Fix the rule
     instead of the graph.

  4. CHAMBER DELETION must be rejected, every time. For each measure that
     replays to an executive act (signed, signed with items struck, vetoed),
     delete one chamber's whole history but keep the rows where the Governor
     acts, and replay it. A record that still shows the law while one
     chamber's votes are gone must halt (F-08).

Both must pass. Either one alone is gameable: a validator that accepts
everything scores 100% coverage, and a validator that accepts nothing scores
100% rejection.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# recorded floors — raise these when you legitimately improve, never lower them
COVERAGE_FLOOR = 100.0      # percent of measures that must replay
SWAP_FLOOR = 14.0           # percent of adjacent-swapped histories rejected
SAMPLE = 400
# leftover text pieces across all replayed rows, per session (2026-10-18)
UNCLAIMED_CEILING = {"2019R1": 1216, "2021R1": 997, "2023R1": 1123, "2025R1": 1138}


DELETION_FLOOR = 100.0      # percent of chamber deletions that must be rejected


def _executive(row):
    """A row where the Governor acts: what a forger keeps to still show the law."""
    import replay_harness as h

    emits, _ = h.parse_row(row["ActionText"])
    return any(e.state in h.ENACTING for e in emits)


def chamber_deletions(by):
    """(deletions tried, deletions rejected) over every measure reaching an executive act."""
    import replay_harness as h

    tried = rejected = 0
    for mid, rows in by.items():
        item, halt, _ = h.replay(mid, rows)
        if halt or not any(entry[3] in h.ENACTING for entry in item.history):
            continue
        for chamber in h.CHAMBERS:
            kept = [r for r in rows if r["Chamber"] != chamber or _executive(r)]
            if len(kept) == len(rows) or not kept:
                continue
            tried += 1
            rejected += h.replay("x", kept)[1] is not None
    return tried, rejected


def main(session="2025R1"):
    import collections
    import random
    import replay_harness as h
    from scripts.bulk_replay import load

    _, by = load(session)

    completed, halts, unclaimed = 0, collections.Counter(), 0
    for mid, mrows in by.items():
        _item, halt, gaps = h.replay(mid, mrows)
        unclaimed += len(gaps)
        if halt:
            halts[halt.split("  [")[0]] += 1
        else:
            completed += 1
    coverage = 100 * completed / len(by)

    random.seed(7)
    cands = [(k, v) for k, v in by.items() if len(v) >= 8]
    sample = random.sample(cands, min(SAMPLE, len(cands)))
    real_rejected = swapped = 0
    for _k, v in sample:
        if h.replay("x", v)[1] is not None:
            real_rejected += 1
        i = random.randrange(len(v) - 1)
        q = v[:]
        q[i], q[i + 1] = q[i + 1], q[i]
        if h.replay("x", q)[1] is not None:
            swapped += 1
    swap_pct = 100 * swapped / len(sample)
    tried, deleted_rejected = chamber_deletions(by)
    deletion_pct = 100 * deleted_rejected / tried if tried else 100.0

    ok = True
    print(f"session {session}: {len(by)} measures\n")
    for label, value, floor, cmp_ in [
        ("coverage", coverage, COVERAGE_FLOOR, ">="),
        ("adjacent-swap rejection", swap_pct, SWAP_FLOOR, ">="),
        ("chamber-deletion rejection", deletion_pct, DELETION_FLOOR, ">="),
    ]:
        passed = value >= floor
        ok &= passed
        detail = {
            "coverage": f" ({completed}/{len(by)})",
            "chamber-deletion rejection": f" ({deleted_rejected}/{tried})",
        }.get(label, "")
        print(f"  [{'PASS' if passed else 'FAIL'}] {label}: {value:.1f}%{detail} (floor {floor}%)")
    ceiling = UNCLAIMED_CEILING.get(session)
    if ceiling is None:
        print(f"  [INFO] unclaimed text pieces: {unclaimed} (no ceiling recorded)")
    else:
        passed = unclaimed <= ceiling
        ok &= passed
        print(f"  [{'PASS' if passed else 'FAIL'}] unclaimed text pieces: {unclaimed} (ceiling {ceiling})")
    if real_rejected:
        ok = False
        print(f"  [FAIL] {real_rejected} real histories rejected — must be 0")

    if halts:
        print("\n  top halts:")
        for reason, n in halts.most_common(5):
            print(f"    {n:5}  {reason[:88]}")

    print("\n" + ("OK" if ok else "REGRESSION — revert or fix before committing"))
    return 0 if ok else 1


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) >= 2:
        COVERAGE_FLOOR = float(args[1])
    if len(args) >= 3:
        SWAP_FLOOR = float(args[2])
    sys.exit(main(args[0] if args else "2025R1"))
