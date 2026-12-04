// 今の main の web/ を「デモで試す」で開き、ストアの紹介画像に使う画面を 3倍（1320×2868）で撮る。
// 使い方：web/ で python3 -m http.server 8791 を動かしてから
//   NODE_PATH=$(npm root -g) node docs/design/store-shots/make/capture.js docs/design/store-shots/raw
// アプリのコードは変えない。撮るときだけ「デモモード中」の帯と「デモ中」の札を隠す（紹介画像の下に「画面は見本の記録」と書く）。
const {chromium}=require('playwright');
const OUT=process.argv[2]||'raw';
const TIME=process.env.SHOT_TIME||'2026-12-04T10:40:00+09:00';
(async()=>{
  const b=await chromium.launch({args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
  const ctx=await b.newContext({viewport:{width:440,height:956},deviceScaleFactor:3,
    geolocation:{latitude:35.5494,longitude:139.7798},permissions:['geolocation'],locale:'ja-JP',timezoneId:'Asia/Tokyo',colorScheme:'light'});
  const p=await ctx.newPage();
  await p.clock.setFixedTime(new Date(TIME));
  p.on('pageerror',e=>console.log('ERR',e.message.slice(0,160)));
  await p.goto('http://localhost:8791/index.html');await p.waitForTimeout(2500);
  await p.getByText('デモで試す').last().click();await p.waitForTimeout(3500);
  const hideDemo=()=>p.evaluate(()=>{
    for(const el of document.querySelectorAll('b,span,div')){
      const t=(el.textContent||'').trim();
      if(/^デモモード中/.test(t)&&t.length<40){let x=el;while(x.parentElement&&x.parentElement.textContent.trim().length<40)x=x.parentElement;x.style.display='none';}
      if(t==='デモ中'&&el.children.length===0){let x=el;while(x.parentElement&&x.parentElement.textContent.trim().length<8)x=x.parentElement;x.style.visibility='hidden';}
    }});
  const shot=async n=>{await hideDemo();await p.waitForTimeout(400);await p.screenshot({path:`${OUT}/${n}.png`});console.log('撮った',n);};
  const tab=async t=>{await p.locator('nav').getByText(t,{exact:true}).first().click();await p.waitForTimeout(2200);};
  // 1 ホーム（地図と半券）
  await shot('01-home');
  // 2 いまの空港 → 案内板（紺の時刻表）出発
  await tab('いまの空港');await p.getByText('案内板',{exact:true}).first().click();await p.waitForTimeout(2500);
  try{await p.getByText('出発',{exact:true}).first().click();await p.waitForTimeout(1500);}catch(e){}
  // 国内線だけにする（海外の空港の止まり具合の札が紹介画像で目立たないように）
  try{await p.getByText('国内線',{exact:true}).first().click();await p.waitForTimeout(1200);}catch(e){}
  await p.evaluate(()=>window.scrollTo(0,0));await p.waitForTimeout(600);
  await shot('02-board');
  await p.goBack().catch(()=>{});await p.waitForTimeout(1500);
  // 3 フライト
  await tab('フライト');await shot('03-flight');
  // 4 図鑑（空港）
  await tab('図鑑');await shot('04-zukan');
  // 5 機種の3D
  await p.getByText('ほかの図鑑・実績').first().click();await p.waitForTimeout(1200);
  await p.getByText('機体図鑑（特別塗装機）').first().click();await p.waitForTimeout(1500);
  await p.getByText('機種を3Dで見る').first().click();await p.waitForTimeout(2500);
  await p.getByText('787-9',{exact:true}).first().click();await p.waitForTimeout(9000);
  await shot('05-plane3d');
  // 予備 修行
  await p.keyboard.press('Escape');await p.waitForTimeout(800);await p.keyboard.press('Escape');await p.waitForTimeout(800);
  await p.evaluate(()=>document.querySelectorAll('dialog[open]').forEach(d=>d.close()));await p.waitForTimeout(800);
  await tab('修行');await shot('06-shugyo');
  await b.close();
})();
