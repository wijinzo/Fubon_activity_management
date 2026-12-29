const assert=require('node:assert/strict');
const {chromium}=require(require('node:path').join(process.argv[2],'playwright'));
const base='http://127.0.0.1:8777';
(async()=>{
 const fixture=require('node:child_process').spawn(process.argv[4],['-X','utf8','tests/browser_server.py'],{windowsHide:true,env:{...process.env,FIELDNOTE_ENV_FILE:'.test-runs/no-env',OPENAI_API_KEY:'',GROQ_API_KEY:''},stdio:['ignore','pipe','ignore']});
 let browser;
 try{
  await new Promise((resolve,reject)=>{fixture.once('error',reject);fixture.once('exit',code=>reject(Error('Fixture exit '+code)));fixture.stdout.on('data',d=>{if(d.toString().includes('Browser fixture ready'))resolve();});});
  browser=await chromium.launch({headless:true,executablePath:process.argv[3]});
  const page=await browser.newPage({viewport:{width:1400,height:900}});
  page.setDefaultTimeout(5000);
  const errors=[];page.on('pageerror',e=>{errors.push(e.message);console.error(e.message);});
  const post=async(path,data)=>{const r=await page.request.post(base+'/api'+path,{data});assert(r.ok(),await r.text());return r.json();};
  const a=await post('/activities',{activity_name:'影像工作坊'});
  const path='/activities/'+a.id;
  const row=await post(path+'/records',{category:'observations',title:'課後訪談',source:{kind:'manual',label:'課後訪談 · 學生回饋'},fields:{content_description:'我學到很多東西，也更敢在同學面前分享作品。'}});
  await post(path+'/confirm',{record_ids:[row.records[0].id]});
  const source=(await (await page.request.get(base+'/api'+path+'/impact-sources')).json()).sources.find(s=>s.key.startsWith('record:'));
  const draft=await post(path+'/impact-drafts',{version:0,title:'分享作品的信心',fields:{evaluation_method:'訪談',evaluation_notes:'一位學生說「我學到很多東西」。[1]參與者普遍表示更敢分享作品。[1]學生在歷史測驗取得進步。'},selected_sources:[{key:source.key,fingerprint:source.fingerprint}]});
  let requests=0;
  await page.route('**/claim-review',route=>{
    const data=route.request().postDataJSON();
    requests++;
    assert.equal(data.claim,'參與者普遍表示更敢分享作品。');
    assert.equal(data.consent,true);
    return route.fulfill({json:{finding:'narrower',quote:'更敢在同學面前分享作品',question:'這段訪談能代表多少位參與者？'}})
  });
  await page.goto(base+'/#activity/'+a.id+'/impact/draft/'+draft.record_id);
  const click=sel=>page.locator(sel).first().click();
  await page.waitForSelector('#sentence-review');
  assert.equal(await page.evaluate(()=>deskCheck({fields:{evaluation_notes:'First claim.[1] Another claim.[1]\nThird claim'},selected:new Map(),sources:[]}).length),3);
  assert.equal(await page.locator('[data-sentence]').count(),3);
  await click('[data-sentence="2"]');assert(await page.locator('.sr-warnings').isVisible());
  await click('[data-sentence="1"]');
  await click('[data-sr-preview]');
  await page.waitForSelector('.sr-preview');assert.equal(requests,0);
  await click('[data-yes]');await page.waitForSelector('.sr-verdict');
  await click('[data-sentence="0"]');await click('[data-sentence="1"]');
  assert(await page.locator('.sr-verdict').isVisible());assert.equal(requests,1);
  await page.locator('#sentence-review').screenshot({path:'output/review-guide/sentence-review.png'});
  await click('[data-locate]');await page.keyboard.type('More ');
  await page.locator('#impact-title').focus();
  assert((await page.locator('#impact-prose').innerText()).includes('More 參與者'));
  await page.waitForSelector('#sentence-review:not([hidden])');
  assert.equal(await page.locator('.sr-verdict').count(),0);
  assert.equal(await page.locator('[data-sr-preview]').count(),0);
  await page.setViewportSize({width:390,height:844});
  await page.waitForTimeout(350);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  assert.deepEqual(errors,[]);console.log('PASS: sentence boundaries, sources, preview, consent, location, invalidation, mobile');
  await page.request.get(base+'/__test_stop');
 }finally{if(browser)await browser.close();fixture.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});
