# Diagram pointing eval (2026-12-16 17:21)

40 targets on 5 screens. Hit = on the part (lines and dots: within 14 pt). Error in display points (0 when on the part).

| Stage | Hit rate | Median error | Mean error | Worst | Median extra time |
|---|---|---|---|---|---|
| ground | 15% | 46 pt | 87 pt | 473 pt | 1.02 s |
| zoom640@384 | 48% | 2 pt | 69 pt | 473 pt | 2.63 s |

| Screen | ground | zoom640@384 |
|---|---|---|
| heat_pump | 3/10 | 5/10 |
| growth_chart | 1/7 | 0/7 |
| cell | 0/6 | 3/6 |
| flowchart | 2/12 | 11/12 |
| code | 0/5 | 0/5 |

| Target | ground | zoom640@384 |
|---|---|---|
| heat_pump: Compressor | hit | hit |
| heat_pump: Condenser (indoor coil) | hit | hit |
| heat_pump: Expansion valve | 42 pt | hit |
| heat_pump: Evaporator (outdoor coil) | hit | hit |
| heat_pump: the low-pressure gas arrow | 62 pt | hit |
| heat_pump: the hot high-pressure gas arrow | 1 pt | 3 pt |
| heat_pump: the warm liquid arrow | 68 pt | 19 pt |
| heat_pump: the cold liquid arrow | 118 pt | 118 pt |
| heat_pump: Outside air | 63 pt | 21 pt |
| heat_pump: Inside your home | 63 pt | 16 pt |
| growth_chart: the chart title | hit | 26 pt |
| growth_chart: the x-axis label | 9 pt | 15 pt |
| growth_chart: the y-axis label | 62 pt | 39 pt |
| growth_chart: the linear line | 148 pt | 148 pt |
| growth_chart: the exponential curve | 16 pt | 1 pt |
| growth_chart: the crossover point | 32 pt | 4 pt |
| growth_chart: the steepest part of the exponential curve | 115 pt | 115 pt |
| cell: the nucleus | 1 pt | hit |
| cell: the nucleolus | 52 pt | hit |
| cell: the mitochondrion at the bottom left | 45 pt | hit |
| cell: the vacuole | 165 pt | 192 pt |
| cell: the ribosomes near the top left | 395 pt | 429 pt |
| cell: the cell membrane on the left edge | 79 pt | 63 pt |
| flowchart: Browser | 13 pt | hit |
| flowchart: CDN | hit | hit |
| flowchart: Load balancer | 17 pt | hit |
| flowchart: API server | 13 pt | hit |
| flowchart: Auth service | 15 pt | hit |
| flowchart: Rate limiter | hit | hit |
| flowchart: Cache (Redis) | 89 pt | 14 pt |
| flowchart: Database (Postgres) | 88 pt | hit |
| flowchart: Job queue | 88 pt | hit |
| flowchart: Worker | 13 pt | hit |
| flowchart: Email service | 29 pt | hit |
| flowchart: Metrics | 25 pt | hit |
| code: tags.py in the sidebar | 47 pt | 7 pt |
| code: the for loop | 177 pt | 177 pt |
| code: the return statement in strip_tags | 407 pt | 407 pt |
| code: the sanitize_for_speech function definition | 456 pt | 456 pt |
| code: the URL replacement line | 473 pt | 473 pt |
