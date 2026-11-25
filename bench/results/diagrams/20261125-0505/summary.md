# Diagram speed (2026-11-25 05:07, qwen3_5_9b)

8/8 explain questions drew a valid diagram; 0/2 controls drew one (should be 0).

| | Median | Worst |
|---|---|---|
| Diagram ready (from reply start) | 5.7 s | 6.7 s |
| First sentence ready | 1.1 s | 1.5 s |
| Whole reply | 11.5 s | 14.6 s |
| Tag length | 34 tokens | 58 tokens |
| Layout | 0.57 ms | 0.98 ms |

Boxes per diagram: median 5; [FOCUS] tags naming a real box: 30/30.

3D models on the same model (bench/results/scenes/20261123-1949): median 122 s, 1 of 15 failed.

| Question | Diagram at | Boxes | Shape | FOCUS ok |
|---|---|---|---|---|
| how does a heat pump actually heat a house? | 5.1 s | 3 | rows | 3/3 |
| how does a web page load when I type in an address? | 5.5 s | 6 | lanes | 4/4 |
| can you explain photosynthesis? | 5.0 s | 2 | rows | 3/3 |
| how does a bill become a law in the US? | 6.2 s | 7 | rows | 4/4 |
| how does the TCP three way handshake work? | 5.9 s | 5 | lanes | 3/3 |
| what happens when I compile a program? | 4.8 s | 5 | snake | 4/4 |
| explain the water cycle | 6.7 s | 7 | snake | 5/5 |
| how does a vaccine train the immune system? | 6.6 s | 4 | rows | 4/4 |
| what's fifteen percent of eighty? | none | - | - | 0/0 |
| what's the capital of Japan? | none | - | - | 0/0 |
