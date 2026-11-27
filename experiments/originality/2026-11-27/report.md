# EXP-ORIG 2026-11-27

4 real scripts, 18 pairs. Offline; no LLM.

## Calibration

| measure | max on pass pairs | min on flag pairs | separates | threshold | flags above max pass |
|---|---|---|---|---|---|
| opening | 0.0 | 0.0 | no | - | 10/12 |
| jaccard_4gram | 0.005 | 0.161 | yes | 0.083 | 12/12 |
| jaccard_5gram | 0.001 | 0.158 | yes | 0.08 | 12/12 |
| structure | 0.6 | 0.4 | no | - | 7/12 |
| contour | 0.212 | -0.089 | no | - | 8/12 |

## By class (mean / max)

| class | n | opening | jaccard_4gram | jaccard_5gram | structure | contour |
|---|---|---|---|---|---|---|
| flag:half_pasted | 4 | 0.982 / 1.000 | 0.285 / 0.341 | 0.281 / 0.340 | 0.500 / 0.600 | 0.211 / 0.407 |
| flag:renamed_copy | 4 | 0.982 / 1.000 | 0.973 / 1.000 | 0.967 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| flag:renamed_shuffled | 4 | 0.500 / 1.000 | 0.954 / 1.000 | 0.941 / 1.000 | 0.850 / 1.000 | 0.359 / 1.000 |
| pass:different_show | 3 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 | 0.133 / 0.200 | -0.035 / 0.060 |
| pass:same_show | 2 | 0.000 / 0.000 | 0.005 / 0.005 | 0.001 / 0.001 | 0.500 / 0.600 | 0.162 / 0.212 |
| retake:same_beat | 1 | 0.000 / 0.000 | 0.010 / 0.010 | 0.004 / 0.004 | 0.200 / 0.200 | -0.216 / -0.216 |

## Retakes (same beat written twice)

- ep_836935ae vs ep_cb2f5351: opening 0.0, jaccard_4gram 0.01, jaccard_5gram 0.004, structure 0.2, contour -0.216
