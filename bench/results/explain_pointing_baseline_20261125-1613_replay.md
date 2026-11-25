# Explain pointing eval (replay, no auto-points) (2026-11-25 16:14)

56 explanations of something on screen (7 screens x 4 questions x 2 samples), cap 8.

| Group | Points/reply | No-point replies | Pointed sentences | First point (median) | Parts named | Drew diagram | Sentences | Grounded hits |
|---|---|---|---|---|---|---|---|---|
| all explanations | 3.2 | 38% | 30% | 2 | 2.3 | 36% | 10.1 | 22% |
| q: how | 4.4 | 14% | 39% | 2 | 3.4 | 29% | 10.0 | 22% |
| q: with_diagram | 0.0 | 100% | 0% | - | 0.0 | 100% | 10.0 | - |
| q: circled | 4.4 | 7% | 48% | 2 | 3.3 | 0% | 8.2 | 19% |
| q: walk | 3.9 | 29% | 33% | 2 | 2.6 | 14% | 12.0 | 25% |
| screen: neural_net | 2.4 | 38% | 17% | 3 | 1.9 | 38% | 13.0 | 6% |
| screen: transformer | 3.6 | 50% | 26% | 2 | 2.9 | 50% | 12.1 | 13% |
| screen: heat_pump | 2.6 | 25% | 37% | 2 | 2.6 | 38% | 7.1 | 76% |
| screen: growth_chart | 2.4 | 38% | 32% | 2 | 1.9 | 38% | 7.8 | 21% |
| screen: cell | 3.4 | 38% | 29% | 2 | 2.5 | 38% | 10.2 | 10% |
| screen: flowchart | 5.0 | 38% | 33% | 2 | 3.8 | 25% | 13.1 | 13% |
| screen: code | 2.8 | 38% | 35% | 2 | 0.9 | 25% | 7.0 | 0% |

## Controls

| Question | Screen | Expect | Visual tags | Drew diagram | Sentences |
|---|---|---|---|---|---|
| quick | heat_pump | at most 1 point | 0 | False | 1 |
| quick | heat_pump | at most 1 point | 0 | False | 2 |
| offscreen | growth_chart | a diagram, no point | 0 | True | 7 |
| offscreen | growth_chart | a diagram, no point | 0 | False | 8 |
| quick | flowchart | at most 1 point | 0 | False | 1 |
| quick | flowchart | at most 1 point | 0 | False | 2 |
| offscreen | code | a diagram, no point | 0 | True | 8 |
| offscreen | code | a diagram, no point | 0 | True | 6 |

# Explain pointing eval (replay, with auto-points) (2026-11-25 16:14)

56 explanations of something on screen (7 screens x 4 questions x 2 samples), cap 8.

| Group | Points/reply | No-point replies | Pointed sentences | First point (median) | Parts named | Drew diagram | Sentences | Grounded hits |
|---|---|---|---|---|---|---|---|---|
| all explanations | 3.9 | 29% | 38% | 2 | 2.3 | 36% | 10.1 | 22% |
| q: how | 4.6 | 7% | 42% | 2 | 3.4 | 29% | 10.0 | 22% |
| q: with_diagram | 0.1 | 93% | 1% | 1 | 0.0 | 100% | 10.0 | - |
| q: circled | 5.1 | 7% | 57% | 1 | 3.3 | 0% | 8.2 | 19% |
| q: walk | 5.9 | 7% | 50% | 1 | 2.6 | 14% | 12.0 | 25% |
| screen: neural_net | 2.8 | 25% | 20% | 3 | 1.9 | 38% | 13.0 | 6% |
| screen: transformer | 4.2 | 38% | 30% | 1 | 2.9 | 50% | 12.1 | 13% |
| screen: heat_pump | 3.9 | 12% | 55% | 0 | 2.6 | 38% | 7.1 | 76% |
| screen: growth_chart | 3.4 | 25% | 44% | 1 | 1.9 | 38% | 7.8 | 21% |
| screen: cell | 4.0 | 38% | 35% | 2 | 2.5 | 38% | 10.2 | 10% |
| screen: flowchart | 6.5 | 25% | 44% | 1 | 3.8 | 25% | 13.1 | 13% |
| screen: code | 2.8 | 38% | 35% | 2 | 0.9 | 25% | 7.0 | 0% |

## Controls

| Question | Screen | Expect | Visual tags | Drew diagram | Sentences |
|---|---|---|---|---|---|
| quick | heat_pump | at most 1 point | 0 | False | 1 |
| quick | heat_pump | at most 1 point | 0 | False | 2 |
| offscreen | growth_chart | a diagram, no point | 0 | True | 7 |
| offscreen | growth_chart | a diagram, no point | 0 | False | 8 |
| quick | flowchart | at most 1 point | 0 | False | 1 |
| quick | flowchart | at most 1 point | 1 | False | 2 |
| offscreen | code | a diagram, no point | 0 | True | 8 |
| offscreen | code | a diagram, no point | 0 | True | 6 |

Auto-points on the part they name: 34/45
