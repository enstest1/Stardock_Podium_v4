# EXP-ABLATE 2026-11-27

Source show: `static_at_mesquite_flats` (throwaway copies). Slots [3, 4, 5]. Script only.

| arm | voice attribution % (mean) | cost $/script | lint errors | words |
|---|---|---|---|---|
| A | 70.0 | 0.37 | 0 | 652.33 |
| B | 81.13 | 0.41 | 0 | 635.0 |
| C | 81.1 | 0.62 | 0 | 628.67 |

| slot | pair | winner (arm) | wins first/second | ties | judges |
|---|---|---|---|---|---|
| E3 | B vs A | A | 0/1 | 1 | judge_a: b, judge_b: tie |
| E3 | C vs B | undecided | 0/0 | 2 | judge_a: tie, judge_b: tie |
| E4 | B vs A | B | 1/0 | 1 | judge_a: a, judge_b: tie |
| E4 | C vs B | B | 0/1 | 1 | judge_a: b, judge_b: tie |
| E5 | B vs A | undecided | 0/0 | 2 | judge_a: tie, judge_b: tie |
| E5 | C vs B | undecided | 0/0 | 2 | judge_a: tie, judge_b: tie |

**Decision:** character briefs **keep**; writers room default **opt-in** (C won 0/1 decided C-vs-B pairs).

Rules: briefs stay if B beats A on voice attribution by >= 5 points; writers room on by default if C wins >= 2/3 of decided pairs against B at <= 2x cost.

Cost: per-run usage derived from cumulative production reports (see load_runs).
