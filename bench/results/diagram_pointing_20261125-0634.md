# Diagram pointing eval (2026-11-25 06:34)

40 targets on 5 screens. Hit = on the part (lines and dots: within 14 pt). Error in display points (0 when on the part).

| Stage | Hit rate | Median error | Mean error | Worst | Median extra time |
|---|---|---|---|---|---|
| ground | 12% | 37 pt | 66 pt | 358 pt | 1.04 s |
| zoom640@384 | 40% | 10 pt | 48 pt | 412 pt | 2.37 s |

| Screen | ground | zoom640@384 |
|---|---|---|
| heat_pump | 3/10 | 4/10 |
| growth_chart | 1/7 | 0/7 |
| cell | 0/6 | 1/6 |
| flowchart | 1/12 | 11/12 |
| code | 0/5 | 0/5 |

| Target | ground | zoom640@384 |
|---|---|---|
| heat_pump: Compressor | hit | hit |
| heat_pump: Condenser (indoor coil) | hit | hit |
| heat_pump: Expansion valve | 42 pt | hit |
| heat_pump: Evaporator (outdoor coil) | hit | hit |
| heat_pump: the low-pressure gas arrow | 9 pt | 14 pt |
| heat_pump: the hot high-pressure gas arrow | 18 pt | 19 pt |
| heat_pump: the warm liquid arrow | 68 pt | 19 pt |
| heat_pump: the cold liquid arrow | 60 pt | 20 pt |
| heat_pump: Outside air | 63 pt | 21 pt |
| heat_pump: Inside your home | 63 pt | 16 pt |
| growth_chart: the chart title | hit | 26 pt |
| growth_chart: the x-axis label | 9 pt | 15 pt |
| growth_chart: the y-axis label | 111 pt | 12 pt |
| growth_chart: the linear line | 55 pt | 10 pt |
| growth_chart: the exponential curve | 16 pt | 1 pt |
| growth_chart: the crossover point | 32 pt | 4 pt |
| growth_chart: the steepest part of the exponential curve | 16 pt | 11 pt |
| cell: the nucleus | 1 pt | hit |
| cell: the nucleolus | 86 pt | 13 pt |
| cell: the mitochondrion at the bottom left | 73 pt | 73 pt |
| cell: the vacuole | 173 pt | 230 pt |
| cell: the ribosomes near the top left | 358 pt | 412 pt |
| cell: the cell membrane on the left edge | 79 pt | 63 pt |
| flowchart: Browser | 13 pt | hit |
| flowchart: CDN | hit | hit |
| flowchart: Load balancer | 17 pt | hit |
| flowchart: API server | 13 pt | hit |
| flowchart: Auth service | 242 pt | 264 pt |
| flowchart: Rate limiter | 17 pt | hit |
| flowchart: Cache (Redis) | 83 pt | hit |
| flowchart: Database (Postgres) | 24 pt | hit |
| flowchart: Job queue | 90 pt | hit |
| flowchart: Worker | 13 pt | hit |
| flowchart: Email service | 25 pt | hit |
| flowchart: Metrics | 25 pt | hit |
| code: tags.py in the sidebar | 48 pt | 7 pt |
| code: the for loop | 152 pt | 152 pt |
| code: the return statement in strip_tags | 67 pt | 50 pt |
| code: the sanitize_for_speech function definition | 241 pt | 241 pt |
| code: the URL replacement line | 246 pt | 246 pt |
