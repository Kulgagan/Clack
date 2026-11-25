# Diagram pointing eval (2026-11-25 00:45)

53 targets on 5 screens. Hit = on the part (lines and dots: within 14 pt). Error in display points (0 when on the part).

| Stage | Hit rate | Median error | Mean error | Worst | Median extra time |
|---|---|---|---|---|---|
| raw | 15% | 118 pt | 145 pt | 523 pt | 0.00 s |
| gate400 | 19% | 25 pt | 95 pt | 523 pt | 0.00 s |
| ground | 19% | 25 pt | 74 pt | 460 pt | 0.00 s |
| zoom640@384 | 64% | 0 pt | 58 pt | 460 pt | 0.00 s |
| raw+ocr | 15% | 118 pt | 145 pt | 523 pt | 0.00 s |
| gate400+ocr | 34% | 25 pt | 94 pt | 523 pt | 0.00 s |
| ground+ocr | 34% | 25 pt | 73 pt | 460 pt | 0.00 s |
| zoom640@384+ocr | 64% | 0 pt | 57 pt | 460 pt | 0.00 s |

| Screen | raw | gate400 | ground | zoom640@384 | raw+ocr | gate400+ocr | ground+ocr | zoom640@384+ocr |
|---|---|---|---|---|---|---|---|---|
| heat_pump | 4/8 | 8/8 | 8/8 | 8/8 | 4/8 | 8/8 | 8/8 | 8/8 |
| growth_chart | 1/7 | 0/7 | 0/7 | 1/7 | 1/7 | 0/7 | 0/7 | 1/7 |
| cell | 0/12 | 0/12 | 0/12 | 2/12 | 0/12 | 0/12 | 0/12 | 2/12 |
| flowchart | 3/23 | 2/23 | 2/23 | 23/23 | 3/23 | 10/23 | 10/23 | 23/23 |
| code | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 |

| Target | raw | gate400 | ground | zoom640@384 | raw+ocr | gate400+ocr | ground+ocr | zoom640@384+ocr |
|---|---|---|---|---|---|---|---|---|
| heat_pump: Compressor | 65 pt | hit | hit | hit | 65 pt | hit | hit | hit |
| heat_pump: Condenser (indoor coil) | hit | hit | hit | hit | hit | hit | hit | hit |
| heat_pump: Expansion valve | 61 pt | hit | hit | hit | 61 pt | hit | hit | hit |
| heat_pump: Evaporator (outdoor coil) | hit | hit | hit | hit | hit | hit | hit | hit |
| heat_pump: Compressor | 64 pt | hit | hit | hit | 64 pt | hit | hit | hit |
| heat_pump: Condenser | hit | hit | hit | hit | hit | hit | hit | hit |
| heat_pump: Expansion valve | 56 pt | hit | hit | hit | 56 pt | hit | hit | hit |
| heat_pump: Evaporator | hit | hit | hit | hit | hit | hit | hit | hit |
| growth_chart: crossover point | 523 pt | 523 pt | 32 pt | 4 pt | 523 pt | 523 pt | 44 pt | 44 pt |
| growth_chart: end of curves | 2 pt | 2 pt | 2 pt | 12 pt | 2 pt | 2 pt | 2 pt | 12 pt |
| growth_chart: title | hit | 27 pt | 27 pt | 58 pt | hit | 27 pt | 27 pt | 56 pt |
| growth_chart: exponential | 403 pt | 460 pt | 460 pt | 460 pt | 403 pt | 460 pt | 460 pt | 460 pt |
| growth_chart: linear | 212 pt | 65 pt | 65 pt | 60 pt | 212 pt | 65 pt | 65 pt | 20 pt |
| growth_chart: crossover | 139 pt | 32 pt | 32 pt | 40 pt | 139 pt | 44 pt | 44 pt | 44 pt |
| growth_chart: curve | 104 pt | 104 pt | 104 pt | hit | 104 pt | 104 pt | 104 pt | hit |
| cell: Cell membrane | 375 pt | 80 pt | 80 pt | 62 pt | 375 pt | 80 pt | 80 pt | 62 pt |
| cell: Nucleus | 138 pt | 1 pt | 1 pt | hit | 138 pt | 1 pt | 1 pt | hit |
| cell: Nucleolus | 118 pt | 118 pt | 320 pt | 247 pt | 118 pt | 118 pt | 320 pt | 247 pt |
| cell: Ribosomes | 347 pt | 395 pt | 395 pt | 425 pt | 347 pt | 421 pt | 421 pt | 421 pt |
| cell: Mitochondrion | 224 pt | 80 pt | 80 pt | 80 pt | 224 pt | 80 pt | 80 pt | 80 pt |
| cell: Vacuole | 209 pt | 209 pt | 225 pt | 251 pt | 209 pt | 209 pt | 228 pt | 228 pt |
| cell: Cell membrane | 331 pt | 80 pt | 80 pt | 62 pt | 331 pt | 80 pt | 80 pt | 62 pt |
| cell: Nucleus | 74 pt | 1 pt | 1 pt | hit | 74 pt | 1 pt | 1 pt | hit |
| cell: Nucleolus | 122 pt | 320 pt | 320 pt | 247 pt | 122 pt | 320 pt | 320 pt | 247 pt |
| cell: Ribosomes | 134 pt | 395 pt | 395 pt | 425 pt | 134 pt | 421 pt | 421 pt | 421 pt |
| cell: Mitochondrion | 147 pt | 80 pt | 80 pt | 80 pt | 147 pt | 80 pt | 80 pt | 80 pt |
| cell: Vacuole | 211 pt | 225 pt | 225 pt | 251 pt | 211 pt | 228 pt | 228 pt | 228 pt |
| flowchart: Browser | hit | 13 pt | 13 pt | hit | hit | hit | hit | hit |
| flowchart: CDN | hit | 15 pt | 15 pt | hit | hit | hit | hit | hit |
| flowchart: Load balancer | hit | 17 pt | 17 pt | hit | hit | 17 pt | 17 pt | hit |
| flowchart: Rate limiter | 37 pt | 17 pt | 17 pt | hit | 37 pt | hit | hit | hit |
| flowchart: Auth service | 37 pt | 91 pt | 91 pt | hit | 37 pt | 91 pt | 91 pt | hit |
| flowchart: API server | 69 pt | 13 pt | 13 pt | hit | 69 pt | hit | hit | hit |
| flowchart: Cache (Redis) | 106 pt | 83 pt | 83 pt | hit | 106 pt | 83 pt | 83 pt | hit |
| flowchart: Job queue | 88 pt | 30 pt | 30 pt | hit | 88 pt | 30 pt | 30 pt | hit |
| flowchart: Database (Postgres) | 88 pt | hit | hit | hit | 88 pt | hit | hit | hit |
| flowchart: Worker | 143 pt | 28 pt | 28 pt | hit | 143 pt | 28 pt | 28 pt | hit |
| flowchart: Email service | 132 pt | 25 pt | 25 pt | hit | 132 pt | 25 pt | 25 pt | hit |
| flowchart: Metrics | 131 pt | 25 pt | 25 pt | hit | 131 pt | 25 pt | 25 pt | hit |
| flowchart: Browser | 101 pt | 13 pt | 13 pt | hit | 101 pt | hit | hit | hit |
| flowchart: CDN | 112 pt | 15 pt | 15 pt | hit | 112 pt | hit | hit | hit |
| flowchart: Load balancer | 53 pt | 17 pt | 17 pt | hit | 53 pt | 17 pt | 17 pt | hit |
| flowchart: Rate limiter | 111 pt | 17 pt | 17 pt | hit | 111 pt | hit | hit | hit |
| flowchart: Auth service | 111 pt | 91 pt | 91 pt | hit | 111 pt | 91 pt | 91 pt | hit |
| flowchart: API server | 140 pt | 13 pt | 13 pt | hit | 140 pt | hit | hit | hit |
| flowchart: Cache (Redis) | 193 pt | 83 pt | 83 pt | hit | 193 pt | 83 pt | 83 pt | hit |
| flowchart: Database (Postgres) | 180 pt | hit | hit | hit | 180 pt | hit | hit | hit |
| flowchart: Job queue | 173 pt | 30 pt | 30 pt | hit | 173 pt | 30 pt | 30 pt | hit |
| flowchart: Email service | 233 pt | 25 pt | 25 pt | hit | 233 pt | 25 pt | 25 pt | hit |
| flowchart: Metrics | 233 pt | 25 pt | 25 pt | hit | 233 pt | 25 pt | 25 pt | hit |
| code: sanitize_for_speech(text) | 253 pt | 253 pt | 71 pt | 71 pt | 253 pt | 253 pt | 71 pt | 71 pt |
| code: strip_tags function | 418 pt | 418 pt | 155 pt | 155 pt | 418 pt | 418 pt | 155 pt | 155 pt |
| code: sanitize_for_speech function | 463 pt | 463 pt | 71 pt | 71 pt | 463 pt | 463 pt | 71 pt | 71 pt |
