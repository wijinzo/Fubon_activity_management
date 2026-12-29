// Synthetic saved sign-in table; no client files and no AI calls.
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
  page=await browser.newPage({viewport:{width:1440,height:1000}});
  await page.addInitScript(()=>localStorage.setItem('activity-manager-lang','zh-TW'));
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  const api=async(path,method='GET',data)=>{const r=await page.request.fetch(base+'/api'+path,{method,data});assert(r.ok(),await r.text());return r.json();};
  const a=await api('/activities','POST',{activity_name:'合成兩日簽到測試'});
  const uploaded=await api(`/activities/${a.id}/files`,'POST',{name:'synthetic-signin.png',purpose:'attendance',content:'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aO9sAAAAASUVORK5CYII='});
  const file=uploaded.files[0];
  const table={sessions:[{label:'第一天',date:'2026-08-04'},{label:'第二天',date:'2026-08-05'}],columns_verified:true,identities_verified:false,rows:[{name:'',name_unclear:false,person_ref:'',participant_group:'合成參與者',organization:'',cells:[{state:'present',bbox:[]},{state:'present',bbox:[]}]}]};
  await api(`/files/${file.id}/preparation`,'PATCH',{purpose:'attendance',revision:file.preparation.revision,review_status:'pending_review',payload:{attendance_table:table}});
  await page.goto(base+`/#activity/${a.id}/evidence`);
  const open=async()=>{await page.locator('[data-work="evidence-detail"]').first().click();await page.locator('[data-impact="prepare"]').first().click();await page.locator('#attendance-form').waitFor();};
  await open();
  // Previously saved tables keep their old counting method until the user changes it.
  await page.locator('#attendance-identity-basis').selectOption('row');
  assert.equal(await page.inputValue('#att-total-count'),'2');
  assert.equal(await page.inputValue('#att-unique-count'),'1');
  assert(await page.locator('#att-unique-hint').isVisible());
  assert.equal(await page.locator('[data-att-key="person_ref"]').count(),0);
  await page.locator('#attendance-identities').check();
  assert((await page.locator('#attendance-result').innerText()).includes('不重複人數：1'));
  assert.equal(await page.inputValue('#att-unique-count'),'1');
  // Editing the counting method clears the old confirmation; no identity is guessed.
  await page.locator('#attendance-identity-basis').selectOption('identifier');
  assert.equal(await page.locator('#attendance-identities').isChecked(),false);
  assert.equal(await page.locator('[data-att-key="person_ref"]').count(),1);
  assert.equal(await page.locator('[data-attendance-export]').isDisabled(),false);
  await page.locator('#attendance-identity-basis').selectOption('row');
  await page.locator('#attendance-identities').check();
  await page.getByRole('button',{name:'儲存草稿',exact:true}).click();
  await page.locator('#attendance-form').waitFor({state:'hidden'});
  await open();
  assert.equal(await page.locator('#attendance-identities').isChecked(),true);
  assert((await page.locator('#attendance-result').innerText()).includes('不重複人數：1'));
  await page.getByText('檢查辨識明細',{exact:true}).click();
  await page.locator('#attendance-add-row').click();
  assert.equal(await page.locator('#attendance-identities').isChecked(),false);
  await page.locator('[data-remove-row="1"]').click();
  await page.locator('#attendance-identities').check();
  await page.setViewportSize({width:390,height:950});
  await page.waitForTimeout(400);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.screenshot({path:'.test-runs/attendance-multi-day-mobile.png'});
  await page.setViewportSize({width:1440,height:1000});
  await page.screenshot({path:'.test-runs/attendance-multi-day.png'});
  await page.locator('#attendance-columns').uncheck();
  await page.locator('#attendance-identities').uncheck();
  await page.getByRole('button',{name:'建立統計',exact:true}).click();
  await page.locator('#attendance-form').waitFor({state:'hidden'});
  const result=await api(`/activities/${a.id}`);
  assert.deepEqual(result.records.map(r=>r.fields.participant_count),[1,1]);
  assert.equal(result.files[0].preparation.participation_summary.unique_participants,1);
  await open();
  await page.fill('#att-unique-count','2');
  assert(await page.locator('#att-unique-hint').isHidden());
  await page.getByRole('button',{name:'更新統計',exact:true}).click();
  await page.locator('#attendance-form').waitFor({state:'hidden'});
  const updated=await api('/activities/'+a.id);
  assert.deepEqual(updated.records.map(r=>r.id).sort(),result.records.map(r=>r.id).sort());
  assert.equal(updated.files[0].preparation.participation_summary.unique_participants,2);
  assert.deepEqual(errors,[]);
  console.log('PASS: one person on two dates, explicit layout check, no manual identifiers, mode changes, draft persistence, mobile, per-date attendance export.');
 }catch(e){if(page){console.error((await page.locator('body').innerText()).slice(-2000));await page.screenshot({path:'.test-runs/attendance-multi-day-failure.png'});}throw e;}
 finally{if(browser)await browser.close();try{await fetch(base+'/__test_stop');}catch{}fixture.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});
