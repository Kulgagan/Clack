# Third-party licenses

| Component | Where | License |
|---|---|---|
| rough.js 4.6.6 | `shell/Sidekick/Resources/web/rough.min.js` | MIT (`roughjs-MIT.txt`) |
| three.js r160 + OrbitControls | `shell/Sidekick/Resources/web/` | MIT (`threejs-MIT.txt`) |
| Caveat font | `shell/Sidekick/Resources/web/Caveat.ttf` | SIL OFL 1.1 (`Caveat-OFL.txt`) |
| FrequencyWords en_50k (derived word list) | `brain/sidekick_brain/dictation/data/en_common_words.txt` | CC BY-SA 4.0 (`FrequencyWords-CC-BY-SA-4.0.txt`) |

No code was copied from open-source Clicky (github.com/farzaa/clicky); the shell
was written from scratch, so no `clicky-MIT.txt` notice is needed. If Clicky
code is copied in later, add its MIT notice here and in the copied files.

Models are downloaded at setup time and are not part of this repository:
Qwen3.5-9B / Qwen3.5-2B (Apache 2.0), Qwen3.8-27B (Apache 2.0, via Ollama),
Parakeet TDT 0.6B v2 (CC BY 4.0), Kokoro-82M (Apache 2.0).
