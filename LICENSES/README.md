# Third-party licenses

| Component | Where | License |
|---|---|---|
| rough.js 4.6.6 | `shell/Clack/Resources/web/rough.min.js` | MIT (`roughjs-MIT.txt`) |
| three.js r160 + OrbitControls | `shell/Clack/Resources/web/` | MIT (`threejs-MIT.txt`) |
| Caveat font | `shell/Clack/Resources/web/Caveat.ttf` | SIL OFL 1.1 (`Caveat-OFL.txt`) |
| uv (bundled in the downloadable app) | `Clack.app/Contents/MacOS/uv`, copied in by `scripts/build-dmg.sh` | MIT or Apache 2.0 (`uv-MIT.txt`, `uv-Apache-2.0.txt`) |
| FrequencyWords en_50k (derived word list) | `brain/clack_brain/dictation/data/en_common_words.txt` | CC BY-SA 4.0 (`FrequencyWords-CC-BY-SA-4.0.txt`) |

No code was copied from open-source Clicky (github.com/farzaa/clicky); the shell
was written from scratch, so no `clicky-MIT.txt` notice is needed. If Clicky
code is copied in later, add its MIT notice here and in the copied files.

Models are downloaded at setup time (by the app itself on first launch) and are not part of this repository:
Qwen3.5-9B / Qwen3.5-2B (Apache 2.0), Qwen3.8-27B (Apache 2.0, via Ollama),
Parakeet TDT 0.6B v2 (CC BY 4.0), Kokoro-82M (Apache 2.0).
