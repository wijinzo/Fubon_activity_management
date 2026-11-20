// Photo upload -> automatic draft -> edit -> confirmed evidence. Synthetic image and mocked AI only.
const assert=require('node:assert/strict');
const {chromium}=require(require('node:path').join(process.argv[2],'playwright'));
const {spawn}=require('node:child_process');
const base='http://127.0.0.1:8777';
(async()=>{
 const fixture=spawn(process.argv[4],['-X','utf8','tests/browser_server.py'],{windowsHide:true,env:{...process.env,FIELDNOTE_ENV_FILE:'.test-runs/no-env',OPENAI_API_KEY:'',GROQ_API_KEY:''},stdio:['ignore','pipe','pipe']});
 let browser,page;
 try{
  await new Promise((resolve,reject)=>{fixture.once('error',reject);fixture.once('exit',c=>reject(Error('Fixture exit '+c)));fixture.stdout.on('data',d=>{if(d.toString().includes('Browser fixture ready'))resolve();});});
  browser=await chromium.launch({headless:true,executablePath:process.argv[3]});
  page=await browser.newPage({viewport:{width:1440,height:1000}});await page.addInitScript(()=>localStorage.setItem('activity-manager-lang','en'));
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  const api=async(path,method='GET',data)=>{const r=await page.request.fetch(base+'/api'+path,{method,data});assert(r.ok(),await r.text());return r.json();};
  const a=await api('/activities','POST',{activity_name:'Synthetic photo review'});let calls=0,fid;
  await page.setContent('<div style="width:600px;height:350px;background:#e9f7f7;padding:24px;font:24px sans-serif">Synthetic activity photo<br>Workshop presentation</div>');
  const buffer=await page.screenshot({clip:{x:0,y:0,width:650,height:420}});
  await page.goto(base+`/#activity/${a.id}/evidence`);
  await page.route('**/api/files/*/process',async route=>{
   calls++;fid=route.request().url().match(/files\/(file_[a-f0-9]+)/)[1];
   await new Promise(resolve=>setTimeout(resolve,700));
   const current=await api(`/activities/${a.id}`),file=current.files.find(f=>f.id===fid);
   const updated=await api(`/files/${fid}/preparation`,'PATCH',{purpose:'photo',revision:file.preparation.revision,review_status:'pending_review',payload:{text:'A speaker presents a workshop slide.\nVisible text: Workshop presentation.\nLimitation: no full attendance count.'}});
   await route.fulfill({json:{available:true,activity:updated,message:'Synthetic description ready for review'}});
  });
  await page.getByRole('button',{name:'Upload evidence',exact:true}).click();
  assert.equal(await page.locator('#upload-photo-auto').isChecked(),true);
  await page.locator('#upload-file').setInputFiles({name:'synthetic-photo.png',mimeType:'image/png',buffer});
  await page.getByRole('button',{name:'Upload',exact:true}).click();
  await page.locator('#photo-form[aria-busy="true"]').waitFor();
  assert.equal(await page.locator('#photo-text').isDisabled(),true);
  await page.locator('#photo-status').filter({hasText:'Synthetic description ready for review'}).waitFor();
  assert.equal(calls,1);
  assert((await page.locator('#photo-text').inputValue()).includes('A speaker presents'));
  await page.screenshot({path:'.test-runs/photo-description.png'});
  // A failed regeneration preserves the text and restores editing controls.
  await page.unroute('**/api/files/*/process');
  await page.route('**/api/files/*/process',r=>r.fulfill({status:502,json:{error:'Synthetic API unavailable'}}));
  page.once('dialog',d=>d.accept());await page.locator('#photo-process').click();
  await page.locator('#photo-status').filter({hasText:'Synthetic API unavailable'}).waitFor();
  assert.equal(await page.locator('#photo-text').isEnabled(),true);
  assert((await page.locator('#photo-text').inputValue()).includes('A speaker presents'));
  await page.locator('#photo-text').fill('Human-reviewed description of the workshop presentation.');
  await page.getByRole('button',{name:'Confirm description',exact:true}).click();
  await page.locator('#photo-form').waitFor({state:'hidden'});
  const result=await api(`/activities/${a.id}`),file=result.files.find(f=>f.id===fid);
  assert.equal(file.preparation.review_status,'confirmed');assert.equal(result.records.length,0);
  assert.equal(file.preparation.payload.text,'Human-reviewed description of the workshop presentation.');
  await page.locator('[data-work="evidence-detail"]').click();
  await page.locator('.upload-usage').waitFor();
  assert((await page.locator('.upload-usage').innerText()).includes('No linked record or citation yet'));
  assert((await page.locator('.upload-usage .source-quote').innerText()).includes('Human-reviewed description'));
  await page.locator('.upload-usage [data-upload-use="destination"]').first().click();
  await page.waitForURL('**/impact');
  // Real record-source relationships, not inferred photo content, determine field links.
  await api(`/activities/${a.id}/records`,'POST',{category:'outputs',title:'Reviewed participation',fields:{participant_count:7,participant_group:'Participants'},source:{kind:'manual',file_id:fid,label:'Synthetic linked source'}});
  await page.goto(base+`/#activity/${a.id}/evidence`);
  await page.locator('[data-work="evidence-detail"]').click();
  const field=page.locator('.upload-usage [data-upload-use="record"][data-field="participant_count"]');
  await field.click();
  assert((await page.locator('#modal-title').innerText()).includes('Reviewed participation'));
  const highlight=page.locator('.info-grid>div').filter({has:page.locator('dt', {hasText:'Participant attendances'})});
  assert((await highlight.innerText()).includes('7'));
  assert((await highlight.getAttribute('style')).includes('border-left'));
  await page.screenshot({path:'.test-runs/upload-field-link.png'});
  assert.deepEqual(errors,[]);
  console.log('PASS: automatic photo description after upload, progress feedback, failure preservation, manual correction and confirmation without report records.');
 }catch(e){if(page){console.error((await page.locator('body').innerText()).slice(-3000));await page.screenshot({path:'.test-runs/photo-failure.png'});}throw e;}
 finally{if(browser)await browser.close();try{await fetch(base+'/__test_stop');}catch{}fixture.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});
