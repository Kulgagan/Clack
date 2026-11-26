# Grounding formats (2026-11-25 18:23)

58 parts on 7 screens, greedy. Hit = on the part (lines and dots: within 14 pt).

| Method | Hit rate | Within 30 pt | Median error | Mean error | No answer | Median time |
|---|---|---|---|---|---|---|
| tag | 8/58 | 22/58 | 58 pt | 87 pt | 0 | 1.00 s |
| bbox_pre | 14/58 | 23/58 | 38 pt | 77 pt | 0 | 1.36 s |
| bbox_clean | 14/58 | 31/58 | 22 pt | 60 pt | 0 | 1.86 s |

| Screen | tag | bbox_pre | bbox_clean |
|---|---|---|---|
| heat_pump | 3/10 | 5/10 | 4/10 |
| growth_chart | 1/7 | 1/7 | 1/7 |
| cell | 0/6 | 0/6 | 1/6 |
| flowchart | 2/12 | 6/12 | 6/12 |
| code | 0/5 | 0/5 | 1/5 |
| neural_net | 1/7 | 1/7 | 1/7 |
| transformer | 1/11 | 1/11 | 0/11 |

## After snapping to on-screen text and zooming (the whole production path)

| Method | Hit rate | Within 15 pt | Within 30 pt | Median error | Mean error | Snapped | Zoomed |
|---|---|---|---|---|---|---|---|
| tag | 34/58 | 38/58 | 39/58 | 0 pt | 63 pt | 36 | 32 |
| bbox_pre | 34/58 | 38/58 | 41/58 | 0 pt | 58 pt | 33 | 32 |
| bbox_clean | 34/58 | 39/58 | 41/58 | 0 pt | 44 pt | 32 | 29 |

| Screen | tag | bbox_pre | bbox_clean |
|---|---|---|---|
| heat_pump | 6/10 | 6/10 | 6/10 |
| growth_chart | 1/7 | 3/7 | 4/7 |
| cell | 3/6 | 4/6 | 3/6 |
| flowchart | 12/12 | 12/12 | 12/12 |
| code | 1/5 | 1/5 | 1/5 |
| neural_net | 2/7 | 2/7 | 3/7 |
| transformer | 9/11 | 6/11 | 5/11 |
