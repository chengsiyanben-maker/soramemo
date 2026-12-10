// 羽田の3D（S7）だけを撮る（12/10 1.0.1 の紹介画像7枚目）。機体の位置は本物なので、時計は止めない。
// 使い方：web/ で python3 -m http.server 8791 を動かしてから
//   NODE_PATH=$(npm root -g) node docs/design/store-shots/make/capture7.js docs/design/store-shots/raw
const {chromium}=require('playwright');
const OUT=process.argv[2]||'raw';
(async()=>{
  const b=await chromium.launch({args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
  const ctx=await b.newContext({viewport:{width:440,height:956},deviceScaleFactor:3,
    geolocation:{latitude:35.5494,longitude:139.7798},permissions:['geolocation'],locale:'ja-JP',timezoneId:'Asia/Tokyo',colorScheme:'light'});
  const p=await ctx.newPage();
  p.on('pageerror',e=>console.log('ERR',e.message.slice(0,160)));
  await p.goto('http://localhost:8791/index.html');await p.waitForTimeout(3000);
  await p.getByText('デモで試す').last().click();await p.waitForTimeout(4000);
  await p.locator('nav').getByText('いまの空港',{exact:true}).first().click();await p.waitForTimeout(4000);
  await p.screenshot({path:`${OUT}/dbg-07-now.png`});
  console.log('3Dの入口', await p.locator('[data-ap3d]').count());
  // 入口のカードは羽田を選んでいるときだけ出る。なければ入口と同じ関数（openAp3d）を直接呼ぶ
  if(await p.locator('[data-ap3d]').count()){const go=p.locator('[data-ap3d]').first();await go.scrollIntoViewIfNeeded();await go.click();}
  else await p.evaluate(()=>openAp3d());
  await p.waitForTimeout(30000);
  await p.evaluate(()=>{
    for(const el of document.querySelectorAll('b,span,div')){
      const t=(el.textContent||'').trim();
      if(/^デモモード中/.test(t)&&t.length<40){let x=el;while(x.parentElement&&x.parentElement.textContent.trim().length<40)x=x.parentElement;x.style.display='none';}
      if(t==='デモ中'&&el.children.length===0){let x=el;while(x.parentElement&&x.parentElement.textContent.trim().length<8)x=x.parentElement;x.style.visibility='hidden';}
    }});
  await p.waitForTimeout(600);
  await p.screenshot({path:`${OUT}/07-hnd3d.png`});console.log('撮った 07-hnd3d');
  await b.close();
})();
