# Diagram speed (2026-11-25 01:48, qwen3_5_9b)

6/8 explain questions drew a valid diagram; 0/2 controls drew one (should be 0).

| | Median | Worst |
|---|---|---|
| Diagram ready (from reply start) | 5.1 s | 9.3 s |
| First sentence ready | 1.0 s | 1.2 s |
| Whole reply | 10.8 s | 17.5 s |
| Tag length | 26 tokens | 44 tokens |
| Layout | 0.45 ms | 0.70 ms |

Boxes per diagram: median 4; [FOCUS] tags naming a real box: 22/23.

3D models on the same model (bench/results/scenes/20261123-1949): median 122 s, 1 of 15 failed.

| Question | Diagram at | Boxes | Shape | FOCUS ok |
|---|---|---|---|---|
| how does a heat pump actually heat a house? | 6.2 s | 3 | rows | 3/3 |
| how does a web page load when I type in an address? | 9.3 s | 4 | columns | 4/4 |
| can you explain photosynthesis? | 4.9 s | 2 | rows | 2/2 |
| how does a bill become a law in the US? | none | - | - | 0/0 |
| how does the TCP three way handshake work? | 4.0 s | 2 | rows | 3/3 |
| what happens when I compile a program? | none | - | - | 0/1 |
| explain the water cycle | 4.2 s | 5 | ring | 6/6 |
| how does a vaccine train the immune system? | 5.3 s | 5 | rows | 4/4 |
| what's fifteen percent of eighty? | none | - | - | 0/0 |
| what's the capital of Japan? | none | - | - | 0/0 |
