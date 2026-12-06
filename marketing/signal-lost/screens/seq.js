// Shoot anim.html at 2560x1600: `node seq.js snap T1,T2,...` writes stills to ./snap/,
// `node seq.js shot <name> <T0> <frames>` writes a 24 fps JPEG sequence to ./seq/<name>/0001.jpg...
const { chromium } = require("playwright");
const fs = require("fs"), path = require("path");
(async () => {
  const [mode, a, b, c] = process.argv.slice(2);
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2 });
  page.on("pageerror", (e) => console.error("pageerror:", e.message));
  page.on("console", (m) => { if (m.type() === "error") console.error("console:", m.text()); });
  await page.goto("file://" + path.join(__dirname, "anim.html"));
  await page.evaluate(() => window.ready);
  if (mode === "snap") {
    const dir = path.join(__dirname, "snap"); fs.mkdirSync(dir, { recursive: true });
    for (const t of a.split(",").map(Number)) {
      await page.evaluate((T) => window.render(T), t);
      await page.screenshot({ path: path.join(dir, `t${t.toFixed(2)}.png`) });
    }
  } else if (mode === "shot") {
    const dir = path.join(__dirname, "seq", a); fs.mkdirSync(dir, { recursive: true });
    const T0 = Number(b), n = Number(c);
    for (let i = 0; i < n; i++) {
      await page.evaluate((T) => window.render(T), T0 + i / 24);
      await page.screenshot({ path: path.join(dir, String(i + 1).padStart(4, "0") + ".jpg"), type: "jpeg", quality: 93 });
    }
  }
  await browser.close();
})();
