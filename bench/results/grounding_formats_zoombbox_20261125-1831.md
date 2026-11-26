# Grounding formats (2026-11-25 18:31)

58 parts on 7 screens, greedy. Hit = on the part (lines and dots: within 14 pt).

| Method | Hit rate | Within 30 pt | Median error | Mean error | No answer | Median time |
|---|---|---|---|---|---|---|
| tag | 8/58 | 22/58 | 58 pt | 87 pt | 0 | 1.00 s |
| bbox_pre | 14/58 | 23/58 | 38 pt | 77 pt | 0 | 1.37 s |

| Screen | tag | bbox_pre |
|---|---|---|
| heat_pump | 3/10 | 5/10 |
| growth_chart | 1/7 | 1/7 |
| cell | 0/6 | 0/6 |
| flowchart | 2/12 | 6/12 |
| code | 0/5 | 0/5 |
| neural_net | 1/7 | 1/7 |
| transformer | 1/11 | 1/11 |

## After snapping to on-screen text and zooming (the whole production path)

| Method | Hit rate | Within 15 pt | Within 30 pt | Median error | Mean error | Snapped | Zoomed |
|---|---|---|---|---|---|---|---|
| tag | 32/58 | 37/58 | 40/58 | 0 pt | 63 pt | 32 | 33 |
| bbox_pre | 27/58 | 38/58 | 39/58 | 5 pt | 60 pt | 29 | 32 |

| Screen | tag | bbox_pre |
|---|---|---|
| heat_pump | 6/10 | 6/10 |
| growth_chart | 1/7 | 2/7 |
| cell | 2/6 | 3/6 |
| flowchart | 12/12 | 10/12 |
| code | 1/5 | 1/5 |
| neural_net | 2/7 | 2/7 |
| transformer | 8/11 | 3/11 |
