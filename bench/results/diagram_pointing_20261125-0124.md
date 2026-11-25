# Diagram pointing eval (2026-11-25 01:24)

40 targets on 5 screens. Hit = on the part (lines and dots: within 14 pt). Error in display points (0 when on the part).

| Stage | Hit rate | Median error | Mean error | Worst | Median extra time |
|---|---|---|---|---|---|
| ground | 20% | 31 pt | 54 pt | 283 pt | 2.17 s |
| zoom640@384 | 50% | 2 pt | 35 pt | 283 pt | 2.71 s |
| ground+ocr | 40% | 24 pt | 48 pt | 283 pt | 0.00 s |
| zoom640@384+ocr | 57% | 0 pt | 33 pt | 283 pt | 0.00 s |

| Screen | ground | zoom640@384 | ground+ocr | zoom640@384+ocr |
|---|---|---|---|---|
| heat_pump | 5/10 | 5/10 | 7/10 | 7/10 |
| growth_chart | 1/7 | 0/7 | 1/7 | 0/7 |
| cell | 1/6 | 3/6 | 1/6 | 3/6 |
| flowchart | 1/12 | 12/12 | 6/12 | 12/12 |
| code | 0/5 | 0/5 | 1/5 | 1/5 |

| Target | ground | zoom640@384 | ground+ocr | zoom640@384+ocr |
|---|---|---|---|---|
| heat_pump: Compressor | hit | hit | hit | hit |
| heat_pump: Condenser (indoor coil) | hit | hit | hit | hit |
| heat_pump: Expansion valve | hit | hit | hit | hit |
| heat_pump: Evaporator (outdoor coil) | hit | hit | hit | hit |
| heat_pump: the low-pressure gas arrow | 60 pt | 22 pt | 60 pt | 12 pt |
| heat_pump: the hot high-pressure gas arrow | 23 pt | 25 pt | 23 pt | 25 pt |
| heat_pump: the warm liquid arrow | hit | hit | hit | hit |
| heat_pump: the cold liquid arrow | 60 pt | 20 pt | 60 pt | 11 pt |
| heat_pump: Outside air | 63 pt | 21 pt | hit | hit |
| heat_pump: Inside your home | 63 pt | 16 pt | hit | hit |
| growth_chart: the chart title | hit | 26 pt | hit | 26 pt |
| growth_chart: the x-axis label | 9 pt | 15 pt | 9 pt | 15 pt |
| growth_chart: the y-axis label | 111 pt | 12 pt | 111 pt | 12 pt |
| growth_chart: the linear line | 32 pt | 51 pt | 32 pt | 20 pt |
| growth_chart: the exponential curve | 97 pt | 6 pt | 97 pt | 6 pt |
| growth_chart: the crossover point | 32 pt | 4 pt | 44 pt | 44 pt |
| growth_chart: the steepest part of the exponential curve | 16 pt | 11 pt | 16 pt | 11 pt |
| cell: the nucleus | hit | hit | hit | hit |
| cell: the nucleolus | 49 pt | hit | 49 pt | hit |
| cell: the mitochondrion at the bottom left | 45 pt | hit | 45 pt | hit |
| cell: the vacuole | 173 pt | 230 pt | 228 pt | 228 pt |
| cell: the ribosomes near the top left | 283 pt | 283 pt | 283 pt | 283 pt |
| cell: the cell membrane on the left edge | 80 pt | 62 pt | 80 pt | 62 pt |
| flowchart: Browser | 13 pt | hit | hit | hit |
| flowchart: CDN | 15 pt | hit | hit | hit |
| flowchart: Load balancer | 17 pt | hit | 17 pt | hit |
| flowchart: API server | 13 pt | hit | hit | hit |
| flowchart: Auth service | 91 pt | hit | 91 pt | hit |
| flowchart: Rate limiter | 17 pt | hit | hit | hit |
| flowchart: Cache (Redis) | 83 pt | hit | hit | hit |
| flowchart: Database (Postgres) | hit | hit | hit | hit |
| flowchart: Job queue | 30 pt | hit | 30 pt | hit |
| flowchart: Worker | 28 pt | hit | 28 pt | hit |
| flowchart: Email service | 25 pt | hit | 25 pt | hit |
| flowchart: Metrics | 25 pt | hit | 25 pt | hit |
| code: tags.py in the sidebar | 48 pt | 7 pt | hit | hit |
| code: the for loop | 152 pt | 152 pt | 152 pt | 152 pt |
| code: the return statement in strip_tags | 189 pt | 189 pt | 189 pt | 189 pt |
| code: the sanitize_for_speech function definition | 71 pt | 71 pt | 71 pt | 71 pt |
| code: the URL replacement line | 159 pt | 159 pt | 159 pt | 159 pt |
