// Synthetic browser acceptance test. No client data, no model calls, disposable database.
const assert=require('node:assert/strict');
const {chromium}=require(require('node:path').join(process.argv[2],'playwright'));
const {spawn}=require('node:child_process');
const base='http://127.0.0.1:8777';
const pdfPath=process.argv[5];
(async()=>{
 const fixture=spawn(process.argv[4],['-X','utf8','tests/browser_server.py'],{windowsHide:true,env:{...process.env,FIELDNOTE_ENV_FILE:'.test-runs/no-env',OPENAI_API_KEY:'',GROQ_API_KEY:''},stdio:['ignore','pipe','pipe']});
 let browser,page;
 try{
  await new Promise((resolve,reject)=>{fixture.once('error',reject);fixture.once('exit',c=>reject(Error('Fixture exit '+c)));fixture.stdout.on('data',d=>{if(d.toString().includes('Browser fixture ready'))resolve();});});
  browser=await chromium.launch({headless:true,executablePath:process.argv[3]});
  page=await browser.newPage({viewport:{width:1440,height:1000}});await page.addInitScript(()=>localStorage.setItem('activity-manager-lang','en'));
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  const api=async(path,method='GET',data)=>{const r=await page.request.fetch(base+'/api'+path,{method,data});assert(r.ok(),await r.text());return r.json();};
  const a=await api('/activities','POST',{activity_name:'Synthetic attendance statistics'});
  await page.setContent('<svg width="800" height="400" xmlns="http://www.w3.org/2000/svg"><rect width="800" height="400" fill="white"/><g font-size="25" font-family="sans-serif"><text x="30" y="55">Synthetic sign-in sheet</text><text x="35" y="120">Name</text><text x="300" y="120">8/4</text><text x="560" y="120">8/5</text><text x="35" y="200">Example A</text><text x="300" y="200">Signed</text><text x="560" y="200">Signed</text><text x="35" y="280">Example B</text><text x="300" y="280">Signed</text><text x="560" y="280">?</text></g><path d="M20 80H780V330H20ZM20 150H780M20 240H780M270 80V330M530 80V330" fill="none" stroke="black"/></svg>');
  const image=await page.screenshot({clip:{x:0,y:0,width:800,height:400}});
  await page.goto(base+`/#activity/${a.id}/evidence`);
  await page.getByRole('button',{name:'Upload evidence',exact:true}).click();
  await page.locator('#upload-purpose').selectOption('attendance');
  await page.locator('#upload-file').setInputFiles(pdfPath?{name:'synthetic-attendance.pdf',mimeType:'application/pdf',buffer:require('node:fs').readFileSync(pdfPath)}:{name:'synthetic-attendance.png',mimeType:'image/png',buffer:image});
  await page.getByRole('button',{name:'Upload',exact:true}).click();
  await page.locator('[data-work="evidence-detail"]').click();
  if(pdfPath)await page.route('**/attendance-pages/1',async route=>{await new Promise(resolve=>setTimeout(resolve,700));await route.continue();});
  await page.locator('[data-impact="prepare"]').click();
  await page.locator('#attendance-form').waitFor();
  if(pdfPath){
   assert.equal(await page.locator('#attendance-preview-status').isVisible(),true);
   assert((await page.locator('#attendance-preview-status').innerText()).includes('Converting PDF page 1'));
   await page.screenshot({path:'.test-runs/attendance-pdf-loading.png'});
   await page.locator('#attendance-preview-status').waitFor({state:'hidden'});
  }
  assert.equal(await page.locator('[data-attendance-export]').isDisabled(),true);
  // A model-shaped response is stored through the real preparation API.
  await page.route('**/api/files/*/process',async route=>{
   await new Promise(resolve=>setTimeout(resolve,1000));
   const current=await api(`/activities/${a.id}`),f=current.files[0];
   const table={sessions:[{label:'8/4',date:''},{label:'8/5',date:''}],columns_verified:false,identities_verified:false,rows:['A','B'].map((name,i)=>({name:'Example '+name,name_unclear:false,person_ref:'',participant_group:'Students',organization:'Example school',cells:[{state:'present',bbox:[.34,i?.6:.375,.66,i?.825:.6]},{state:i?'unclear':'present',bbox:[.66,i?.6:.375,.97,i?.825:.6]}]}))};
   if(pdfPath)table.rows.forEach((r,i)=>r.cells.forEach(c=>c.page=i+1));
   const updated=await api(`/files/${f.id}/preparation`,'PATCH',{purpose:'attendance',revision:f.preparation.revision,review_status:'pending_review',payload:{attendance_table:table}});
   await route.fulfill({json:{available:true,activity:updated,message:'Synthetic recognition complete'}});
  });
  page.once('dialog',d=>d.accept());
  await page.locator('#attendance-recognize').click();
  await page.locator('#attendance-job').waitFor({state:'visible'});
  assert.equal(await page.locator('#attendance-add-session').isDisabled(),true);
  await page.screenshot({path:'.test-runs/attendance-processing.png'});
  await page.locator('#attendance-message').filter({hasText:'Synthetic recognition complete'}).waitFor();
  assert.equal(await page.locator('#attendance-job').isVisible(),false);
  assert((await page.locator('#attendance-summary').innerText()).includes('Recorded attendances: 3'));
  await page.locator('.attendance-settings').nth(1).locator('summary').click();
  await page.locator('#attendance-only-unclear').check();
  assert.equal(await page.locator('[data-attendance-row-index]:visible').count(),1);
  await page.locator('[data-att-cell="1"][data-session-index="1"]').focus();
  assert.equal(await page.locator('#attendance-highlight').isVisible(),true);
  if(pdfPath){
   assert.equal(await page.locator('#attendance-page').inputValue(),'2');
   await page.locator('#attendance-preview').evaluate(img=>img.decode());
   await page.screenshot({path:'.test-runs/attendance-pdf-review.png'});
  }
  await page.screenshot({path:'.test-runs/attendance-review.png'});
  await page.locator('[data-att-cell="1"][data-session-index="1"]').selectOption('present');
  await page.locator('#attendance-only-unclear').uncheck();
  assert((await page.locator('#attendance-summary').innerText()).includes('Recorded attendances: 4'));
  await page.locator('[data-att-row="0"][data-att-key="person_ref"]').fill('R001');
  await page.locator('[data-att-row="1"][data-att-key="person_ref"]').fill('R002');
  await page.locator('#attendance-identities').check();
  assert((await page.locator('#attendance-summary').innerText()).includes('Unique participants: 2'));
  await page.locator('#attendance-columns').check();
  assert.equal(await page.locator('[data-attendance-export]').isEnabled(),true);
  await page.getByRole('button',{name:'Save draft',exact:true}).click();
  await page.locator('[data-work="evidence-detail"]').click();await page.locator('[data-impact="prepare"]').click();
  assert((await page.locator('#attendance-summary').innerText()).includes('Recorded attendances: 4'));
  await page.screenshot({path:'.test-runs/attendance-summary.png'});
  for(const width of [768,390]){
   await page.setViewportSize({width,height:950});
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'No page overflow '+width);
   await page.screenshot({path:`.test-runs/attendance-${width}.png`});
  }
  await page.setViewportSize({width:1440,height:1000});
  await page.locator('[data-attendance-export]').click();
  await page.locator('#attendance-form').waitFor({state:'hidden'});
  const result=await api(`/activities/${a.id}`);
  assert.deepEqual(result.records.map(r=>r.fields.participant_count),[2,2]);
  assert(result.records.every(r=>r.review_status==='pending_review'&&r.source.kind==='attendance'));
  assert(!JSON.stringify(result.records).includes('Example A'));
  assert.deepEqual(errors,[]);
  console.log('PASS: recognition review, source highlight, unresolved filter, counts, unique identifiers, draft persistence, mobile layout, pending Outputs without names.');
 }catch(e){if(page){console.error((await page.locator('body').innerText()).slice(-3500));await page.screenshot({path:'.test-runs/attendance-failure.png'});}throw e;}
 finally{if(browser)await browser.close();try{await fetch(base+'/__test_stop');}catch{}fixture.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});
