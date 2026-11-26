# Grounding formats (2026-11-25 18:01)

58 parts on 7 screens, greedy. Hit = on the part (lines and dots: within 14 pt).

| Method | Hit rate | Within 30 pt | Median error | Mean error | No answer | Median time |
|---|---|---|---|---|---|---|
| tag | 9/58 | 22/58 | 59 pt | 88 pt | 0 | 1.48 s |
| bbox | 1/58 | 1/58 | 225 pt | 189 pt | 49 | 3.49 s |
| point2d | 0/58 | 0/58 | 148 pt | 139 pt | 53 | 3.45 s |
| bbox_clean | 14/58 | 31/58 | 22 pt | 60 pt | 0 | 3.11 s |

| Screen | tag | bbox | point2d | bbox_clean |
|---|---|---|---|---|
| heat_pump | 3/10 | 1/10 | 0/10 | 4/10 |
| growth_chart | 1/7 | 0/7 | 0/7 | 1/7 |
| cell | 1/6 | 0/6 | 0/6 | 1/6 |
| flowchart | 2/12 | 0/12 | 0/12 | 6/12 |
| code | 0/5 | 0/5 | 0/5 | 1/5 |
| neural_net | 1/7 | 0/7 | 0/7 | 1/7 |
| transformer | 1/11 | 0/11 | 0/11 | 0/11 |
