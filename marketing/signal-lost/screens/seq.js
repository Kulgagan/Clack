// Shoot anim.html at 2560x1600: `node seq.js snap T1,T2,...` writes stills to ./snap/,
// `node seq.js shot <name> <T0> <frames>` writes a 24 fps JPEG sequence to ./seq/<name>/0001.jpg...
const { chromium } = require("playwright");
const fs = require("fs"), path = require("path");
(async () => {
  const [mode, a, b, c, d] = process.argv.slice(2);
  const browser = await chromium.launch();
  if (mode === "supers") {
    // `node seq.js supers <file.html> <name> <T0> <frames>`: a transparent 1920x804 overlay plate (RGBA PNGs)
    const pg = await browser.newPage({ viewport: { width: 1920, height: 804 }, deviceScaleFactor: 1 });
    await pg.goto("file://" + path.join(__dirname, a));
    await pg.evaluate(() => window.ready);
    const dir = path.join(__dirname, "seq", b); fs.mkdirSync(dir, { recursive: true });
    for (let i = 0; i < Number(d); i++) {
      await pg.evaluate((T) => window.render(T), Number(c) + i / 24);
      await pg.screenshot({ path: path.join(dir, String(i + 1).padStart(4, "0") + ".png"), omitBackground: true });
    }
    await browser.close(); return;
  }
  if (mode === "page") {
    // `node seq.js page <file.html> <name> <T0> <frames>`: any 1920x1080 card page with window.render(T)
    const pg = await browser.newPage({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
    pg.on("pageerror", (e) => console.error("pageerror:", e.message));
    await pg.goto("file://" + path.join(__dirname, a));
    await pg.evaluate(() => window.ready);
    const dir = path.join(__dirname, "seq", b); fs.mkdirSync(dir, { recursive: true });
    for (let i = 0; i < Number(d); i++) {
      await pg.evaluate((T) => window.render(T), Number(c) + i / 24);
      await pg.screenshot({ path: path.join(dir, String(i + 1).padStart(4, "0") + ".png") });
    }
    await browser.close(); return;
  }
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2 });
  // `node seq.js clip <name> <T0> <frames>`: the true Retina pixels (2x) of a 2.39:1 patch of the menu bar
  // around the Wi-Fi icon, for the macro insert (post/wifi_insert.py builds the LCD look from these)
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
  } else if (mode === "clip") {
    const dir = path.join(__dirname, "seq", a); fs.mkdirSync(dir, { recursive: true });
    const T0 = Number(b), n = Number(c);
    const r = await page.evaluate(() => { const b = document.getElementById("wifi").getBoundingClientRect(); return { x: b.x + b.width / 2, y: b.y + b.height / 2 }; });
    const w = 96, h = w / 2.39;
    const clip = { x: r.x - w * 0.5, y: r.y - h * 0.5, width: w, height: h };
    for (let i = 0; i < n; i++) {
      await page.evaluate((T) => window.render(T), T0 + i / 24);
      await page.screenshot({ path: path.join(dir, String(i + 1).padStart(4, "0") + ".png"), clip });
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
