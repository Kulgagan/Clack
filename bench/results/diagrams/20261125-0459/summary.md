# Diagram speed (2026-11-25 05:02, qwen3_5_9b)

8/8 explain questions drew a valid diagram; 1/2 controls drew one (should be 0).

| | Median | Worst |
|---|---|---|
| Diagram ready (from reply start) | 5.9 s | 8.5 s |
| First sentence ready | 1.2 s | 1.3 s |
| Whole reply | 13.9 s | 17.0 s |
| Tag length | 32 tokens | 57 tokens |
| Layout | 0.72 ms | 1.91 ms |

Boxes per diagram: median 4; [FOCUS] tags naming a real box: 31/32.

3D models on the same model (bench/results/scenes/20261123-1949): median 122 s, 1 of 15 failed.

| Question | Diagram at | Boxes | Shape | FOCUS ok |
|---|---|---|---|---|
| how does a heat pump actually heat a house? | 6.2 s | 5 | snake | 4/4 |
| how does a web page load when I type in an address? | 8.5 s | 4 | lanes | 4/5 |
| can you explain photosynthesis? | 5.9 s | 3 | rows | 3/3 |
| how does a bill become a law in the US? | 5.8 s | 3 | rows | 3/3 |
| how does the TCP three way handshake work? | 5.8 s | 7 | flow | 3/3 |
| what happens when I compile a program? | 3.3 s | 4 | rows | 4/4 |
| explain the water cycle | 6.3 s | 10 | flow | 5/5 |
| how does a vaccine train the immune system? | 4.2 s | 6 | flow | 5/5 |
| what's fifteen percent of eighty? | 3.9 s | 3 | rows | 1/2 |
| what's the capital of Japan? | none | - | - | 0/0 |
