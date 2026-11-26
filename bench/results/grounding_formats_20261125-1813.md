# Grounding formats (2026-11-25 18:13)

58 parts on 7 screens, greedy. Hit = on the part (lines and dots: within 14 pt).

| Method | Hit rate | Within 30 pt | Median error | Mean error | No answer | Median time |
|---|---|---|---|---|---|---|
| tag | 8/58 | 22/58 | 58 pt | 87 pt | 0 | 1.00 s |
| circle | 6/58 | 11/58 | 17 pt | 91 pt | 38 | 1.54 s |
| bbox_pre | 14/58 | 23/58 | 38 pt | 77 pt | 0 | 1.37 s |
| bbox_clean | 14/58 | 31/58 | 22 pt | 60 pt | 0 | 1.86 s |

| Screen | tag | circle | bbox_pre | bbox_clean |
|---|---|---|---|---|
| heat_pump | 3/10 | 3/10 | 5/10 | 4/10 |
| growth_chart | 1/7 | 0/7 | 1/7 | 1/7 |
| cell | 0/6 | 0/6 | 0/6 | 1/6 |
| flowchart | 2/12 | 3/12 | 6/12 | 6/12 |
| code | 0/5 | 0/5 | 0/5 | 1/5 |
| neural_net | 1/7 | 0/7 | 1/7 | 1/7 |
| transformer | 1/11 | 0/11 | 1/11 | 0/11 |
