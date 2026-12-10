// Synthetic document → preview → adoption → review → reports, with the existing conflict cards.
const assert=require('node:assert/strict');
const {chromium}=require(require('node:path').join(process.argv[2],'playwright'));
const {spawn}=require('node:child_process');
const base='http://127.0.0.1:8777';
(async()=>{
 const fixture=spawn(process.argv[4],['-X','utf8','tests/browser_server.py'],{windowsHide:true,env:{...process.env,FIELDNOTE_ENV_FILE:'.test-runs/no-env',OPENAI_API_KEY:'',GROQ_API_KEY:'',FIELDNOTE_HEIF_CONVERT:require('node:path').resolve('data/tools/heif/bin/heif-convert.exe')},stdio:['ignore','pipe','pipe']});let browser,page;
 try{
  await new Promise((resolve,reject)=>{fixture.once('error',reject);fixture.once('exit',c=>reject(Error('Fixture exit '+c)));fixture.stdout.on('data',d=>{if(d.toString().includes('Browser fixture ready'))resolve();});});
  browser=await chromium.launch({headless:true,executablePath:process.argv[3]});
  page=await browser.newPage({viewport:{width:1440,height:1050}});const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(()=>localStorage.setItem('activity-manager-lang','zh-TW'));
  const api=async(path,method='GET',data)=>{const r=await page.request.fetch(base+'/api'+path,{method,data});assert(r.ok(),await r.text());return r.json();};
  const fs=require('node:fs');
  const a=await api('/activities','POST',{activity_name:'合成擴充格式驗證'});
  await page.goto(base+`/#activity/${a.id}/evidence`);
  const upload=async(name,buffer,expectedPurpose)=>{
    await page.evaluate(()=>uploadForm());
    await page.locator('#upload-file').setInputFiles({name,mimeType:'application/octet-stream',buffer});
    await page.locator('#upload-purpose').waitFor({state:'visible'});
    assert.equal(await page.locator('#upload-purpose').inputValue(),expectedPurpose);
    const auto=page.locator(expectedPurpose==='document'?'#upload-document-auto':'#upload-photo-auto');if(await auto.isVisible())await auto.uncheck();
    await page.locator('#upload-form button[type=submit]').click();await page.locator('dialog[open]').waitFor({state:'hidden'});
    const current=await api(`/activities/${a.id}`);return current.files.find(f=>f.name===name);
  };
  const pptx=await upload('synthetic-slides.pptx',fs.readFileSync('.test-runs/synthetic-slides.pptx'),'document');
  await page.locator(`.file-name-link[data-id="${pptx.id}"]`).click();await page.locator('.document-report-usage [data-document-source]').click();
  const slideFrame=page.frameLocator('iframe.document-pdf-preview');await slideFrame.getByText('第一張：合成活動內容',{exact:true}).waitFor();
  assert((await slideFrame.locator('body').innerText()).includes('第二張：利害關係人與投入'));
  await page.screenshot({path:'.test-runs/extended-formats-pptx.png'});
  await page.locator('dialog[open] .close-btn').click();
  const original=fs.readFileSync('.test-runs/libheif-example.heic');
  const heic=await upload('synthetic-photo.heic',original,'photo');
  await page.locator(`.file-name-link[data-id="${heic.id}"]`).click();
  await page.waitForFunction(()=>[...document.querySelectorAll('dialog[open] img.evidence-preview')].some(image=>image.complete&&image.naturalWidth>0));
  const download=await page.request.get(base+`/api/files/${heic.id}`);assert.deepEqual(await download.body(),original);
  await page.screenshot({path:'.test-runs/extended-formats-heic.png'});
  assert.deepEqual(errors,[]);
  console.log('PASS: PPTX/HEIC upload defaults, PPTX ordered text preview, native HEIC preview, unchanged originals, no AI calls/browser errors.');
 }catch(error){if(page){console.error((await page.locator('body').innerText()).slice(-1000));await page.screenshot({path:'.test-runs/extended-formats-failure.png'}).catch(()=>{});}throw error;}
 finally{if(browser)await browser.close();try{await fetch(base+'/__test_stop',{signal:AbortSignal.timeout(2000)});}catch{}fixture.kill();}
})().catch(error=>{console.error(error);process.exitCode=1;});
