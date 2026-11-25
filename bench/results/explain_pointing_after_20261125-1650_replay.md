# Explain pointing eval (replay, no auto-points) (2026-11-25 16:51)

70 explanations of something on screen (7 screens x 5 questions x 2 samples), cap 8.

| Group | Points/reply | No-point replies | Pointed sentences | First point (median) | Parts named | Drew diagram | Sentences | Grounded hits |
|---|---|---|---|---|---|---|---|---|
| all explanations | 5.0 | 13% | 52% | 1 | 3.9 | 21% | 10.2 | 16% |
| q: how | 5.9 | 0% | 68% | 0 | 4.4 | 7% | 9.0 | 17% |
| q: with_diagram | 3.1 | 50% | 21% | 2 | 2.7 | 79% | 13.4 | 14% |
| q: circled | 4.9 | 0% | 55% | 2 | 3.7 | 0% | 8.6 | 16% |
| q: walk | 5.7 | 0% | 59% | 0 | 4.8 | 14% | 10.4 | 16% |
| q: describe | 5.2 | 14% | 55% | 1 | 4.0 | 7% | 9.6 | 17% |
| screen: neural_net | 4.8 | 0% | 45% | 0 | 3.3 | 20% | 11.5 | 2% |
| screen: transformer | 6.8 | 10% | 61% | 2 | 6.3 | 10% | 11.3 | 0% |
| screen: heat_pump | 4.2 | 10% | 56% | 2 | 3.8 | 20% | 8.1 | 73% |
| screen: growth_chart | 4.7 | 10% | 52% | 2 | 3.0 | 20% | 9.7 | 9% |
| screen: cell | 4.1 | 20% | 52% | 2 | 3.6 | 20% | 8.2 | 0% |
| screen: flowchart | 6.4 | 20% | 46% | 0 | 6.0 | 30% | 14.1 | 25% |
| screen: code | 3.8 | 20% | 49% | 0 | 1.5 | 30% | 8.6 | 0% |

## Controls

| Question | Screen | Expect | Visual tags | Drew diagram | Sentences |
|---|---|---|---|---|---|
| quick | heat_pump | at most 1 point | 0 | False | 1 |
| quick | heat_pump | at most 1 point | 0 | False | 2 |
| offscreen | growth_chart | a diagram, no point | 0 | True | 9 |
| offscreen | growth_chart | a diagram, no point | 0 | True | 9 |
| quick | flowchart | at most 1 point | 0 | False | 2 |
| quick | flowchart | at most 1 point | 0 | False | 2 |
| offscreen | code | a diagram, no point | 0 | True | 7 |
| offscreen | code | a diagram, no point | 0 | True | 6 |

# Explain pointing eval (replay, with auto-points) (2026-11-25 16:51)

70 explanations of something on screen (7 screens x 5 questions x 2 samples), cap 8.

| Group | Points/reply | No-point replies | Pointed sentences | First point (median) | Parts named | Drew diagram | Sentences | Grounded hits |
|---|---|---|---|---|---|---|---|---|
| all explanations | 5.7 | 9% | 59% | 0 | 3.9 | 21% | 10.2 | 16% |
| q: how | 6.4 | 0% | 74% | 0 | 4.4 | 7% | 9.0 | 17% |
| q: with_diagram | 3.7 | 36% | 26% | 1 | 2.7 | 79% | 13.4 | 14% |
| q: circled | 5.9 | 0% | 67% | 0 | 3.7 | 0% | 8.6 | 16% |
| q: walk | 6.4 | 0% | 65% | 0 | 4.8 | 14% | 10.4 | 16% |
| q: describe | 6.1 | 7% | 64% | 0 | 4.0 | 7% | 9.6 | 17% |
| screen: neural_net | 5.2 | 0% | 49% | 0 | 3.3 | 20% | 11.5 | 2% |
| screen: transformer | 7.2 | 0% | 65% | 2 | 6.3 | 10% | 11.3 | 0% |
| screen: heat_pump | 5.4 | 0% | 70% | 0 | 3.8 | 20% | 8.1 | 73% |
| screen: growth_chart | 6.2 | 10% | 66% | 0 | 3.0 | 20% | 9.7 | 9% |
| screen: cell | 5.0 | 10% | 63% | 0 | 3.6 | 20% | 8.2 | 0% |
| screen: flowchart | 7.0 | 20% | 50% | 0 | 6.0 | 30% | 14.1 | 25% |
| screen: code | 3.9 | 20% | 51% | 0 | 1.5 | 30% | 8.6 | 0% |

## Controls

| Question | Screen | Expect | Visual tags | Drew diagram | Sentences |
|---|---|---|---|---|---|
| quick | heat_pump | at most 1 point | 0 | False | 1 |
| quick | heat_pump | at most 1 point | 0 | False | 2 |
| offscreen | growth_chart | a diagram, no point | 0 | True | 9 |
| offscreen | growth_chart | a diagram, no point | 0 | True | 9 |
| quick | flowchart | at most 1 point | 0 | False | 2 |
| quick | flowchart | at most 1 point | 0 | False | 2 |
| offscreen | code | a diagram, no point | 0 | True | 7 |
| offscreen | code | a diagram, no point | 0 | True | 6 |

Auto-points on the part they name: 29/52
