'use strict';
const $ = s => document.querySelector(s);
// Keep the input node intact while an IME candidate (Zhuyin/Pinyin/etc.) is being composed.
function bindSearchInput(input,apply){
  if(!input)return;
  let composing=false,last=input.value;
  const commit=()=>{if(input.value===last)return;last=input.value;apply(input.value);};
  input.addEventListener('compositionstart',()=>{composing=true;});
  input.addEventListener('compositionend',()=>{composing=false;commit();});
  input.addEventListener('input',event=>{if(!composing&&!event.isComposing)commit();});
}
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
// Compatibility objects: labels now come from the catalog (label.* keys in i18n.js).
const LABELS = {};
const VALUE_LABELS = {};
const label = s => hasMessage('label.'+s) ? t('label.'+s) : activity?.field_labels?.[s] || s.replaceAll('_', ' ').replace(/\b\w/g, c => c.toUpperCase());
const sampleText = value => value;
const displayValue = (key, value, demo=false) => ['personnel_type','contribution_stage','evaluation_method','data_nature'].includes(key) && hasMessage('label.'+value) ? label(value) : sampleText(value,demo);
// The server translates source labels and file warnings (X-Lang); kept so callers do not change.
const sourceText = value => value;
const recordSourceLabel = record => record.source_label || record.source?.label;
const paths = {
  archive:'M3 3h18v5H3zM5 8v13h14V8M9 12h6',
  plus:'M12 5v14M5 12h14', arrow:'M5 12h14m-5-5 5 5-5 5', back:'M19 12H5m5-5-5 5 5 5',
  file:'M14 2H5v20h14V7l-5-5Zm0 0v5h5M8 12h8M8 16h8', folder:'M3 7V4h6l2 3h10v13H3V7Z',
  upload:'M12 16V3m-5 5 5-5 5 5M4 14v7h16v-7', search:'M21 21l-5-5M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0',
  check:'m5 12 4 4L19 6', review:'M12 7v6m0 4v1M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20',
  image:'M3 3h18v18H3V3Zm0 14 5-5 4 4 3-3 6 6M15 7h.01', download:'M12 3v13m-5-5 5 5 5-5M4 17v4h16v-4',
  edit:'m16 3 5 5L8 21H3v-5L16 3Zm-3 3 5 5', trash:'M4 7h16M9 7V4h6v3m3 0-1 14H7L6 7m4 4v6m4-6v6', people:'M16 21v-3c0-3-12-3-12 0v3M10 3a4 4 0 1 0 0 8 4 4 0 0 0 0-8m8 10c3 0 4 2 4 4v4',
};
const icon = name => `<svg aria-hidden="true" viewBox="0 0 24 24" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name] || paths.file}"/></svg>`;
const main = $('#main');
applyStaticI18n();
$('.skip').addEventListener('click', e => {e.preventDefault(); main.focus(); main.scrollIntoView({block:'start'});});
const sidebarToggle = $('#sidebar-toggle');
function setSidebarCollapsed(collapsed,remember=true) {
  document.body.classList.toggle('sidebar-collapsed',collapsed);
  sidebarToggle.setAttribute('aria-expanded',String(!collapsed));
  sidebarToggle.setAttribute('aria-label',collapsed?t('shell.expand'):t('shell.collapse'));
  sidebarToggle.title=collapsed?t('shell.expand'):t('shell.collapse');
  if(remember)try{localStorage.setItem('activity-manager-sidebar-collapsed',String(collapsed));}catch{}
}
let initialSidebarCollapsed=false;
try{initialSidebarCollapsed=localStorage.getItem('activity-manager-sidebar-collapsed')==='true';}catch{}
setSidebarCollapsed(initialSidebarCollapsed,false);
sidebarToggle.addEventListener('click',()=>setSidebarCollapsed(!document.body.classList.contains('sidebar-collapsed')));
const modal = $('#modal');
// The app's own confirmation (replaces the browser's confirm()): a second dialog above any open one.
// Resolves true on the confirm button, false on Cancel / Esc.
function askConfirm(message,{ok=t('common.confirm'),danger=false}={}){
  let ask=document.getElementById('ask-dialog');
  if(!ask){ask=document.createElement('dialog');ask.id='ask-dialog';ask.className='ask-dialog';ask.setAttribute('aria-labelledby','ask-text');document.body.appendChild(ask);}
  ask.innerHTML=`<p id="ask-text"></p><div class="modal-actions"><button type="button" class="btn" data-ask="no">${t('common.cancel')}</button><button type="button" class="btn ${danger?'danger':'primary'}" data-ask="yes"></button></div>`;
  ask.querySelector('#ask-text').textContent=message;ask.querySelector('[data-ask="yes"]').textContent=ok;
  return new Promise(resolve=>{
    const done=value=>{ask.onclick=ask.oncancel=null;if(ask.open)ask.close();resolve(value);};
    ask.onclick=e=>{const b=e.target.closest('[data-ask]');if(b){e.stopPropagation();done(b.dataset.ask==='yes');}};
    ask.oncancel=e=>{e.preventDefault();done(false);};
    ask.showModal();ask.querySelector('[data-ask="yes"]').focus();
  });
}
let activity = null, activities = [], currentCategory = 'stakeholders', routeGeneration = 0;
const expandedGroupKeys = new Set();
const groupsToOpen = new Set();
const selectedRecordIds = new Set();
let toastTimer;
const definitions = {
  stakeholders: {fields:{personnel_type:'text', personnel_role:'text', participant_group:'text', organization_name:'text', audience:'text', content_description:'long', data_nature:'text'}},
  inputs:{fields:{contribution_stage:'text', personnel_type:'text', personnel_role:'text', personnel_count:'integer', working_hours:'number', total_person_hours:'number', resource_item:'text', resource_quantity:'number', resource_unit:'text', financial_amount:'number', currency:'text', content_description:'long', data_nature:'text'}},
  outputs:{fields:{participant_group:'text', organization_name:'text', participant_count:'integer', activity_duration_hours:'number', unique_participant_count:'integer', registration_count:'integer', response_count:'integer', session_count:'integer', output_item:'text', output_quantity:'number', output_unit:'text', content_description:'long', data_nature:'text'}},
  impact:{fields:{evaluation_method:'text', quantitative_results:'long', evaluation_notes:'long', evidence_reference:'text'}},
  observations:{fields:{content_description:'long'}}
};

// Built-in fields plus the current activity's project-level shared fields.
const categoryFields = category => ({...definitions[category].fields, ...Object.fromEntries((activity?.custom_fields||[]).filter(f=>f.category===category).map(f=>[f.key,f.field_type]))});

async function api(path, method='GET', body) {
  let response;
  try { response = await fetch('/api' + path, {method, headers: body !== undefined ? {'Content-Type':'application/json', 'X-Lang':uiLang} : {'X-Lang':uiLang}, body: body !== undefined ? JSON.stringify(body) : undefined}); } catch { throw new Error(t('common.error_connect')); }
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || t('common.error_generic'));
  return result;
}
function toast(text) { clearTimeout(toastTimer); $('#toast').textContent=text; $('#toast').hidden=false; toastTimer=setTimeout(()=>$('#toast').hidden=true,5500); }
function badge(status) { const classes={pending_review:'amber',confirmed:'green',awaiting_adapter:'amber',needs_review:'amber',error:'red'};const text=label(status),cls=classes[status]||'';return `<span class="badge ${cls}">${text}</span>`; }
function openModal(title,content) { formDraftClose(); $('#modal-content').innerHTML=`<div class="modal-head"><h2 id="modal-title">${esc(title)}</h2><button class="close-btn" data-action="close-modal" aria-label="${esc(t('common.close_dialog'))}">×</button></div>${content}`;if(!modal.open)modal.showModal(); formDraftOpen(title); }
// Unsaved typing in any dialog is kept in this browser and offered back when the same dialog opens again
// (same activity, title and starting values). Only typed fields are kept (text, numbers, dates, text areas,
// editable text): selects and checkboxes can trigger actions, so they are left alone. Restoring sends `input` events
// so each editor picks the values up as if typed. Dialogs marked data-no-draft keep their own drafts.
const FORM_DRAFT='fieldnote-form:',FORM_DRAFT_DAYS=14;
const formDraft={key:null,base:null,title:'',timer:null,submitted:false,ready:false};
function formDraftFields(){
  return [...$('#modal-content').querySelectorAll('input,textarea,[contenteditable="true"]')].filter(el=>!el.closest('[data-no-draft]')&&!el.disabled&&!el.readOnly
    &&(el.tagName!=='INPUT'||/^(text|number|date|email|url|tel|time|datetime-local|month|search)$/.test(el.type||'text')));
}
function formDraftSnapshot(){
  const seen=new Map(),out={};
  for(const el of formDraftFields()){
    const id=`${el.tagName}|${el.id}|${el.name||''}|${Object.entries(el.dataset).map(([k,v])=>k+'='+v).join('&')}`;
    const n=seen.get(id)||0;seen.set(id,n+1);out[id+'#'+n]=el.isContentEditable?el.innerHTML:el.value;
  }
  return out;
}
function formDraftHash(text){let h=5381;for(let i=0;i<text.length;i++)h=((h*33)^text.charCodeAt(i))>>>0;return h.toString(36);}
function formDraftRead(key){try{return JSON.parse(localStorage.getItem(key)||'null');}catch(_){return null;}}
function formDraftBaseline(){
  if(formDraft.base||!modal.open)return;
  const base=formDraftSnapshot();if(!Object.keys(base).length)return;
  // The key ties a draft to this exact dialog: activity, title, the text it shows (file or record names) and starting values.
  const shown=($('#modal-content').innerText||'').replace(/\s+/g,' ').slice(0,4000);
  formDraft.base=base;formDraft.key=FORM_DRAFT+(typeof activity!=='undefined'&&activity?.id||'-')+':'+formDraftHash(formDraft.title+'\n'+shown+'\n'+JSON.stringify(base));
  const saved=formDraftRead(formDraft.key);if(!saved?.values)return;
  const bar=document.createElement('div');bar.className='form-draft-bar';bar.dataset.noDraft='';bar.setAttribute('role','status');
  bar.innerHTML=`<span>${esc(t('draft.found',{time:new Date(saved.saved_at).toLocaleString()}))}</span><button type="button" class="btn small primary" data-draft="restore">${esc(t('draft.restore'))}</button><button type="button" class="btn small" data-draft="discard">${esc(t('draft.discard'))}</button>`;
  $('#modal-content .modal-head')?.after(bar);
}
function formDraftRestore(values){
  for(const [id,value] of Object.entries(values)){
    const seen=new Map();
    for(const el of formDraftFields()){
      const base=`${el.tagName}|${el.id}|${el.name||''}|${Object.entries(el.dataset).map(([k,v])=>k+'='+v).join('&')}`;
      const n=seen.get(base)||0;seen.set(base,n+1);
      if(base+'#'+n!==id)continue;
      if(el.isContentEditable)el.innerHTML=value;else el.value=value;
      el.dispatchEvent(new Event('input',{bubbles:true}));break;
    }
  }
}
function formDraftWrite(){
  clearTimeout(formDraft.timer);formDraft.timer=null;
  if(!formDraft.key||!formDraft.base)return;
  const now=formDraftSnapshot(),values={};
  for(const [id,value] of Object.entries(now))if(value!==formDraft.base[id])values[id]=value;
  try{Object.keys(values).length?localStorage.setItem(formDraft.key,JSON.stringify({saved_at:new Date().toISOString(),title:formDraft.title,values})):localStorage.removeItem(formDraft.key);}catch(_){}
}
function formDraftOpen(title){formDraft.title=String(title||'');formDraft.base=null;formDraft.key=null;formDraft.submitted=false;formDraft.ready=false;
  setTimeout(()=>{formDraft.ready=true;formDraftBaseline();},250);}
function formDraftClose(){
  if(formDraft.timer)formDraftWrite();
  // A successful submit closes the dialog without an error showing: its draft is done.
  if(formDraft.key&&formDraft.submitted&&!$('#modal-content #form-error')?.textContent)try{localStorage.removeItem(formDraft.key);}catch(_){}
  formDraft.key=null;formDraft.base=null;
}
modal.addEventListener('focusin',()=>{if(formDraft.ready)formDraftBaseline();});
modal.addEventListener('pointerdown',()=>{if(formDraft.ready)formDraftBaseline();},true);
modal.addEventListener('input',e=>{if(!e.isTrusted||e.target.closest('[data-no-draft]'))return;formDraftBaseline();clearTimeout(formDraft.timer);formDraft.timer=setTimeout(formDraftWrite,500);});
modal.addEventListener('submit',()=>{formDraft.submitted=true;if(formDraft.timer)formDraftWrite();},true);
modal.addEventListener('close',formDraftClose);
modal.addEventListener('click',e=>{
  const b=e.target.closest('[data-draft]');if(!b)return;
  const saved=formDraftRead(formDraft.key);b.closest('.form-draft-bar').remove();
  if(b.dataset.draft==='restore'&&saved?.values){formDraftRestore(saved.values);formDraftWrite();toast(t('draft.restored'));}
  else{try{localStorage.removeItem(formDraft.key);}catch(_){}}
});
window.addEventListener('pagehide',()=>{if(formDraft.timer)formDraftWrite();});
// Old drafts are dropped after two weeks.
try{for(let i=localStorage.length-1;i>=0;i--){const key=localStorage.key(i);if(!key?.startsWith(FORM_DRAFT))continue;const d=formDraftRead(key);if(!d||Date.now()-Date.parse(d.saved_at)>FORM_DRAFT_DAYS*864e5)localStorage.removeItem(key);}}catch(_){}
const actionsFooter = text => `<p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button class="btn" type="button" data-action="close-modal">${t('common.cancel')}</button><button class="btn primary" type="submit">${text}</button></div>`;
const field = (key,value='',type='text',required=false) => `<div class="form-field"><label for="f-${esc(key)}">${label(key)}${required?' *':''}</label>${key==='data_nature'?`<select id="f-data_nature" name="data_nature">${['actual','planned','unclear'].map(v=>`<option value="${v}" ${v===(value||'actual')?'selected':''}>${t('label.'+v)}</option>`).join('')}</select>`:type==='long'?`<textarea id="f-${key}" name="${key}">${esc(value)}</textarea>`:`<input id="f-${key}" name="${key}" type="${type==='integer'||type==='number'?'number':type}" ${type==='integer'?'step="1" min="0"':type==='number'?'step="any" min="0"':''} ${required?'required':''} value="${esc(value)}" ${type==='text'?'maxlength="500"':''}>`}</div>`;
function setButtonBusy(button,busy) { button.disabled=busy;button.classList.toggle('is-loading',busy);if(busy)button.setAttribute('aria-busy','true');else button.removeAttribute('aria-busy'); }
async function formSubmit(form,callback) { const btn=form.querySelector('[type=submit]');setButtonBusy(btn,true);$('#form-error').textContent='';try {await callback(new FormData(form));} catch(e){$('#form-error').textContent=e.message;} finally {setButtonBusy(btn,false);} }

function activityForm(edit=false) {
  const a = edit ? activity : {};
  openModal(edit?t('app.activity_details'):t('app.new_activity'),`<form id="activity-form">${field('activity_name',sampleText(a.activity_name,a.is_demo),'text',true)}<div class="form-grid">${field('project_name',sampleText(a.project_name,a.is_demo))}${field('activity_date',a.activity_date,'date')}</div>${field('notes',a.notes,'long')}${actionsFooter(edit?t('common.save_changes'):t('app.create_activity'))}</form>`);
  $('#activity-form').addEventListener('submit',e=>{e.preventDefault();formSubmit(e.target,async fd=>{const values=Object.fromEntries(fd);if(edit)for(const k of ['activity_name','project_name'])if(values[k]===sampleText(a[k],a.is_demo))values[k]=a[k];const result=await api(edit?`/activities/${a.id}`:'/activities',edit?'PATCH':'POST',values);modal.close();activity=result;if(edit){renderWorkspace();}else{location.hash=`activity/${result.id}`;}toast(edit?t('app.activity_saved'):t('app.activity_created'));});});
}

function duplicateForm() {
  const a=activity, inputs=a.records.filter(r=>r.category==='inputs'&&r.review_status!=='excluded').length;
  openModal(t('app.duplicate_title'),`<form id="duplicate-form"><p class="muted">${t('app.duplicate_hint',{name:esc(a.activity_name)})}</p>${field('activity_name',t('app.duplicate_name',{name:a.activity_name}),'text',true)}${field('activity_date','','date')}${inputs?`<label class="check-row"><input type="checkbox" name="copy_inputs" checked> ${t('app.duplicate_inputs',{n:inputs})}</label>`:''}${actionsFooter(t('app.duplicate_submit'))}</form>`);
  $('#duplicate-form').addEventListener('submit',e=>{e.preventDefault();formSubmit(e.target,async fd=>{const values=Object.fromEntries(fd);const result=await api(`/activities/${a.id}/duplicate`,'POST',{activity_name:values.activity_name,activity_date:values.activity_date,copy_inputs:!!values.copy_inputs});modal.close();activity=result;location.hash=`activity/${result.id}`;toast(t('app.duplicate_done'));});});
}

function renderList() {
  $('#breadcrumb').textContent=t('shell.activities');
  const pending=activities.reduce((s,a)=>s+a.pending_count,0);
  main.innerHTML=`<div class="page-heading"><div><h1>${t('shell.activities')}</h1><p>${t('app.activities_count',{n:activities.length})}<span class="meta-divider">／</span>${t('app.pending_review_count',{n:pending})}</p></div><button class="btn primary" data-action="new">${icon('plus')} ${t('app.new_activity')}</button></div>
  <section><div class="list-toolbar"><div class="search">${icon('search')}<input id="activity-search" type="search" aria-label="${esc(t('app.search_aria'))}" placeholder="${esc(t('app.search_placeholder'))}"></div><button class="btn text" data-action="demo">${t('app.open_sample')}</button></div><div class="panel" id="activity-list"></div></section>`;
  listRows('');bindSearchInput($('#activity-search'),value=>listRows(value));
}

function listRows(query) {
  const rows=activities.filter(a=>(sampleText(a.activity_name,a.is_demo)+' '+sampleText(a.project_name,a.is_demo)+' '+a.activity_name+' '+a.project_name).toLowerCase().includes(query.toLowerCase()));
  $('#activity-list').innerHTML=rows.length?`<div class="table-scroll"><table><thead><tr><th>${t('app.col_activity')}</th><th>${t('app.col_date')}</th><th>${t('app.col_records')}</th><th>${t('app.col_review_status')}</th></tr></thead><tbody>${rows.map(a=>`<tr class="activity-row" role="link" tabindex="0" data-activity-id="${a.id}" aria-label="${esc(t('app.open_named',{name:sampleText(a.activity_name,a.is_demo)}))}"><td><span class="activity-title">${esc(sampleText(a.activity_name,a.is_demo))}</span><span class="subtext">${esc(sampleText(a.project_name,a.is_demo)||t('app.no_project'))} ${a.is_demo?`<span class="badge outline">${t('common.sample')}</span>`:''}</span></td><td>${esc(a.activity_date||t('common.not_provided'))}</td><td>${a.record_count}</td><td>${a.pending_count?`<span class="badge amber">${t('app.pending_review_count',{n:a.pending_count})}</span>`:`<span class="badge">${a.record_count?t('common.reviewed'):t('common.draft')}</span>`}</td></tr>`).join('')}</tbody></table></div>`:`<div class="empty-state"><div class="empty-symbol">${icon('folder')}</div><h3>${query?t('app.no_matching'):t('app.no_activities')}</h3><p>${query?t('app.try_different'):t('app.create_hint')}</p>${query?'':`<button class="btn primary" data-action="new">${t('app.new_activity')}</button>`}</div>`;
}

function renderRecord(r) {
  const visible=Object.entries(r.fields).filter(([,v])=>v!==null&&v!=='');
  return `<article class="record"><div class="record-top"><h3>${esc(sampleText(r.title,activity.is_demo))}</h3>${badge(r.review_status)}</div><div class="fields-grid">${(visible.length?visible:Object.entries(r.fields)).map(([k,v])=>`<div><span class="field-label">${label(k)}</span><span class="field-value ${v===null?'null-value':''}">${v===null?t('common.not_provided'):esc(displayValue(k,v,activity.is_demo))}</span></div>`).join('')}</div><div class="record-foot"><button class="source-link" data-action="source" data-id="${r.id}">↗ ${esc(sourceText(recordSourceLabel(r))||t('app.view_source'))}</button><div class="actions"><button class="btn small" data-action="edit-record" data-id="${r.id}">${icon('edit')} ${t('common.edit')}</button><button class="btn small danger-text" data-action="delete-record" data-id="${r.id}">${icon('trash')} ${t('common.delete')}</button>${r.review_status==='confirmed'?`<button class="btn small" data-action="reopen" data-id="${r.id}">${icon('review')} ${t('app.undo_confirm')}</button>`:`<button class="btn small soft" data-action="confirm" data-id="${r.id}">${icon('check')} ${t('common.confirm')}</button>`}</div></div></article>`;
}

const present = value => value!==null && value!==undefined && value!=='';
const unique = values => [...new Set(values.filter(present).map(String))];
const total = (records,key) => records.reduce((sum,record)=>sum+(Number(record.fields[key])||0),0);
const recordActivity = record => record.source?.activity_name || t('app.unlabeled_activity');
function groupKey(record) {
  const fields=record.fields;
  // Internal grouping key: independent of the UI language.
  const activityKey=record.source?.activity_name||'';
  if(record.category==='stakeholders')return fields.participant_group||'';
  if(record.category==='inputs')return [activityKey,fields.contribution_stage||'',fields.personnel_type||''].join('|||');
  if(record.category==='outputs')return activityKey;
  return [activityKey,fields.evaluation_method||''].join('|||');
}
function groupTitle(record) {
  const fields=record.fields;
  if(record.category==='stakeholders')return fields.participant_group||t('app.unclassified_stakeholder');
  if(record.category==='inputs')return [recordActivity(record),displayValue('contribution_stage',fields.contribution_stage)||t('app.unspecified_stage'),displayValue('personnel_type',fields.personnel_type)||t('app.resource_input')].join(' · ');
  if(record.category==='outputs')return recordActivity(record);
  return [recordActivity(record),displayValue('evaluation_method',fields.evaluation_method)||t('app.unspecified_method')].join(' · ');
}
function groupDescription(category,records) {
  const organizations=unique(records.map(r=>r.fields.organization_name));
  if(category==='stakeholders')return `${t('app.n_organizations',{n:organizations.length})}${organizations.length?` · ${listJoin(organizations)}`:''}`;
  if(category==='inputs'){
    const people=total(records,'personnel_count'), hours=total(records,'total_person_hours');
    const resources=unique(records.map(r=>r.fields.resource_item));
    const parts=[];
    if(people)parts.push(t('app.n_personnel',{n:people}));
    if(hours)parts.push(t('app.n_person_hours',{n:hours}));
    if(resources.length)parts.push(t('app.n_resource_items',{n:resources.length}));
    return parts.join(' · ')||t('app.n_source_records',{n:records.length});
  }
  if(category==='outputs'){
    const attendance=total(records,'participant_count'), hours=total(records,'activity_duration_hours');
    const parts=[t('app.n_output_records',{n:records.length})];
    if(organizations.length)parts.push(t('app.n_organizations',{n:organizations.length}));
    if(attendance)parts.push(t('app.n_attendances',{n:attendance}));
    if(hours)parts.push(t('app.n_recorded_hours',{n:hours}));
    return parts.join(' · ');
  }
  return t('app.n_evidence_records',{n:records.length});
}
function compactFields(record) {
  const visible=Object.entries(record.fields).filter(([,value])=>present(value));
  return visible.length?visible.map(([key,value])=>`<span><b>${esc(label(key))}${t('app.label_colon')}</b> ${esc(displayValue(key,value,activity.is_demo))}</span>`).join(''):`<span class="muted">${t('app.no_fields')}</span>`;
}
function renderRecordRow(record) {
  const pending=record.review_status!=='confirmed';
  return `<tr><td class="select-cell"><input class="record-select" type="checkbox" data-select-record data-id="${record.id}" aria-label="${esc(t('app.select_named',{name:sampleText(record.title,activity.is_demo)}))}" ${selectedRecordIds.has(record.id)?'checked':''}></td><td><strong>${esc(sampleText(record.title,activity.is_demo))}</strong><div class="compact-fields">${compactFields(record)}</div><button class="source-link" data-action="source" data-id="${record.id}">↗ ${esc(sourceText(recordSourceLabel(record))||t('app.view_source'))}</button></td><td>${badge(record.review_status)}</td><td><div class="row-actions"><button class="btn small" data-action="edit-record" data-id="${record.id}">${icon('edit')} ${t('common.edit')}</button><button class="btn small danger-text" data-action="delete-record" data-id="${record.id}">${icon('trash')} ${t('common.delete')}</button>${pending?`<button class="btn small soft" data-action="confirm" data-id="${record.id}">${icon('check')} ${t('common.confirm')}</button>`:`<button class="btn small" data-action="reopen" data-id="${record.id}">${icon('review')} ${t('app.undo_confirm')}</button>`}</div></td></tr>`;
}
function groupStateKey(records) {
  return [activity.id,currentCategory,groupKey(records[0])].join(':::');
}
function rememberExpandedGroups() {
  main.querySelectorAll('details.record-group[data-group-key]').forEach(group=>{
    if(group.open)expandedGroupKeys.add(group.dataset.groupKey);
    else expandedGroupKeys.delete(group.dataset.groupKey);
  });
}
function renderGroup(records) {
  const pending=records.filter(r=>r.review_status!=='confirmed').length;
  const stateKey=groupStateKey(records);
  const forceOpen=groupsToOpen.delete(stateKey);
  if(!pending)expandedGroupKeys.delete(stateKey);
  if(forceOpen)expandedGroupKeys.add(stateKey);
  return `<details class="record-group" data-group-key="${esc(stateKey)}" ${pending&&(forceOpen||expandedGroupKeys.has(stateKey))?'open':''}><summary><span><strong>${esc(groupTitle(records[0]))}</strong><small>${esc(groupDescription(currentCategory,records))}</small></span><span class="group-meta">${t('app.n_records',{n:records.length})}${pending?t('app.n_pending',{n:pending}):t('app.all_confirmed')}</span></summary><div class="group-table table-scroll"><table><thead><tr><th class="select-heading">${t('common.select')}</th><th>${t('common.details')}</th><th>${t('common.status')}</th><th>${t('common.actions')}</th></tr></thead><tbody>${records.map(renderRecordRow).join('')}</tbody></table></div></details>`;
}
function categoryPanel() {
  const records=activity.records.filter(r=>r.category===currentCategory);
  const pending=records.filter(r=>r.review_status!=='confirmed');
  const selected=records.filter(r=>selectedRecordIds.has(r.id)).length;
  const selectedPending=pending.filter(r=>selectedRecordIds.has(r.id)).length;
  const selectedConfirmed=records.filter(r=>r.review_status==='confirmed'&&selectedRecordIds.has(r.id)).length;
  const groups=new Map();
  for(const record of records){const key=groupKey(record);if(!groups.has(key))groups.set(key,[]);groups.get(key).push(record);}
  return `<div class="section-head"><span class="muted record-count">${t('app.records_groups',{n:records.length,groups:groups.size})}</span><button class="btn small" data-action="add-record">${icon('plus')} ${t('app.add_record')}</button></div>${records.length?`<div class="batch-toolbar"><label class="select-all"><input type="checkbox" data-select-all aria-label="${esc(t('app.select_all_aria'))}"> <span>${t('app.select_all')}</span></label><span class="selection-count" aria-live="polite">${t('app.n_selected',{n:selected})}</span><button class="btn small soft" data-action="confirm-selected" ${selectedPending?'':'disabled'}>${icon('check')} ${t('app.confirm_selected')}</button><button class="btn small" data-action="reopen-selected" ${selectedConfirmed?'':'disabled'}>${icon('review')} ${t('common.return_to_review')}</button><button class="btn small danger-text" data-action="delete-selected" ${selected?'':'disabled'}>${icon('trash')} ${t('app.delete_selected')}</button></div>`:''}<div class="record-groups">${records.length?[...groups.values()].map(renderGroup).join(''):`<div class="empty-state"><div class="empty-symbol">${icon('file')}</div><h3>${t('app.no_category_records',{category:label(currentCategory).toLowerCase()})}</h3>${currentCategory==='impact'?`<p>${t('app.no_eval_results')}</p>`:''}</div>`}</div>`;
}

function categoryRecords() {
  return activity.records.filter(record=>record.category===currentCategory);
}
function pendingCategoryRecords() {
  return categoryRecords().filter(record=>record.review_status!=='confirmed');
}
function syncSelectionControls() {
  const records=categoryRecords();
  const selected=records.filter(record=>selectedRecordIds.has(record.id));
  const selectedPending=selected.filter(record=>record.review_status!=='confirmed');
  const selectedConfirmed=selected.filter(record=>record.review_status==='confirmed');
  main.querySelectorAll('[data-select-record]').forEach(input=>{input.checked=selectedRecordIds.has(input.dataset.id);});
  const all=main.querySelector('[data-select-all]');
  if(all){all.checked=records.length>0&&selected.length===records.length;all.indeterminate=selected.length>0&&selected.length<records.length;}
  const count=main.querySelector('.selection-count');
  if(count)count.textContent=t('app.n_selected',{n:selected.length});
  const confirm=main.querySelector('[data-action="confirm-selected"]');
  if(confirm)confirm.disabled=selectedPending.length===0;
  const reopen=main.querySelector('[data-action="reopen-selected"]');
  if(reopen)reopen.disabled=selectedConfirmed.length===0;
  const remove=main.querySelector('[data-action="delete-selected"]');
  if(remove)remove.disabled=selected.length===0;
}

function renderWorkspace() {
  rememberExpandedGroups();
  const validIds=new Set(activity.records.map(record=>record.id));
  for(const id of selectedRecordIds)if(!validIds.has(id))selectedRecordIds.delete(id);
  $('#breadcrumb').textContent=t('app.crumb_details');
  main.innerHTML=`<a class="back-link" href="#activities">${icon('back')} ${t('shell.activities')}</a><div class="page-heading"><div><div class="title-line"><h1>${esc(sampleText(activity.activity_name,activity.is_demo))}</h1>${activity.is_demo?`<span class="badge outline">${t('common.sample_data')}</span>`:''}</div><p>${esc(sampleText(activity.project_name,activity.is_demo)||t('app.no_project'))} <span class="meta-divider">／</span> ${esc(activity.activity_date||t('app.no_date'))}</p></div><div class="actions"><button class="btn" data-action="edit-activity">${icon('edit')} ${t('common.edit')}</button><a class="btn primary" href="#report/${activity.id}">${t('app.preview_report')} ${icon('arrow')}</a></div></div>
  <div class="workspace-grid"><div class="workspace-main"><section class="panel"><div class="tabs" role="tablist" aria-label="${esc(t('app.report_categories'))}">${['stakeholders','inputs','outputs','impact'].map(c=>`<button class="tab ${currentCategory===c?'selected':''}" role="tab" id="tab-${c}" aria-controls="category-panel" aria-selected="${currentCategory===c}" tabindex="${currentCategory===c?0:-1}" data-action="tab" data-category="${c}">${label(c)} <span class="count">${activity.records.filter(r=>r.category===c).length}</span></button>`).join('')}</div><div class="record-area" id="category-panel" role="tabpanel" aria-labelledby="tab-${currentCategory}">${categoryPanel()}</div></section>
  <details class="observation-section panel"><summary>${esc(t('app.observations_transcripts'))} <span class="count">${activity.records.filter(r=>r.category==='observations').length}</span></summary><div class="observation-body"><div class="section-head"><span></span><button class="btn small" data-action="add-observation">${icon('plus')} ${t('app.add_record')}</button></div><div class="records">${activity.records.filter(r=>r.category==='observations').map(renderRecord).join('')||`<p class="muted helper">${t('app.no_observations')}</p>`}</div></div></details></div>
  <aside class="workspace-side"><section class="panel side-panel"><div class="section-head"><h2>${t('app.source_files')}</h2><span class="count">${activity.files.length}</span></div><button class="upload-btn" data-action="upload-data">${icon('upload')}<span>${t('ws.import_data')}</span>${icon('plus')}</button>${activity.files.map(f=>`<div class="file-item"><strong>${esc(f.name)}</strong><div class="file-meta"><span>${(f.size/1024).toFixed(1)} KB</span><a href="/api/files/${f.id}" aria-label="${esc(t('app.download_named',{name:f.name}))}">${t('common.download')}</a></div>${badge(f.status)}${f.warning?`<details class="file-details"><summary>${t('app.processing_details')}</summary><p>${esc(sourceText(f.warning))}</p></details>`:''}</div>`).join('')}</section></aside></div>`;
  main.querySelector('[role=tablist]').addEventListener('keydown',e=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;e.preventDefault();const cats=['stakeholders','inputs','outputs','impact'];let i=cats.indexOf(currentCategory);i=e.key==='Home'?0:e.key==='End'?3:(i+(e.key==='ArrowRight'?1:3))%4;selectedRecordIds.clear();currentCategory=cats[i];renderWorkspace();$('#tab-'+currentCategory).focus();});
  syncSelectionControls();
}

function recordForm(record=null,category=currentCategory) {
  category=record?.category||category;
  const types={...categoryFields(category)};
  if(record)for(const [k,v] of Object.entries(record.fields))if(!types[k])types[k]=typeof v==='number'?'number':'text';
  const keys=record?Object.keys(record.fields):Object.keys(types);
  openModal(record?t('app.edit_record'):t('app.add_category_record',{category:label(category).toLowerCase()}),`<p class="helper">${t('app.changes_require_review')}</p><form id="record-form">${field('title',sampleText(record?.title,activity.is_demo),'text',true)}<div class="form-grid">${keys.map(k=>field(k,k==='data_nature'?record?.fields[k]:displayValue(k,record?.fields[k],activity.is_demo),types[k])).join('')}</div>${actionsFooter(t('app.save_record'))}</form>`);
  $('#record-form').addEventListener('submit',e=>{e.preventDefault();formSubmit(e.target,async fd=>{const fields={};for(const k of keys){const value=fd.get(k).trim();fields[k]=k==='data_nature'&&!value?'actual':record&&value===String(displayValue(k,record.fields[k],activity.is_demo)??'')?record.fields[k]:value===''?null:['number','integer'].includes(types[k])?Number(value):value;}const title=record&&fd.get('title')===sampleText(record.title,activity.is_demo)?record.title:fd.get('title');const body={category,title,fields};if(!record)body.source={kind:'manual',label:'Manual entry'};activity=await api(record?`/records/${record.id}`:`/activities/${activity.id}/records`,record?'PATCH':'POST',body);modal.close();renderWorkspace();toast(t('app.record_saved'));});});
}

function deleteRecord(record) {
  openModal(t('app.delete_record'),`<p>${t('app.delete_record_body',{name:esc(sampleText(record.title,activity.is_demo))})}</p><form id="delete-form"><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button class="btn" type="button" data-action="close-modal">${t('common.cancel')}</button><button class="btn danger" type="submit">${t('app.delete_record')}</button></div></form>`);
  $('#delete-form').addEventListener('submit',e=>{e.preventDefault();formSubmit(e.target,async()=>{activity=await api(`/records/${record.id}`,'DELETE');modal.close();renderWorkspace();toast(t('app.record_deleted'));});});
}

function deleteSelectedRecords(records) {
  openModal(t('app.delete_selected_title'),`<p>${t('app.delete_selected_body',{n:records.length})}</p><ul class="delete-list">${records.slice(0,30).map(r=>`<li><strong>${esc(r.title)}</strong> <span class="muted">${esc(label(r.category))} · ${esc(label(r.review_status))}</span></li>`).join('')}${records.length>30?`<li class="muted">${t('app.and_n_more',{n:records.length-30})}</li>`:''}</ul><form id="delete-selected-form"><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button class="btn" type="button" data-action="close-modal">${t('common.cancel')}</button><button class="btn danger" type="submit">${t('app.delete_n_records',{n:records.length})}</button></div></form>`);
  $('#delete-selected-form').addEventListener('submit',e=>{e.preventDefault();formSubmit(e.target,async()=>{const ids=records.map(record=>record.id);activity=await api(`/activities/${activity.id}/delete-records`,'POST',{record_ids:ids});ids.forEach(id=>selectedRecordIds.delete(id));modal.close();renderWorkspace();toast(t('app.n_records_deleted',{n:ids.length}));});});
}

function uploadForm(kind) {
  const accept=kind==='excel'?'.xlsx,.xls':'.png,.jpg,.jpeg,.webp,.heic,.heif,.mp3,.wav,.m4a,.mp4,.mov';
  const notice=kind==='excel'?t('app.upload_excel_notice'):t('app.upload_media_notice');
  openModal(kind==='excel'?t('app.upload_excel'):t('app.upload_media'),`<p class="helper upload-notice">${notice}</p><form id="upload-form"><div class="form-field"><label for="upload-file">${t('app.choose_file')}</label><input id="upload-file" type="file" accept="${accept}" required><p class="helper">${t('app.max_size_hint')}</p></div>${actionsFooter(t('app.upload_file'))}</form>`);
  $('#upload-form').addEventListener('submit',e=>{e.preventDefault();formSubmit(e.target,async()=>{const f=$('#upload-file').files[0];if(!f)throw new Error(t('app.choose_file_first'));if(f.size>12*1024*1024)throw new Error(t('app.max_size_error'));const content=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=()=>reject(new Error(t('app.read_error')));reader.readAsDataURL(f);});activity=await api(`/activities/${activity.id}/files`,'POST',{name:f.name,content});modal.close();renderWorkspace();toast(t('app.file_saved'));});});
}

function renderReport() {
  const confirmed=activity.records.filter(r=>r.review_status==='confirmed'&&r.category!=='observations').length;
  $('#breadcrumb').textContent=t('app.crumb_report');
  main.innerHTML=`<a class="back-link" href="#activity/${activity.id}">${icon('back')} ${t('app.back_to_activity')}</a><div class="page-heading"><div><h1>${t('app.report_preview')}</h1><p>${t('app.confirmed_records',{n:confirmed})}</p></div><div class="actions"><a class="btn" href="${esc(withLang(`/api/activities/${activity.id}/export`))}">${t('app.download_json')}</a><a class="btn primary" href="${esc(withLang(`/api/activities/${activity.id}/report?download=1`))}">${icon('download')} ${t('app.download_report')}</a></div></div><iframe class="report-frame" title="${esc(t('app.activity_report'))}" src="${esc(withLang(`/api/activities/${activity.id}/report`))}" sandbox="allow-same-origin"></iframe>`;
}

async function route() {
  const generation=++routeGeneration;
  const [view,id]=location.hash.replace('#','').split('/');
  const section=view==='trash'?'#trash':['projects','project'].includes(view)?'#projects':'#activities';
  document.querySelectorAll('.nav-link').forEach(link=>link.classList.toggle('active',link.getAttribute('href')===section));
  main.innerHTML=`<div class="loading-state">${t('common.loading')}</div>`;
  try {
    if(view==='projects'){const data=await api('/projects');if(generation!==routeGeneration)return;activity=null;renderProjects(data);}
    else if(view==='project'&&id){const data=await api(`/projects/${encodeURIComponent(id)}`);if(generation!==routeGeneration)return;activity=null;renderProject(data);}
    else if(view==='trash'){const data=await api('/activities?trash=1');if(generation!==routeGeneration)return;activity=null;renderTrash(data);}
    else if(['activity','report'].includes(view)&&id){const data=await api(`/activities/${encodeURIComponent(id)}`);if(generation!==routeGeneration)return;activity=data;view==='report'?renderReport():renderWorkspace();}
    else {const data=await api('/activities');if(generation!==routeGeneration)return;activities=data;activity=null;renderList();}
  }catch(e){main.innerHTML=`<div class="empty-state"><h1>${t('common.page_error')}</h1><p>${esc(e.message)}</p><a class="btn" href="#activities">${t('common.back_to_activities')}</a></div>`;}
}

document.addEventListener('click',async e=>{
  const activityRow=e.target.closest('[data-activity-id]');
  if(activityRow){location.hash=`activity/${activityRow.dataset.activityId}`;return;}
  const projectRow=e.target.closest('[data-project-id]');
  if(projectRow){location.hash=`project/${projectRow.dataset.projectId}`;return;}
  const button=e.target.closest('[data-action]');if(!button)return;
  const action=button.dataset.action;
  try {
    if(action==='close-modal')modal.close();
    if(action==='new')await activityForm();
    if(action==='edit-activity')await activityForm(true);
    if(action==='duplicate-activity')duplicateForm();
    if(action==='demo'){setButtonBusy(button,true);const result=await api('/demo','POST',{});location.hash=`activity/${result.id}`;}
    if(action==='tab'){selectedRecordIds.clear();currentCategory=button.dataset.category;renderWorkspace();$('#tab-'+currentCategory).focus();}
    if(action==='add-record')recordForm();
    if(action==='add-observation')recordForm(null,'observations');
    if(action==='edit-record')recordForm(activity.records.find(r=>r.id===button.dataset.id));
    if(action==='delete-record')deleteRecord(activity.records.find(r=>r.id===button.dataset.id));
    if(action==='confirm'){setButtonBusy(button,true);activity=await api(`/records/${button.dataset.id}/confirm`,'POST',{});selectedRecordIds.delete(button.dataset.id);renderWorkspace();toast(t('app.record_confirmed'));}
    if(action==='reopen'){const record=activity.records.find(r=>r.id===button.dataset.id);groupsToOpen.add(groupStateKey([record]));setButtonBusy(button,true);activity=await api(`/records/${button.dataset.id}/reopen`,'POST',{});selectedRecordIds.delete(button.dataset.id);renderWorkspace();toast(t('app.record_reopened'));}
    if(action==='confirm-selected'){const current=categoryRecords();const ids=current.filter(record=>record.review_status!=='confirmed'&&selectedRecordIds.has(record.id)).map(record=>record.id);if(!ids.length)return;setButtonBusy(button,true);activity=await api(`/activities/${activity.id}/confirm`,'POST',{record_ids:ids});current.forEach(record=>selectedRecordIds.delete(record.id));renderWorkspace();toast(t('app.n_records_confirmed',{n:ids.length}));}
    if(action==='reopen-selected'){const current=categoryRecords();const records=current.filter(record=>record.review_status==='confirmed'&&selectedRecordIds.has(record.id));const ids=records.map(record=>record.id);if(!ids.length)return;records.forEach(record=>groupsToOpen.add(groupStateKey([record])));setButtonBusy(button,true);activity=await api(`/activities/${activity.id}/reopen`,'POST',{record_ids:ids});current.forEach(record=>selectedRecordIds.delete(record.id));renderWorkspace();toast(t('app.n_records_reopened',{n:ids.length}));}
    if(action==='delete-selected'){const records=categoryRecords().filter(record=>selectedRecordIds.has(record.id));if(records.length)deleteSelectedRecords(records);}
    if(action==='source'){const record=activity.records.find(r=>r.id===button.dataset.id);openModal(t('common.source'),`<p class="muted">${esc(sampleText(record.title,activity.is_demo))}</p><p>${esc(t('app.source_line',{source:sourceText(recordSourceLabel(record))||t('common.not_provided')}))}</p><details class="source-details"><summary>${t('app.source_fields')}</summary><pre class="code">${esc(JSON.stringify(record.source,null,2))}</pre></details>${record.source.file_id?`<a class="btn" href="/api/files/${esc(record.source.file_id)}">${t('common.download_original')}</a>`:''}<div class="modal-actions"><button class="btn" data-action="close-modal">${t('common.close')}</button></div>`);}
    if(['upload-data','upload-excel','upload-media'].includes(action))uploadForm();
  }catch(error){toast(error.message);setButtonBusy(button,false);}
});
document.addEventListener('keydown',e=>{
  const activityRow=e.target.closest('[data-activity-id]');
  if(activityRow&&['Enter',' '].includes(e.key)){e.preventDefault();location.hash=`activity/${activityRow.dataset.activityId}`;}
  const projectRow=e.target.closest('[data-project-id]');
  if(projectRow&&['Enter',' '].includes(e.key)){e.preventDefault();location.hash=`project/${projectRow.dataset.projectId}`;}
});
document.addEventListener('change',e=>{
  if(e.target.matches('[data-select-record]')){e.target.checked?selectedRecordIds.add(e.target.dataset.id):selectedRecordIds.delete(e.target.dataset.id);syncSelectionControls();}
  if(e.target.matches('[data-select-all]')){for(const record of categoryRecords())e.target.checked?selectedRecordIds.add(record.id):selectedRecordIds.delete(record.id);syncSelectionControls();}
});
window.addEventListener('hashchange',route);
// workspace.js starts routing after registering the current workspace views.

// Language switch: re-render the current page in the new language without losing unsaved text.
async function setLang(lang) {
  if(!UI_LANGS.includes(lang)||lang===uiLang)return;
  uiLang=lang;
  try{localStorage.setItem(LANG_STORAGE_KEY,lang);}catch{}
  applyStaticI18n();
  setSidebarCollapsed(document.body.classList.contains('sidebar-collapsed'),false);
  const hash=location.hash;
  const values=[...main.querySelectorAll('input[id],textarea[id],select[id]')].filter(el=>el.type!=='file').map(el=>({id:el.id,value:el.value,checked:el.checked,checkable:['checkbox','radio'].includes(el.type)}));
  const fieldRows=$('#project-field-rows')?[...main.querySelectorAll('#project-field-rows [data-field-row]')].map(row=>{const value=name=>row.querySelector(`[name=${name}]`)?.value;return {key:row.dataset.key||'',category:value('category'),label:value('label'),field_type:value('field_type')};}):null;
  await route();
  if(location.hash===hash){
    for(const saved of values){
      const el=document.getElementById(saved.id);
      if(!el||!main.contains(el))continue;
      if(saved.checkable)el.checked=saved.checked;else el.value=saved.value;
    }
    const rows=$('#project-field-rows');
    if(fieldRows&&rows&&typeof projectFieldRow==='function')rows.innerHTML=fieldRows.map(projectFieldRow).join('');
  }
  window.dispatchEvent(new CustomEvent('langchange'));
}
document.addEventListener('click',e=>{const button=e.target.closest('[data-lang]');if(button){e.preventDefault();setLang(button.dataset.lang);}});
