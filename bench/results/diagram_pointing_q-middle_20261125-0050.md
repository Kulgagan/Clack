# Diagram pointing eval (2026-11-25 00:50)

40 targets on 5 screens. Hit = on the part (lines and dots: within 14 pt). Error in display points (0 when on the part).

| Stage | Hit rate | Median error | Mean error | Worst | Median extra time |
|---|---|---|---|---|---|
| ground | 30% | 27 pt | 60 pt | 283 pt | 1.26 s |
| zoom640@384 | 48% | 2 pt | 48 pt | 283 pt | 2.99 s |
| ground+ocr | 45% | 13 pt | 54 pt | 283 pt | 0.00 s |
| zoom640@384+ocr | 55% | 0 pt | 48 pt | 283 pt | 0.00 s |

| Screen | ground | zoom640@384 | ground+ocr | zoom640@384+ocr |
|---|---|---|---|---|
| heat_pump | 5/10 | 5/10 | 7/10 | 7/10 |
| growth_chart | 1/7 | 0/7 | 1/7 | 0/7 |
| cell | 1/6 | 2/6 | 1/6 | 2/6 |
| flowchart | 5/12 | 12/12 | 8/12 | 12/12 |
| code | 0/5 | 0/5 | 1/5 | 1/5 |

| Target | ground | zoom640@384 | ground+ocr | zoom640@384+ocr |
|---|---|---|---|---|
| heat_pump: Compressor | hit | hit | hit | hit |
| heat_pump: Condenser (indoor coil) | hit | hit | hit | hit |
| heat_pump: Expansion valve | hit | hit | hit | hit |
| heat_pump: Evaporator (outdoor coil) | hit | hit | hit | hit |
| heat_pump: the low-pressure gas arrow | 114 pt | 46 pt | 114 pt | 12 pt |
| heat_pump: the hot high-pressure gas arrow | 73 pt | 43 pt | 73 pt | 43 pt |
| heat_pump: the warm liquid arrow | hit | hit | hit | hit |
| heat_pump: the cold liquid arrow | 117 pt | 117 pt | 117 pt | 117 pt |
| heat_pump: Outside air | 63 pt | 21 pt | hit | hit |
| heat_pump: Inside your home | 63 pt | 16 pt | hit | hit |
| growth_chart: the chart title | hit | 26 pt | hit | 26 pt |
| growth_chart: the x-axis label | 9 pt | 15 pt | 9 pt | 15 pt |
| growth_chart: the y-axis label | 111 pt | 12 pt | 111 pt | 12 pt |
| growth_chart: the linear line | 148 pt | 148 pt | 148 pt | 148 pt |
| growth_chart: the exponential curve | 190 pt | 190 pt | 190 pt | 190 pt |
| growth_chart: the crossover point | 32 pt | 4 pt | 44 pt | 44 pt |
| growth_chart: the steepest part of the exponential curve | 53 pt | 22 pt | 53 pt | 22 pt |
| cell: the nucleus | hit | hit | hit | hit |
| cell: the nucleolus | 1 pt | 1 pt | 1 pt | 1 pt |
| cell: the mitochondrion at the bottom left | 45 pt | hit | 45 pt | hit |
| cell: the vacuole | 86 pt | 204 pt | 86 pt | 228 pt |
| cell: the ribosomes near the top left | 283 pt | 283 pt | 283 pt | 283 pt |
| cell: the cell membrane on the left edge | 30 pt | 42 pt | 30 pt | 42 pt |
| flowchart: Browser | hit | hit | hit | hit |
| flowchart: CDN | hit | hit | hit | hit |
| flowchart: Load balancer | 17 pt | hit | 17 pt | hit |
| flowchart: API server | 22 pt | hit | hit | hit |
| flowchart: Auth service | 21 pt | hit | hit | hit |
| flowchart: Rate limiter | 70 pt | hit | 70 pt | hit |
| flowchart: Cache (Redis) | hit | hit | hit | hit |
| flowchart: Database (Postgres) | hit | hit | hit | hit |
| flowchart: Job queue | 17 pt | hit | hit | hit |
| flowchart: Worker | hit | hit | hit | hit |
| flowchart: Email service | 25 pt | hit | 25 pt | hit |
| flowchart: Metrics | 25 pt | hit | 25 pt | hit |
| code: tags.py in the sidebar | 48 pt | 7 pt | hit | hit |
| code: the for loop | 152 pt | 152 pt | 152 pt | 152 pt |
| code: the return statement in strip_tags | 133 pt | 133 pt | 133 pt | 133 pt |
| code: the sanitize_for_speech function definition | 236 pt | 236 pt | 236 pt | 236 pt |
| code: the URL replacement line | 212 pt | 212 pt | 212 pt | 212 pt |
