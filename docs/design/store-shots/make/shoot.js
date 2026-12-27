// 紹介画像の HTML を 1320×2868 の PNG に書き出す。node make/shoot.js <store-shots のフォルダ>
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
(async()=>{const D=process.argv[2];const b=await chromium.launch();const p=await b.newPage({viewport:{width:1320,height:2868},deviceScaleFactor:1});
for(const f of fs.readdirSync(D).filter(f=>/^S\d.*\.html$/.test(f)).sort()){await p.goto('file://'+path.resolve(D,f));await p.waitForTimeout(500);
await p.locator('.c').screenshot({path:path.join(D,'png',f.replace('.html','.png'))});console.log(f);}
const q=await b.newPage({viewport:{width:390,height:844},deviceScaleFactor:2});await q.goto('file://'+path.resolve(D,'index.html'));await q.waitForTimeout(400);await q.screenshot({path:path.join(D,'png','index-390.png'),fullPage:true});
await b.close();})();
