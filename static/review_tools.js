// Supplemental review tools keep the original tabs and record editors.
const reviewText=(zh,en)=>uiLang==='en'?en:zh;
const rt=reviewText;
const reviewSymbols={
  settings:'M3 7h5m4 0h9M3 17h9m4 0h5M8 7a2 2 0 1 0 4 0 2 2 0 1 0-4 0M12 17a2 2 0 1 0 4 0 2 2 0 1 0-4 0',
  matrix:'M3 3h7v6H3zM14 15h7v6h-7zM6.5 9v7a2 2 0 0 0 2 2H14M15 6h3v5',
  audit:'M13 20H4V3h12v5M8 8h4m-4 4h2m9 5 3 3m-2-6a4 4 0 1 1-8 0 4 4 0 0 1 8 0',
  checks:'M9 5H5v16h14V5h-4M9 3h6v4H9zM9 14l2 2 4-5',
  compare:'M3 5h7v14H3zM14 5h7v14h-7zM6 9h1m10 0h1M6 13h1m10 0h1',
};
const reviewIcon=k=>reviewSymbols[k]?`<svg aria-hidden="true" viewBox="0 0 24 24"><path d="${reviewSymbols[k]}"/></svg>`:'';
const reviewButton=(action,title,id='')=>`<button type="button" class="btn small" data-rt="${action}" data-id="${esc(id)}">${reviewIcon(action)}${esc(title)}</button>`;
const recordLink=(r,text=r.title)=>`<button type="button" class="cell-link" data-work="detail" data-id="${r.id}">${esc(text)}</button>`;
const duplicate=r=>r.issues.some(i=>i.kind==='duplicate');
const unresolved=f=>['needs_mapping','needs_setup','error'].includes(f.status);
const liveRows=()=>activity.records.filter(r=>!['excluded','integrated'].includes(r.review_status));
function reviewChecks(){
  const rows=liveRows(),files=activity.files.filter(unresolved);
  const entries=[
    [files.length,rt('檔案需設定或重試','Files needing setup or retry'),'evidence'],
    [rows.filter(duplicate).length,rt('疑似重複紀錄','Possible duplicates'),'duplicates'],
    [activity.summary.open_conflicts,rt('未解決的資料矛盾','Open conflicts'),'conflict'],
    [rows.filter(r=>r.citations_stale||r.document_sources_stale).length,rt('引用已變動','Changed citations'),'changed'],
    [rows.filter(r=>r.review_status==='pending_review').length,rt('待審核紀錄','Pending records'),'pending'],
    [activity.files.filter(f=>f.preparation?.purpose==='photo'&&f.preparation.review_status!=='confirmed').length,rt('照片說明未確認','Unconfirmed photos'),'evidence']
  ];
  return entries.filter(e=>e[0]);
}
function reviewOverview(){
  const checks=reviewChecks(),rows=liveRows(),n=rows.filter(r=>r.review_status==='confirmed').length;
  return `<section class="panel rt-panel"><div class="section-head"><h2>${rt('活動進度','Activity progress')}</h2>
    ${reviewButton('settings',rt('AI 與資料傳送','AI and data sharing'))}</div>
    <div class="rt-steps">${[['evidence',rt('整理來源','Sources'),activity.files.length-activity.files.filter(unresolved).length,activity.files.length],
    ['review',rt('審核紀錄','Review'),n,rows.length],['impact',rt('確認衝擊','Impact'),rows.filter(r=>r.category==='impact'&&r.review_status==='confirmed').length,rows.filter(r=>r.category==='impact').length]]
    .map(([tab,name,a,b])=>`<a href="#activity/${activity.id}/${tab}">${name}<strong>${b?a+' / '+b:rt('尚無資料','No entries')}</strong><progress max="${b||1}" value="${a}"></progress></a>`).join('')}
    <a href="#activity/${activity.id}/report">${label('report')}<strong>${checks.length?rt('查看待辦','Review checks'):rt('預覽','Preview')}</strong></a></div>
    <div class="actions"><a class="btn small" href="#activity/${activity.id}/impact">${reviewIcon('compare')} ${rt('衝擊逐句查核','Review impact sentences')}</a>${reviewButton('checks',rt('匯出前檢查','Export checks'))}<details class="sr-secondary"><summary>${rt('更多','More')}</summary>${reviewButton('matrix',rt('SROI 手動配對','Manual SROI links'))}</details></div></section>`;
}
function openChecks(){
 const checks=reviewChecks();
 openModal(rt('匯出前檢查','Export checks'),`<div class="rt-list rt-checklist">${checks.map(([n,title,key])=>`<div><span>${title} <b>${n}</b></span> ${reviewButton(key,rt('查看','Review'))}</div>`).join('')||rt('目前沒有待辦事項','No pending checks')}</div>`);
}
async function reviewExport(){
 const checks=reviewChecks();
 if(!checks.length)return true;
 return askConfirm(checks.map(([n,title])=>title+' × '+n).join(' · '),{ok:rt('繼續匯出','Export anyway')});
}
function traceMetric(key){
 const all=overviewScope==='all',seen=new Set();
 const category={participant_count:'outputs',total_person_hours:'inputs'}[key];
 const groups={confirmed:[],pending_review:[],other:[]};
 const unit=key==='participant_count'?rt('人次','visits'):category?rt('人時','person-hours'):rt('個單位','organizations');
 const entries=activity.records.filter(r=>(category?r.category===category:r.category!=='observations')&&present(r.fields[key]));
 // Attribute a shared organization to its confirmed row even when a pending row was imported first.
 const order={confirmed:0,pending_review:1};
 entries.sort((a,b)=>(order[a.review_status]??2)-(order[b.review_status]??2));
 for(const r of entries){
   const v=r.fields[key];
   const why=!['confirmed','pending_review'].includes(r.review_status)?label(r.review_status):
     !r.report_actual&&(category||!all)?rt('未納入實績','Outside actuals'):
     category&&r.source.kind==='manual_count'&&r.source.approx?rt('概估','Approximate'):
     category&&typeof v!=='number'?rt('非數值','Non-numeric'):!category&&seen.has(v)?rt('同名單位已計入','Already counted'):'';
   if(!why)seen.add(v);
   groups[why?'other':r.review_status].push({r,v,why});
 }
 const sections=Object.entries(groups).map(([status,rows])=>{
   if(!rows.length)return '';
   const other=status==='other',included=!other&&(all||status==='confirmed');
   const title=other?rt('其他未計入紀錄','Other excluded entries'):label(status);
   const total=other?'':fmtNumber(category?rows.reduce((n,item)=>n+item.v,0):rows.length)+' '+unit;
   return `<h3 class="metric-group" data-status="${status}"><span>${title}</span><strong>${total}</strong></h3>${rows.map(({r,v,why})=>
    `<div class="metric-entry"><div>${recordLink(r)}<strong>${esc(v)}</strong></div><small>${esc([r.source_label,r.source.sheet_name,r.source.row_number].filter(present).join(' · '))} · ${why?(why===label(r.review_status)?why:label(r.review_status)+' · '+why):included?rt('已計入','Included'):rt('尚未計入','Not included yet')}</small></div>`
   ).join('')}`;
 }).join('');
 openModal(label(key),`<p>${all?t('ws.scope_all_label'):t('ws.confirmed_records_only')}</p><div class="rt-list metric-breakdown">${sections||rt('沒有紀錄','No records')}</div>`);
}
function projectTrends(p){
 const months=new Map(),years=new Map();
 const amounts=(list)=>{
   const totals=new Map();
   for(const a of list)for(const [unit,n] of Object.entries(a.amounts||{}))totals.set(unit,(totals.get(unit)||0)+n);
   return [...totals].map(([unit,n])=>esc(unit||rt('未註明幣別','Unspecified currency'))+' '+fmt(n)).join(' · ');
 };
 const perVisit=a=>{
   if(!a.participant_attendances)return '';
   return Object.entries(a.amounts||{}).filter(([unit])=>unit).map(([unit,n])=>' · '+esc(unit)+' '+fmt(n/a.participant_attendances)+rt('／人次',' / visit')).join('');
 };
 for(const a of p.activities){
   const month=a.activity_date?.slice(0,7)||rt('日期未填','Undated');
   if(!months.has(month))months.set(month,[]);
   months.get(month).push(a);
   const year=a.activity_date?month.slice(0,4):month;
   if(!years.has(year))years.set(year,[]);
   years.get(year).push(a);
 }
 const sum=(list,key)=>{const v=list.map(a=>a[key]).filter(Number.isFinite);return v.length?fmt(v.reduce((a,b)=>a+b,0)):'—';};
 return `<section class="panel rt-panel"><h2>${rt('年度與每月成果比較','Annual and monthly comparison')}</h2><p class="muted">${rt('依活動開始月份統計已確認實績。人次包含重複參與。','Confirmed totals by start month. Attendance includes repeat visits.')}</p>
 <div class="rt-list">${[...years].sort(([a],[b])=>b.localeCompare(a)).map(([y,list])=>`<div><strong>${esc(y)} · ${list.length} ${t('shell.activities')}</strong> · ${sum(list,'participant_attendances')} ${rt('人次','visits')} · ${sum(list,'personnel_hours')} ${rt('人時','person-hours')} ${amounts(list)}</div>`).join('')}
 ${[...months].sort(([a],[b])=>b.localeCompare(a)).map(([m,list])=>`<details><summary>${esc(m)} · ${list.length} ${t('shell.activities')} · ${sum(list,'participant_attendances')} ${rt('人次','visits')} · ${sum(list,'personnel_hours')} ${rt('人時','person-hours')}</summary>${list.map(a=>`<a href="#activity/${a.id}/overview">${esc(a.activity_name)} · ${fmt(a.participant_attendances)} ${rt('人次','visits')} · ${fmt(a.personnel_hours)} ${rt('人時','person-hours')} ${amounts([a])}${perVisit(a)}</a>`).join('')}</details>`).join('')}</div></section>`;
}
function openMatrix(id){
 const outcomes=liveRows().filter(r=>r.category==='impact'&&!r.source.survey);
 const options=liveRows().filter(r=>r.category!=='impact');
 const row=outcomes.find(r=>r.id===id)||outcomes[0];
 const title=rt('SROI 證據對照','SROI evidence map');
 if(!row){openModal(title,`<p>${rt('先建立一筆衝擊，再選擇相關的利害關係人、投入與產出。','Create an impact entry to link stakeholders, inputs and outputs.')}</p>${reviewButton('impact',label('impact'))}`);return;}
 const links=activity.evidence_sets[row.id],selected=new Set((links?.ids||[]).filter(id=>options.some(r=>r.id===id)));
 openModal(title,`<div class="rt-panel"><label>${rt('選擇衝擊','Select impact')}<select id="rt-outcome">${outcomes.map(r=>`<option value="${r.id}" ${row===r?'selected':''}>${esc(r.title)}</option>`).join('')}</select></label>
 <div class="rt-outcome-summary">${badge(row.review_status)}<p>${esc(row.fields.evaluation_notes||row.title)}</p>${recordLink(row,rt('查看明細','Details'))}</div>
 ${links?.changed.length?`<p role="alert">${rt('有相關資料已變動或移除，請重新核對。','Linked data changed or was removed. Review before saving.')}</p>`:''}
 <details><summary>${rt('已連結的紀錄與引用','Linked records and citations')} · ${selected.size+(row.citations||[]).length}</summary>
 <div class="rt-list">${options.filter(r=>selected.has(r.id)).map(r=>`<div>${label(r.category)} · ${recordLink(r)}<small>${esc(r.source_label)}</small></div>`).join('')}
 ${(row.citations||[]).map(c=>`<div>${esc(c.title)} · ${esc(c.location)}<small>${esc(c.text||c.quote)}</small></div>`).join('')}</div></details>
 <p class="muted">${rt('勾選相關紀錄。配對不會變更原始引用或審核狀態。','Select related records. Links leave citations and review status unchanged.')}</p>
 <input id="rt-filter" type="search" placeholder="${rt('搜尋標題、來源或欄位','Search titles, sources or fields')}">
 <div id="rt-groups" class="actions"></div><div class="rt-list" id="rt-members"></div>
 <div class="modal-actions">${reviewButton('compare',rt('核對成果原文','Check a claim'),row.id)}<button class="btn primary" id="rt-save">${rt('儲存配對','Save links')}</button></div></div>`);
 let category='stakeholders';
 function draw(){
   const q=$('#rt-filter').value.toLowerCase();
   $('#rt-groups').innerHTML=['stakeholders','inputs','outputs','observations'].map(k=>`<button aria-pressed="${category===k}" class="btn small ${category===k?'primary':''}" data-group-tab="${k}">${label(k)} · ${options.filter(r=>r.category===k&&selected.has(r.id)).length}</button>`).join('');
   const matches=options.filter(r=>r.category===category&&[r.title,r.source_label,...Object.values(r.fields)].join(' ').toLowerCase().includes(q)).sort((a,b)=>Number(selected.has(b.id))-Number(selected.has(a.id)));
   $('#rt-members').innerHTML=matches.map(r=>`<div><label class="inline-check"><input type="checkbox" value="${r.id}" ${selected.has(r.id)?'checked':''}>${esc(r.title)} ${badge(r.review_status)} ${r.fields.data_nature==='planned'?label('planned'):''}</label><small>${esc(r.source_label)} · ${esc(Object.values(r.fields).filter(v=>v!=null&&v!=='').join(' · ').slice(0,140))}</small>${recordLink(r,rt('明細','Details'))}</div>`).join('')||rt('沒有符合的紀錄','No matching records');
 }
 draw();
 $('#rt-filter').oninput=draw;
 $('#rt-groups').onclick=e=>{if(e.target.dataset.groupTab){category=e.target.dataset.groupTab;draw();}};
 $('#rt-members').onchange=e=>{const b=e.target; b.checked?selected.add(b.value):selected.delete(b.value);draw();};
 $('#rt-outcome').onchange=async e=>{
   const old=links?.ids||[];
   if((old.length!==selected.size||old.some(k=>!selected.has(k)))&&!await askConfirm(rt('捨棄尚未儲存的配對？','Discard unsaved links?'))){e.target.value=row.id;return;}
   openMatrix(e.target.value);
 };
 $('#rt-save').onclick=async()=>{try{activity=await api('/activities/'+activity.id+'/evidence-set','POST',{outcome:row.id,ids:[...selected]});modal.close();renderWorkspace();toast(rt('已儲存配對','Links saved'));}catch(e){toast(e.message);}};
}
async function compareClaim(id){
 const r=activity.records.find(x=>x.id===id),base='/activities/'+activity.id;
 const sources=(await api(base+'/impact-sources')).sources.filter(s=>s.review_status==='confirmed');
 const claim=r.fields.evaluation_notes||r.title;
 const title=rt('核對成果原文','Check a claim');
 if(!sources.length){openModal(title,rt('尚無已確認來源。請先核對來源。','Confirm a source first.'));return;}
 const cited=new Set((r.citations||[]).map(c=>c.key));
 sources.sort((a,b)=>Number(cited.has(b.key))-Number(cited.has(a.key)));
 openModal(title,`<div class="rt-panel"><label>${rt('保留要核對的一句原文','Keep one exact sentence')}<textarea id="rt-claim" rows="3">${esc(claim)}</textarea></label>
 <label>${rt('選取已確認來源','Choose confirmed evidence')}<select id="rt-source">${sources.map((s,i)=>`<option value="${i}">${cited.has(s.key)?rt('已引用 · ','Cited · '):''}${esc(s.title)} · ${esc(s.location)} · ${esc(s.text.slice(0,48))}</option>`).join('')}</select></label>
 <label>${rt('保留要比對的連續原文，最多 1,800 字元','Keep a continuous passage up to 1,800 characters')}<textarea id="rt-passage" rows="6"></textarea></label>
 <button class="btn primary" id="rt-preview">${rt('預覽遮蔽結果','Preview masked text')}</button></div>`);
 const update=()=>$('#rt-passage').value=sources[$('#rt-source').value].text.slice(0,1800);
 update();$('#rt-source').onchange=update;
 $('#rt-preview').onclick=async()=>{
   const s=sources[$('#rt-source').value],body={outcome:id,key:s.key,fingerprint:s.fingerprint,claim:$('#rt-claim').value.trim(),passage:$('#rt-passage').value.trim()};
   try{const preview=await api(base+'/claim-preview','POST',body);showChecks(base,[{...body,preview}]);}catch(e){toast(e.message);}
 };
}
function importRows(resolved=false){
 return liveRows().filter(r=>r.import_check?.flags.length && r.import_check.resolved===resolved);
}
function findingText(finding){
 return {
  related:rt('原文有相關內容，請確認對象與範圍。','Related text found. Check the group and scope.'),
  narrower:rt('原文支持的範圍可能較小，請比較用詞與計算口徑。','The source may support a narrower claim. Compare wording and units.'),
  contrary:rt('兩邊說法可能不同，請核對原始紀錄。','The statements may disagree. Check the original entry.'),
  abstain:rt('這段文字無法判定，請查閱其他來源。','Inconclusive. Check another source.')
 }[finding];
}
function importResults(r){
 return r.import_check.results.map(v=>`<div class="import-result"><small>${v.index===-1?rt('已人工核對','Manually reviewed'):rt('AI 比對','AI comparison')+' · '+(v.index+1)} · ${esc(v.date)}</small>
 ${v.finding?`<div>${findingText(v.finding)}</div>`:''}${v.quote?`<blockquote>${esc(v.quote)}</blockquote>${esc(v.question)}`:''}</div>`).join('');
}
function importPanel(){
 const pending=importRows(), done=importRows(true);
 const row=r=>`<article class="import-row"><div>${recordLink(r)} ${badge(r.review_status)}</div>
 <small>${esc(r.source_label)}</small>
 <ul class="hint-list">${r.import_check.flags.map(flag=>`<li>${esc(flag)}</li>`).join('')}</ul>
 ${importResults(r)}
 <div class="actions">${recordLink(r,rt('查看明細','Details'))}
 ${!r.import_check.resolved&&r.check_version&&activity.ai_mode!=='offline'?reviewButton('audit',rt('預覽 AI 比對','Preview AI comparison'),r.id):''}
 ${reviewButton('resolve-import',r.import_check.resolved?rt('重新核對','Reopen'):rt('標記已核對','Mark reviewed'),r.id)}</div></article>`;
 return `<div class="import-review"><p class="muted">${rt('系統在本機篩選疑點。標記已核對只會收起疑點，紀錄的審核狀態維持不變。','Checked locally. Marking a discrepancy reviewed leaves record approval unchanged.')}</p>
 ${pending.map(row).join('')||`<p class="empty-state">${rt('目前沒有待核對的匯入疑點。','No outstanding import discrepancies.')}</p>`}
 ${done.length?`<details><summary>${rt('已核對','Reviewed')} · ${done.length}</summary>${done.map(row).join('')}</details>`:''}</div>`;
}
async function auditImports(id){
 const base='/activities/'+activity.id;
 const {items,extra}=await api(base+'/claim-preview','POST',{rows:[id]});
 if(!items.length)throw Error(rt('找不到合適長度的原文，請查看紀錄明細。','No suitable passage. Review the record details.'));
 if(extra&&!await askConfirm(rt(`另有 ${extra} 段原文未納入。繼續預覽？`,`${extra} additional passages omitted. Continue?`)))return;
 showChecks(base,items.map(i=>({outcome:i.id,index:i.index,version:i.version,preview:i.preview})));
}
function showChecks(base,jobs){
 openModal(rt('原文比對','Compare evidence'),`<p>${rt('僅將下方每組文字分別送至 OpenAI。遮蔽可能不完整，請先檢查。','Only the pairs below go to OpenAI, separately. Check masking before sending.')}</p><div class="rt-list" id="rt-jobs">${jobs.map((j,i)=>`<div><header><strong>${i+1} · ${rt('待核對','Check')}</strong><small>${esc(activity.records.find(r=>r.id===j.outcome)?.source_label)}</small></header><dl><dt>${rt('匯入內容','Entry')}</dt><dd>${esc(j.preview.claim)}</dd><dt>${rt('來源原文','Source')}</dt><dd>${esc(j.preview.passage)}</dd></dl><section aria-live="polite"></section></div>`).join('')}</div>
 <div class="modal-actions"><span id="rt-progress"></span><button id="rt-run" class="btn primary">${rt('送出比對','Send for review')} · ${jobs.length}</button></div>`);
 const panel=$('#rt-jobs'),run=$('#rt-run'),progress=$('#rt-progress');
 let done=0;
 async function check(j,i){
   const area=panel.children[i].querySelector('section');
   area.className='';area.textContent=rt('比對中…','Checking…');
   try{
     const result=await api(base+'/claim-review','POST',{...j,consent:true});
     const r=activity.records.find(r=>r.id===j.outcome);
     area.className='rt-finding';
     panel.children[i].querySelector('header strong').textContent=(i+1)+' · '+rt('已比對','Reviewed');
     area.innerHTML=`<strong>${findingText(result.finding)}</strong>${result.quote?`<blockquote>${esc(result.quote)}</blockquote><p>${esc(result.question)}</p>`:''}${r?recordLink(r,rt('查看紀錄','View entry')):''}`;
     if(j.version && r?.import_check && r.check_version===j.version){
       const results=r.import_check.results.filter(v=>v.index!==j.index);
       results.push({...result,index:j.index,date:rt('已儲存','Saved')});
       r.import_check.results=results;
       renderWorkspace();
     }
     done++;
   }catch(e){
     area.className='rt-failed';
     panel.children[i].querySelector('header strong').textContent=(i+1)+' · '+rt('比對失敗','Failed');
     area.innerHTML=`<p>${esc(e.message)}</p><button class="btn small">${rt('重試此筆','Retry this item')}</button>`;
     area.querySelector('button').onclick=()=>check(j,i);
   }
   progress.textContent=rt('完成 ','Completed ')+done+' / '+jobs.length;
 }
 run.onclick=async()=>{run.disabled=true;for(const [i,j] of jobs.entries()){if(!panel.isConnected||!modal.open)break;await check(j,i);}run.hidden=true;};
}
async function aiSettings(){
 const settings=await api('/ai-settings');
 openModal(rt('AI 與資料傳送','AI and data sharing'),`<div class="rt-panel"><p>${rt('套用於本機資料庫。上傳時可分別選擇照片、文件及表格。','Applies to this local database. Choose photo, document and spreadsheet options separately at upload.')}</p>
 <select id="rt-mode">${[['offline',rt('離線，阻擋外部 AI','Offline · block external AI')],['ask',rt('上傳時自行勾選（預設）','Opt in per upload (default)')],['auto',rt('上傳時預選 AI 處理','Preselect AI at upload')]].map(([k,v])=>`<option value="${k}" ${settings.mode===k?'selected':''}>${v}</option>`).join('')}</select>
 <button id="rt-mode-save" class="btn primary">${rt('儲存設定','Save settings')}</button>
 ${settings.totals.length?`<details><summary>${rt('依活動與模型估算用量費用','Estimate usage cost by activity and model')}</summary>
 <p>${rt('輸入每百萬 tokens 的輸入與輸出單價。只計有回報用量的請求，未計快取折扣與音訊。','Enter input and output rates per million tokens. Excludes unreported usage, cache discounts and audio.')}</p>
 ${settings.totals.map(s=>`<div class="rt-cost"><strong>${esc(s.activity_name||'—')} · ${esc(s.model)}</strong><label>${rt('輸入','Input')} · ${s.incoming}<input type="number" min="0" step="any"></label><label>${rt('輸出','Output')} · ${s.outgoing}<input type="number" min="0" step="any"></label><output>—</output></div>`).join('')}</details>`:''}
 <h3>${rt('最近 50 次服務回應','Last 50 service responses')}</h3><div class="rt-list">${settings.events.map(e=>`<div>${esc(fmtDateTime(e.time))} · ${esc(e.service)} · ${esc(e.model)} · ${e.tokens??'—'} tokens<small>${esc(e.activity_name)} ${esc(e.name||e.operation)}</small></div>`).join('')||rt('尚無紀錄','No usage recorded')}</div></div>`);
 modal.querySelectorAll('.rt-cost').forEach((el,i)=>el.oninput=()=>{
   const [a,b]=[...el.querySelectorAll('input')].map(x=>x.valueAsNumber),s=settings.totals[i];
   el.querySelector('output').textContent=a>=0&&b>=0?rt('估算費用 ','Estimate ')+((s.incoming*a+s.outgoing*b)/1e6).toFixed(6):'—';
 });
 $('#rt-mode-save').onclick=async()=>{try{activity.ai_mode=(await api('/ai-settings','PATCH',{mode:$('#rt-mode').value})).mode;modal.close();toast(rt('設定已儲存','Settings saved'));}catch(e){toast(e.message);}};
}
function duplicatesPanel(){
 const records=liveRows().filter(duplicate);
 openModal(rt('疑似重複','Possible duplicates'),`<div class="rt-list rt-duplicates">${records.sort((a,b)=>a.duplicate_group.localeCompare(b.duplicate_group)).map(r=>`<div>${recordLink(r)} ${badge(r.review_status)}<small>${esc(r.source_label)} · ${esc(Object.values(r.fields).filter(v=>v!=null&&v!=='').join(' · ').slice(0,100))}</small><div class="actions">${reviewButton('separate',t('ws.keep_separate'),r.id)} ${reviewButton('exclude',rt('排除此筆','Exclude this row'),r.id)}</div></div>`).join('')||rt('已完成核對','Review complete')}</div>`);
}
document.addEventListener('click',async e=>{
 const b=e.target.closest('[data-rt]');if(!b)return;
 const {rt:action,id}=b.dataset;
 try{
   if(action==='settings')return await aiSettings();
   if(action==='checks')return openChecks();
   if(action==='matrix')return openMatrix(id);
   if(action==='compare')return await compareClaim(id);
   if(action==='audit')return await auditImports(id);
   if(action==='resolve-import'){
     const check=activity.records.find(r=>r.id===id).import_check;
     const base='/activities/'+activity.id;
     const updated=await api(base+'/import-decision','POST',{outcome:id,version:check.version,resolved:!check.resolved});
     if(activity?.id===updated.id){activity=updated;renderWorkspace();}
     return;
   }
   if(action==='duplicates')return duplicatesPanel();
   if(action==='changed')return openModal(rt('引用已變動','Changed citations'),liveRows().filter(r=>r.citations_stale||r.document_sources_stale).map(recordLink).join('<br>'));
   if(['exclude','separate'].includes(action)){
     if(!await askConfirm(b.textContent+' · '+activity.records.find(r=>r.id===id).title+'?'))return;
     activity=action==='exclude'?await api('/activities/'+activity.id+'/exclude','POST',{record_ids:[id]}):await api('/records/'+id+'/keep-separate','POST',{});
     renderWorkspace();duplicatesPanel();return;
   }
   if(['pending','conflict','impact','evidence'].includes(action)){
     modal.close();const review=['pending','conflict'].includes(action);
     if(review)reviewQueue=action;
     location.hash='activity/'+activity.id+'/'+(review?'review':action);return;
   }
   traceMetric(action);
 }catch(error){toast(error.message);}
});
