# Diagram speed (2026-11-25 01:42, qwen3_5_9b)

3/8 explain questions drew a valid diagram; 0/2 controls drew one (should be 0).

| | Median | Worst |
|---|---|---|
| Diagram ready (from reply start) | 6.1 s | 8.4 s |
| First sentence ready | 0.9 s | 2.1 s |
| Whole reply | 8.5 s | 20.0 s |
| Tag length | 59 tokens | 63 tokens |
| Layout | 0.34 ms | 0.45 ms |

Boxes per diagram: median 5; [FOCUS] tags naming a real box: 0/0.

3D models on the same model (bench/results/scenes/20261123-1949): median 122 s, 1 of 15 failed.

| Question | Diagram at | Boxes | Shape | FOCUS ok |
|---|---|---|---|---|
| how does a heat pump actually heat a house? | 6.1 s | 5 | ring | 0/0 |
| how does a web page load when I type in an address? | none | - | - | 0/0 |
| can you explain photosynthesis? | none | - | - | 0/0 |
| how does a bill become a law in the US? | 4.4 s | 5 | snake | 0/0 |
| how does the TCP three way handshake work? | none | - | - | 0/0 |
| what happens when I compile a program? | none | - | - | 0/0 |
| explain the water cycle | 8.4 s | 5 | ring | 0/0 |
| how does a vaccine train the immune system? | none | - | - | 0/0 |
| what's fifteen percent of eighty? | none | - | - | 0/0 |
| what's the capital of Japan? | none | - | - | 0/0 |
