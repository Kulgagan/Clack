import {createRequire} from 'module'; const {chromium} = createRequire(import.meta.url)('playwright');
const b = await chromium.launch(); const p = await b.newPage({viewport: {width: 1900, height: 1000}});
await p.goto('file://' + new URL('cards.html', import.meta.url).pathname); await p.evaluate(() => document.fonts.ready);
for (const id of ['a0','a1','b0','b1','c0','d0','d1']) await p.locator('#' + id).screenshot({path: new URL('../assets/tex/' + id + '.png', import.meta.url).pathname});
await p.screenshot({path: '/tmp/claude-0/s/226340056421/scratchpad/cards.png', fullPage: true}); await b.close();
