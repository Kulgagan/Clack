# Diagram pointing eval (2026-11-25 00:37)

40 targets on 5 screens. Hit = on the part (lines and dots: within 14 pt). Error in display points (0 when on the part).

| Stage | Hit rate | Median error | Mean error | Worst | Median extra time |
|---|---|---|---|---|---|
| ground | 20% | 31 pt | 54 pt | 283 pt | 2.17 s |
| zoom512@352 | 50% | 0 pt | 38 pt | 283 pt | 2.33 s |
| zoom640@384 | 50% | 2 pt | 35 pt | 283 pt | 2.71 s |
| zoom384 | 48% | 2 pt | 41 pt | 283 pt | 2.67 s |
| ground+ocr | 38% | 25 pt | 50 pt | 283 pt | 0.00 s |
| zoom512@352+ocr | 52% | 0 pt | 38 pt | 283 pt | 0.00 s |
| zoom640@384+ocr | 57% | 0 pt | 33 pt | 283 pt | 0.00 s |
| zoom384+ocr | 42% | 11 pt | 43 pt | 283 pt | 0.00 s |

| Screen | ground | zoom512@352 | zoom640@384 | zoom384 | ground+ocr | zoom512@352+ocr | zoom640@384+ocr | zoom384+ocr |
|---|---|---|---|---|---|---|---|---|
| heat_pump | 5/10 | 7/10 | 5/10 | 7/10 | 7/10 | 6/10 | 7/10 | 5/10 |
| growth_chart | 1/7 | 2/7 | 0/7 | 1/7 | 1/7 | 2/7 | 0/7 | 1/7 |
| cell | 1/6 | 1/6 | 3/6 | 2/6 | 1/6 | 1/6 | 3/6 | 2/6 |
| flowchart | 1/12 | 10/12 | 12/12 | 8/12 | 5/12 | 11/12 | 12/12 | 8/12 |
| code | 0/5 | 0/5 | 0/5 | 1/5 | 1/5 | 1/5 | 1/5 | 1/5 |

| Target | ground | zoom512@352 | zoom640@384 | zoom384 | ground+ocr | zoom512@352+ocr | zoom640@384+ocr | zoom384+ocr |
|---|---|---|---|---|---|---|---|---|
| heat_pump: Compressor | hit | hit | hit | hit | hit | hit | hit | hit |
| heat_pump: Condenser (indoor coil) | hit | hit | hit | hit | hit | hit | hit | hit |
| heat_pump: Expansion valve | hit | hit | hit | 11 pt | hit | hit | hit | 11 pt |
| heat_pump: Evaporator (outdoor coil) | hit | hit | hit | hit | hit | hit | hit | hit |
| heat_pump: the low-pressure gas arrow | 60 pt | 16 pt | 22 pt | 1 pt | 60 pt | 12 pt | 12 pt | 12 pt |
| heat_pump: the hot high-pressure gas arrow | 23 pt | 34 pt | 25 pt | 13 pt | 23 pt | 34 pt | 25 pt | 13 pt |
| heat_pump: the warm liquid arrow | hit | hit | hit | hit | hit | 12 pt | hit | 12 pt |
| heat_pump: the cold liquid arrow | 60 pt | 2 pt | 20 pt | hit | 60 pt | 11 pt | 11 pt | 11 pt |
| heat_pump: Outside air | 63 pt | hit | 21 pt | hit | hit | hit | hit | hit |
| heat_pump: Inside your home | 63 pt | hit | 16 pt | hit | hit | hit | hit | hit |
| growth_chart: the chart title | hit | 36 pt | 26 pt | hit | hit | 36 pt | 26 pt | hit |
| growth_chart: the x-axis label | 9 pt | 65 pt | 15 pt | 22 pt | 9 pt | 65 pt | 15 pt | 22 pt |
| growth_chart: the y-axis label | 111 pt | hit | 12 pt | 111 pt | 111 pt | hit | 12 pt | 111 pt |
| growth_chart: the linear line | 32 pt | 15 pt | 51 pt | 4 pt | 32 pt | 15 pt | 20 pt | 4 pt |
| growth_chart: the exponential curve | 97 pt | 97 pt | 6 pt | 97 pt | 97 pt | 97 pt | 6 pt | 97 pt |
| growth_chart: the crossover point | 32 pt | 33 pt | 4 pt | 12 pt | 44 pt | 44 pt | 44 pt | 44 pt |
| growth_chart: the steepest part of the exponential curve | 16 pt | hit | 11 pt | 3 pt | 16 pt | hit | 11 pt | 3 pt |
| cell: the nucleus | hit | hit | hit | hit | hit | hit | hit | hit |
| cell: the nucleolus | 49 pt | 7 pt | hit | hit | 49 pt | 7 pt | hit | hit |
| cell: the mitochondrion at the bottom left | 45 pt | 45 pt | hit | 38 pt | 45 pt | 45 pt | hit | 38 pt |
| cell: the vacuole | 173 pt | 238 pt | 230 pt | 216 pt | 228 pt | 228 pt | 228 pt | 228 pt |
| cell: the ribosomes near the top left | 283 pt | 283 pt | 283 pt | 283 pt | 283 pt | 283 pt | 283 pt | 283 pt |
| cell: the cell membrane on the left edge | 80 pt | 65 pt | 62 pt | 49 pt | 80 pt | 65 pt | 62 pt | 49 pt |
| flowchart: Browser | 13 pt | hit | hit | hit | hit | hit | hit | hit |
| flowchart: CDN | 15 pt | hit | hit | hit | hit | hit | hit | hit |
| flowchart: Load balancer | 17 pt | hit | hit | hit | 17 pt | hit | hit | hit |
| flowchart: API server | 13 pt | hit | hit | hit | hit | hit | hit | hit |
| flowchart: Auth service | 91 pt | 1 pt | hit | 91 pt | 91 pt | hit | hit | 91 pt |
| flowchart: Rate limiter | 17 pt | hit | hit | hit | hit | hit | hit | hit |
| flowchart: Cache (Redis) | 83 pt | hit | hit | 83 pt | 83 pt | hit | hit | 83 pt |
| flowchart: Database (Postgres) | hit | hit | hit | hit | hit | hit | hit | hit |
| flowchart: Job queue | 30 pt | hit | hit | hit | 30 pt | hit | hit | hit |
| flowchart: Worker | 28 pt | hit | hit | hit | 28 pt | hit | hit | hit |
| flowchart: Email service | 25 pt | hit | hit | 25 pt | 25 pt | hit | hit | 25 pt |
| flowchart: Metrics | 25 pt | 0 pt | hit | 25 pt | 25 pt | 0 pt | hit | 25 pt |
| code: tags.py in the sidebar | 48 pt | 6 pt | 7 pt | hit | hit | hit | hit | hit |
| code: the for loop | 152 pt | 152 pt | 152 pt | 152 pt | 152 pt | 152 pt | 152 pt | 152 pt |
| code: the return statement in strip_tags | 189 pt | 189 pt | 189 pt | 189 pt | 189 pt | 189 pt | 189 pt | 189 pt |
| code: the sanitize_for_speech function definition | 71 pt | 71 pt | 71 pt | 71 pt | 71 pt | 71 pt | 71 pt | 71 pt |
| code: the URL replacement line | 159 pt | 159 pt | 159 pt | 159 pt | 159 pt | 159 pt | 159 pt | 159 pt |
