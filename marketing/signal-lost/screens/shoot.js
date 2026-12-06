const {chromium}=require('playwright');
(async()=>{const b=await chromium.launch();const pg=await b.newPage({viewport:{width:2560,height:1600}});
for(const v of ['diagram','offline','point','dictate']){await pg.goto('file://'+__dirname+'/screen.html?v='+v);await pg.waitForTimeout(400);
await pg.screenshot({path:__dirname+'/screen-'+v+'.png'});}await b.close();})();
