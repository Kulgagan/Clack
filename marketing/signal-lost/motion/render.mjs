// Render Remotion compositions to PNG sequences (RGBA where the background is transparent):
//   node render.mjs <CompositionId> [<CompositionId> ...]     -> ../screens/seq/<id>/0001.png ...
//   node render.mjs --still <CompositionId> <frame> <out.png>
import { bundle } from "@remotion/bundler";
import { renderFrames, renderStill, selectComposition } from "@remotion/renderer";
import path from "node:path";
import fs from "node:fs";
import { fileURLToPath } from "node:url";
const HERE = path.dirname(fileURLToPath(import.meta.url));
const SEQ = path.join(HERE, "..", "screens", "seq");
// the pre-installed headless Chromium (no download)
const browserExecutable = process.env.REMOTION_CHROME ||
  "/opt/pw-browsers/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell";
const args = process.argv.slice(2);
// public/ is generated (git-ignored): the brand files come from the launch video's assets
const PUB = path.join(HERE, "public");
const LV = path.join(HERE, "..", "..", "launch-video", "assets");
for (const f of ["logo-cursor.png", "logo-word.png", "fonts/NewYork.ttf", "fonts/SFNS.ttf"]) {
  const dst = path.join(PUB, f);
  if (!fs.existsSync(dst)) { fs.mkdirSync(path.dirname(dst), { recursive: true }); fs.copyFileSync(path.join(LV, f), dst); }
}
const serveUrl = await bundle({ entryPoint: path.join(HERE, "src", "index.ts"), publicDir: path.join(HERE, "public") });
const opts = { serveUrl, browserExecutable, chromiumOptions: { gl: "swangle" } };
if (args[0] === "--still") {
  const [, id, frame, out] = args;
  const composition = await selectComposition({ ...opts, id });
  await renderStill({ ...opts, composition, frame: Number(frame), output: out, imageFormat: "png" });
  console.log("wrote", out);
} else {
  for (const id of args) {
    const composition = await selectComposition({ ...opts, id });
    const outputDir = path.join(SEQ, id);
    fs.rmSync(outputDir, { recursive: true, force: true }); fs.mkdirSync(outputDir, { recursive: true });
    await renderFrames({
      ...opts, composition, outputDir, imageFormat: "png", concurrency: Number(process.env.CONCURRENCY || 4),
      onStart: () => {}, onFrameUpdate: () => {},
    });
    // Remotion names frames element-0.png ..; rename to 0001.png .. like the other sequences
    const files = fs.readdirSync(outputDir).filter((f) => f.endsWith(".png")).sort((a, b) =>
      Number(a.match(/(\d+)\.png$/)[1]) - Number(b.match(/(\d+)\.png$/)[1]));
    files.forEach((f, i) => fs.renameSync(path.join(outputDir, f), path.join(outputDir, String(i + 1).padStart(4, "0") + ".png")));
    console.log(id, files.length, "frames ->", outputDir);
  }
}
