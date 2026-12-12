# EXP-ABLATE 2026-11-27

Source show: `static_at_mesquite_flats` (throwaway copies). Slots [3, 4, 5]. Script only.

| arm | voice attribution % (mean) | cost $/script | lint errors | words |
|---|---|---|---|---|
| A | 72.23 | 0.3 | 0 | 652.33 |
| B | 87.8 | 0.33 | 0 | 635.0 |
| C | 80.0 | 0.47 | 0 | 628.67 |

| slot | pair | winner (arm) | wins first/second | ties | judges |
|---|---|---|---|---|---|
| E3 | B vs A | A | 0/2 | 0 | judge_a: b, judge_b: b |
| E3 | C vs B | undecided | 1/1 | 0 | judge_a: b, judge_b: a |
| E4 | B vs A | B | 1/0 | 1 | judge_a: a, judge_b: tie |
| E4 | C vs B | B | 0/2 | 0 | judge_a: b, judge_b: b |
| E5 | B vs A | A | 0/1 | 1 | judge_a: tie, judge_b: b |
| E5 | C vs B | C | 1/0 | 1 | judge_a: tie, judge_b: a |

**Decision:** character briefs **keep**; writers room default **opt-in** (C won 1/2 decided C-vs-B pairs).

Rules: briefs stay if B beats A on voice attribution by >= 5 points; writers room on by default if C wins >= 2/3 of decided pairs against B at <= 2x cost.

Cost: per-run usage derived from cumulative production reports (see load_runs).
