# Diagram speed (2026-11-25 01:38, qwen3_5_9b)

1/8 explain questions drew a valid diagram; 0/2 controls drew one (should be 0).

| | Median | Worst |
|---|---|---|
| Diagram ready (from reply start) | 5.2 s | 5.2 s |
| First sentence ready | 1.0 s | 1.8 s |
| Whole reply | 6.8 s | 13.8 s |
| Tag length | 1 tokens | 1 tokens |
| Layout | 0.47 ms | 0.47 ms |

Boxes per diagram: median 5; [FOCUS] tags naming a real box: 1/4.

3D models on the same model (bench/results/scenes/20261123-1949): median 122 s, 1 of 15 failed.

| Question | Diagram at | Boxes | Shape | FOCUS ok |
|---|---|---|---|---|
| how does a heat pump actually heat a house? | none | - | - | 0/0 |
| how does a web page load when I type in an address? | 5.2 s | 5 | rows | 1/1 |
| can you explain photosynthesis? | none | - | - | 0/1 |
| how does a bill become a law in the US? | none | - | - | 0/0 |
| how does the TCP three way handshake work? | none | - | - | 0/1 |
| what happens when I compile a program? | none | - | - | 0/0 |
| explain the water cycle | none | - | - | 0/1 |
| how does a vaccine train the immune system? | none | - | - | 0/0 |
| what's fifteen percent of eighty? | none | - | - | 0/0 |
| what's the capital of Japan? | none | - | - | 0/0 |
