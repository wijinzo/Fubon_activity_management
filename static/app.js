'use strict';
const $ = s => document.querySelector(s);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const LABELS = {"stakeholders":"Stakeholders","inputs":"Inputs","outputs":"Outputs","impact":"Impact","observations":"Observations","personnel_type":"Personnel type","personnel_role":"Role","participant_group":"Participant group","organization_name":"Organization / school","contribution_stage":"Contribution stage","personnel_count":"Personnel count","working_hours":"Working hours","total_person_hours":"Total person-hours","resource_item":"Resource item","resource_quantity":"Resource quantity","resource_unit":"Unit","participant_count":"Participant attendances","activity_duration_hours":"Activity duration (hours)","evaluation_method":"Evaluation method","quantitative_results":"Quantitative results","evaluation_notes":"Evaluation notes","evidence_reference":"Evidence reference","content_description":"Description / transcript","activity_name":"Activity name","project_name":"Project name","activity_date":"Activity date","notes":"Notes","title":"Record title"};
const VALUE_LABELS = {"internal":"Internal","external":"External","before":"Before","during":"During","after":"After","questionnaire":"Questionnaire","interview":"Interview","other":"Other"};
const label = s => LABELS[s] || activity?.field_labels?.[s] || s.replaceAll('_', ' ').replace(/\b\w/g, c => c.toUpperCase());
const sampleText = value => value;
const displayValue = (key, value, demo=false) => ['personnel_type','contribution_stage','evaluation_method'].includes(key) ? (VALUE_LABELS[value] || value) : sampleText(value,demo);
const sourceText = value => ({"Excel 已存於本機。A 的轉換功能尚未串接，尚未擷取資料。":"Excel saved locally. The parser is not connected; no data was extracted.","素材已存於本機。C 的辨識功能尚未串接，未呼叫 AI 服務。":"Media saved locally. The extractor is not connected; no AI service was called.","接口處理失敗。原始檔已保留，未匯入不完整的紀錄。":"Processing failed. The original file is saved; no partial records were imported.","模擬示範資料":"Synthetic sample data","手動輸入":"Manual entry","Synthetic demo fixture":"Synthetic sample data"}[value] || value);
const paths = {
  plus:'M12 5v14M5 12h14', arrow:'M5 12h14m-5-5 5 5-5 5', back:'M19 12H5m5-5-5 5 5 5',
  file:'M14 2H5v20h14V7l-5-5Zm0 0v5h5M8 12h8M8 16h8', folder:'M3 7V4h6l2 3h10v13H3V7Z',
  upload:'M12 16V3m-5 5 5-5 5 5M4 14v7h16v-7', search:'M21 21l-5-5M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0',
  check:'m5 12 4 4L19 6', review:'M12 7v6m0 4v1M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20',
  image:'M3 3h18v18H3V3Zm0 14 5-5 4 4 3-3 6 6M15 7h.01', download:'M12 3v13m-5-5 5 5 5-5M4 17v4h16v-4',
  edit:'m16 3 5 5L8 21H3v-5L16 3Zm-3 3 5 5', trash:'M4 7h16M9 7V4h6v3m3 0-1 14H7L6 7m4 4v6m4-6v6', people:'M16 21v-3c0-3-12-3-12 0v3M10 3a4 4 0 1 0 0 8 4 4 0 0 0 0-8m8 10c3 0 4 2 4 4v4',
};
const icon = name => `<svg aria-hidden="true" viewBox="0 0 24 24" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name] || paths.file}"/></svg>`;
const main = $('#main');
$('.skip').addEventListener('click', e => {e.preventDefault(); main.focus(); main.scrollIntoView({block:'start'});});
const sidebarToggle = $('#sidebar-toggle');
function setSidebarCollapsed(collapsed,remember=true) {
  document.body.classList.toggle('sidebar-collapsed',collapsed);
  sidebarToggle.setAttribute('aria-expanded',String(!collapsed));
  sidebarToggle.setAttribute('aria-label',collapsed?'Expand sidebar':'Collapse sidebar');
  sidebarToggle.title=collapsed?'Expand sidebar':'Collapse sidebar';
  if(remember)try{localStorage.setItem('activity-manager-sidebar-collapsed',String(collapsed));}catch{}
}
let initialSidebarCollapsed=false;
try{initialSidebarCollapsed=localStorage.getItem('activity-manager-sidebar-collapsed')==='true';}catch{}
setSidebarCollapsed(initialSidebarCollapsed,false);
sidebarToggle.addEventListener('click',()=>setSidebarCollapsed(!document.body.classList.contains('sidebar-collapsed')));
const modal = $('#modal');
let activity = null, activities = [], currentCategory = 'stakeholders', routeGeneration = 0;
const expandedGroupKeys = new Set();
const groupsToOpen = new Set();
const selectedRecordIds = new Set();
let toastTimer;
const definitions = {
  stakeholders: {fields:{personnel_type:'text', personnel_role:'text', participant_group:'text', organization_name:'text'}},
  inputs:{fields:{contribution_stage:'text', personnel_type:'text', personnel_role:'text', personnel_count:'integer', working_hours:'number', total_person_hours:'number', resource_item:'text', resource_quantity:'number', resource_unit:'text'}},
  outputs:{fields:{participant_group:'text', organization_name:'text', participant_count:'integer', activity_duration_hours:'number'}},
  impact:{fields:{evaluation_method:'text', quantitative_results:'long', evaluation_notes:'long', evidence_reference:'text'}},
  observations:{fields:{content_description:'long'}}
};

// Built-in fields plus the current activity's project-level shared fields.
const categoryFields = category => ({...definitions[category].fields, ...Object.fromEntries((activity?.custom_fields||[]).filter(f=>f.category===category).map(f=>[f.key,f.field_type]))});

async function api(path, method='GET', body) {
  let response;
  try { response = await fetch('/api' + path, {method, headers: body !== undefined ? {'Content-Type':'application/json'} : {}, body: body !== undefined ? JSON.stringify(body) : undefined}); } catch { throw new Error('Cannot connect to the local server. Check that Python is running.'); }
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Could not complete the action. Please try again.');
  return result;
}
function toast(text) { clearTimeout(toastTimer); $('#toast').textContent=text; $('#toast').hidden=false; toastTimer=setTimeout(()=>$('#toast').hidden=true,5500); }
function badge(status) { const dict={pending_review:['Pending review','amber'],confirmed:['Confirmed','green'],awaiting_adapter:['Saved · Not connected','amber'],needs_review:['Extracted · Review needed','amber'],error:['Processing failed','red']};const [text,cls]=dict[status]||[label(status),''];return `<span class="badge ${cls}">${text}</span>`; }
function openModal(title,content) { $('#modal-content').innerHTML=`<div class="modal-head"><h2 id="modal-title">${esc(title)}</h2><button class="close-btn" data-action="close-modal" aria-label="Close dialog">×</button></div>${content}`;if(!modal.open)modal.showModal(); }
const actionsFooter = text => `<p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button class="btn" type="button" data-action="close-modal">Cancel</button><button class="btn primary" type="submit">${text}</button></div>`;
const field = (key,value='',type='text',required=false) => `<div class="form-field"><label for="f-${esc(key)}">${label(key)}${required?' *':''}</label>${type==='long'?`<textarea id="f-${key}" name="${key}">${esc(value)}</textarea>`:`<input id="f-${key}" name="${key}" type="${type==='integer'||type==='number'?'number':type}" ${type==='integer'?'step="1" min="0"':type==='number'?'step="any" min="0"':''} ${required?'required':''} value="${esc(value)}" ${type==='text'?'maxlength="500"':''}>`}</div>`;
function setButtonBusy(button,busy) { button.disabled=busy;button.classList.toggle('is-loading',busy);if(busy)button.setAttribute('aria-busy','true');else button.removeAttribute('aria-busy'); }
async function formSubmit(form,callback) { const btn=form.querySelector('[type=submit]');setButtonBusy(btn,true);$('#form-error').textContent='';try {await callback(new FormData(form));} catch(e){$('#form-error').textContent=e.message;} finally {setButtonBusy(btn,false);} }

function activityForm(edit=false) {
  const a = edit ? activity : {};
  openModal(edit?'Activity details':'New activity',`<form id="activity-form">${field('activity_name',sampleText(a.activity_name,a.is_demo),'text',true)}<div class="form-grid">${field('project_name',sampleText(a.project_name,a.is_demo))}${field('activity_date',a.activity_date,'date')}</div>${field('notes',a.notes,'long')}${actionsFooter(edit?'Save changes':'Create activity')}</form>`);
  $('#activity-form').addEventListener('submit',e=>{e.preventDefault();formSubmit(e.target,async fd=>{const values=Object.fromEntries(fd);if(edit)for(const k of ['activity_name','project_name'])if(values[k]===sampleText(a[k],a.is_demo))values[k]=a[k];const result=await api(edit?`/activities/${a.id}`:'/activities',edit?'PATCH':'POST',values);modal.close();activity=result;if(edit){renderWorkspace();}else{location.hash=`activity/${result.id}`;}toast(edit?'Activity saved.':'Activity created.');});});
}

function renderList() {
  $('#breadcrumb').textContent='Activities';
  const pending=activities.reduce((s,a)=>s+a.pending_count,0);
  main.innerHTML=`<div class="page-heading"><div><h1>Activities</h1><p>Activities: ${activities.length}<span class="meta-divider">／</span>${pending} pending review</p></div><button class="btn primary" data-action="new">${icon('plus')} New activity</button></div>
  <section><div class="list-toolbar"><div class="search">${icon('search')}<input id="activity-search" type="search" aria-label="Search activities" placeholder="Search activities or projects"></div><button class="btn text" data-action="demo">Open sample</button></div><div class="panel" id="activity-list"></div></section>`;
  listRows('');$('#activity-search').addEventListener('input',e=>listRows(e.target.value));
}

function listRows(query) {
  const rows=activities.filter(a=>(sampleText(a.activity_name,a.is_demo)+' '+sampleText(a.project_name,a.is_demo)+' '+a.activity_name+' '+a.project_name).toLowerCase().includes(query.toLowerCase()));
  $('#activity-list').innerHTML=rows.length?`<div class="table-scroll"><table><thead><tr><th>Activity</th><th>Date</th><th>Records</th><th>Review status</th></tr></thead><tbody>${rows.map(a=>`<tr class="activity-row" role="link" tabindex="0" data-activity-id="${a.id}" aria-label="Open ${esc(sampleText(a.activity_name,a.is_demo))}"><td><span class="activity-title">${esc(sampleText(a.activity_name,a.is_demo))}</span><span class="subtext">${esc(sampleText(a.project_name,a.is_demo)||'No project')} ${a.is_demo?'<span class="badge outline">Sample</span>':''}</span></td><td>${esc(a.activity_date||'Not provided')}</td><td>${a.record_count}</td><td>${a.pending_count?`<span class="badge amber">${a.pending_count} pending review</span>`:`<span class="badge">${a.record_count?'Reviewed':'Draft'}</span>`}</td></tr>`).join('')}</tbody></table></div>`:`<div class="empty-state"><div class="empty-symbol">${icon('folder')}</div><h3>${query?'No matching activities':'No activities yet'}</h3><p>${query?'Try a different activity or project name.':'Create an activity to start adding records.'}</p>${query?'':'<button class="btn primary" data-action="new">New activity</button>'}</div>`;
}

function renderRecord(r) {
  const visible=Object.entries(r.fields).filter(([,v])=>v!==null&&v!=='');
  return `<article class="record"><div class="record-top"><h3>${esc(sampleText(r.title,activity.is_demo))}</h3>${badge(r.review_status)}</div><div class="fields-grid">${(visible.length?visible:Object.entries(r.fields)).map(([k,v])=>`<div><span class="field-label">${label(k)}</span><span class="field-value ${v===null?'null-value':''}">${v===null?'Not provided':esc(displayValue(k,v,activity.is_demo))}</span></div>`).join('')}</div><div class="record-foot"><button class="source-link" data-action="source" data-id="${r.id}">↗ ${esc(sourceText(r.source.label)||'View source')}</button><div class="actions"><button class="btn small" data-action="edit-record" data-id="${r.id}">${icon('edit')} Edit</button><button class="btn small danger-text" data-action="delete-record" data-id="${r.id}">${icon('trash')} Delete</button>${r.review_status==='confirmed'?`<button class="btn small" data-action="reopen" data-id="${r.id}">${icon('review')} Undo confirm</button>`:`<button class="btn small soft" data-action="confirm" data-id="${r.id}">${icon('check')} Confirm</button>`}</div></div></article>`;
}

const present = value => value!==null && value!==undefined && value!=='';
const unique = values => [...new Set(values.filter(present).map(String))];
const total = (records,key) => records.reduce((sum,record)=>sum+(Number(record.fields[key])||0),0);
const recordActivity = record => record.source?.activity_name || 'Unlabeled activity';
function groupKey(record) {
  const fields=record.fields;
  if(record.category==='stakeholders')return fields.participant_group||'Unclassified stakeholder';
  if(record.category==='inputs')return [recordActivity(record),fields.contribution_stage||'Unspecified stage',fields.personnel_type||'Resource input'].join('|||');
  if(record.category==='outputs')return recordActivity(record);
  return [recordActivity(record),fields.evaluation_method||'Unspecified method'].join('|||');
}
function groupTitle(record) {
  const fields=record.fields;
  if(record.category==='stakeholders')return fields.participant_group||'Unclassified stakeholder';
  if(record.category==='inputs')return [recordActivity(record),displayValue('contribution_stage',fields.contribution_stage)||'Unspecified stage',displayValue('personnel_type',fields.personnel_type)||'Resource input'].join(' · ');
  if(record.category==='outputs')return recordActivity(record);
  return [recordActivity(record),displayValue('evaluation_method',fields.evaluation_method)||'Unspecified method'].join(' · ');
}
function groupDescription(category,records) {
  const organizations=unique(records.map(r=>r.fields.organization_name));
  if(category==='stakeholders')return `${organizations.length} organization${organizations.length===1?'':'s'}${organizations.length?` · ${organizations.join(', ')}`:''}`;
  if(category==='inputs'){
    const people=total(records,'personnel_count'), hours=total(records,'total_person_hours');
    const resources=unique(records.map(r=>r.fields.resource_item));
    const parts=[];
    if(people)parts.push(`${people} personnel`);
    if(hours)parts.push(`${hours} person-hours`);
    if(resources.length)parts.push(`${resources.length} resource item${resources.length===1?'':'s'}`);
    return parts.join(' · ')||`${records.length} source records`;
  }
  if(category==='outputs'){
    const attendance=total(records,'participant_count'), hours=total(records,'activity_duration_hours');
    const parts=[`${records.length} output record${records.length===1?'':'s'}`];
    if(organizations.length)parts.push(`${organizations.length} organization${organizations.length===1?'':'s'}`);
    if(attendance)parts.push(`${attendance} participant attendances`);
    if(hours)parts.push(`${hours} recorded hours`);
    return parts.join(' · ');
  }
  return `${records.length} evidence record${records.length===1?'':'s'}`;
}
function compactFields(record) {
  const visible=Object.entries(record.fields).filter(([,value])=>present(value));
  return visible.length?visible.map(([key,value])=>`<span><b>${esc(label(key))}:</b> ${esc(displayValue(key,value,activity.is_demo))}</span>`).join(''):'<span class="muted">No fields provided</span>';
}
function renderRecordRow(record) {
  const pending=record.review_status!=='confirmed';
  return `<tr><td class="select-cell"><input class="record-select" type="checkbox" data-select-record data-id="${record.id}" aria-label="Select ${esc(sampleText(record.title,activity.is_demo))}" ${selectedRecordIds.has(record.id)?'checked':''}></td><td><strong>${esc(sampleText(record.title,activity.is_demo))}</strong><div class="compact-fields">${compactFields(record)}</div><button class="source-link" data-action="source" data-id="${record.id}">↗ ${esc(sourceText(record.source.label)||'View source')}</button></td><td>${badge(record.review_status)}</td><td><div class="row-actions"><button class="btn small" data-action="edit-record" data-id="${record.id}">${icon('edit')} Edit</button><button class="btn small danger-text" data-action="delete-record" data-id="${record.id}">${icon('trash')} Delete</button>${pending?`<button class="btn small soft" data-action="confirm" data-id="${record.id}">${icon('check')} Confirm</button>`:`<button class="btn small" data-action="reopen" data-id="${record.id}">${icon('review')} Undo confirm</button>`}</div></td></tr>`;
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
  return `<details class="record-group" data-group-key="${esc(stateKey)}" ${pending&&(forceOpen||expandedGroupKeys.has(stateKey))?'open':''}><summary><span><strong>${esc(groupTitle(records[0]))}</strong><small>${esc(groupDescription(currentCategory,records))}</small></span><span class="group-meta">${records.length} record${records.length===1?'':'s'}${pending?` · ${pending} pending`:' · Confirmed'}</span></summary><div class="group-table table-scroll"><table><thead><tr><th class="select-heading">Select</th><th>Details</th><th>Status</th><th>Actions</th></tr></thead><tbody>${records.map(renderRecordRow).join('')}</tbody></table></div></details>`;
}
function categoryPanel() {
  const records=activity.records.filter(r=>r.category===currentCategory);
  const pending=records.filter(r=>r.review_status!=='confirmed');
  const selected=records.filter(r=>selectedRecordIds.has(r.id)).length;
  const selectedPending=pending.filter(r=>selectedRecordIds.has(r.id)).length;
  const selectedConfirmed=records.filter(r=>r.review_status==='confirmed'&&selectedRecordIds.has(r.id)).length;
  const groups=new Map();
  for(const record of records){const key=groupKey(record);if(!groups.has(key))groups.set(key,[]);groups.get(key).push(record);}
  return `<div class="section-head"><span class="muted record-count">${records.length} records · ${groups.size} groups</span><button class="btn small" data-action="add-record">${icon('plus')} Add record</button></div>${records.length?`<div class="batch-toolbar"><label class="select-all"><input type="checkbox" data-select-all aria-label="Select all records"> <span>Select all</span></label><span class="selection-count" aria-live="polite">${selected} selected</span><button class="btn small soft" data-action="confirm-selected" ${selectedPending?'':'disabled'}>${icon('check')} Confirm selected</button><button class="btn small" data-action="reopen-selected" ${selectedConfirmed?'':'disabled'}>${icon('review')} Return to review</button><button class="btn small danger-text" data-action="delete-selected" ${selected?'':'disabled'}>${icon('trash')} Delete selected</button></div>`:''}<div class="record-groups">${records.length?[...groups.values()].map(renderGroup).join(''):`<div class="empty-state"><div class="empty-symbol">${icon('file')}</div><h3>No ${label(currentCategory).toLowerCase()} records</h3>${currentCategory==='impact'?'<p>No evaluation results provided</p>':''}</div>`}</div>`;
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
  if(count)count.textContent=`${selected.length} selected`;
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
  $('#breadcrumb').textContent='Activities / Details';
  main.innerHTML=`<a class="back-link" href="#activities">${icon('back')} Activities</a><div class="page-heading"><div><div class="title-line"><h1>${esc(sampleText(activity.activity_name,activity.is_demo))}</h1>${activity.is_demo?'<span class="badge outline">Sample data</span>':''}</div><p>${esc(sampleText(activity.project_name,activity.is_demo)||'No project')} <span class="meta-divider">／</span> ${esc(activity.activity_date||'No date')}</p></div><div class="actions"><button class="btn" data-action="edit-activity">${icon('edit')} Edit</button><a class="btn primary" href="#report/${activity.id}">Preview report ${icon('arrow')}</a></div></div>
  <div class="workspace-grid"><div class="workspace-main"><section class="panel"><div class="tabs" role="tablist" aria-label="Report categories">${['stakeholders','inputs','outputs','impact'].map(c=>`<button class="tab ${currentCategory===c?'selected':''}" role="tab" id="tab-${c}" aria-controls="category-panel" aria-selected="${currentCategory===c}" tabindex="${currentCategory===c?0:-1}" data-action="tab" data-category="${c}">${label(c)} <span class="count">${activity.records.filter(r=>r.category===c).length}</span></button>`).join('')}</div><div class="record-area" id="category-panel" role="tabpanel" aria-labelledby="tab-${currentCategory}">${categoryPanel()}</div></section>
  <details class="observation-section panel"><summary>Observations & transcripts <span class="count">${activity.records.filter(r=>r.category==='observations').length}</span></summary><div class="observation-body"><div class="section-head"><span></span><button class="btn small" data-action="add-observation">${icon('plus')} Add record</button></div><div class="records">${activity.records.filter(r=>r.category==='observations').map(renderRecord).join('')||'<p class="muted helper">No observations yet</p>'}</div></div></details></div>
  <aside class="workspace-side"><section class="panel side-panel"><div class="section-head"><h2>Source files</h2><span class="count">${activity.files.length}</span></div><button class="upload-btn" data-action="upload-excel">${icon('file')}<span>Upload Excel</span>${icon('plus')}</button><button class="upload-btn" data-action="upload-media">${icon('image')}<span>Upload media</span>${icon('plus')}</button>${activity.files.map(f=>`<div class="file-item"><strong>${esc(f.name)}</strong><div class="file-meta"><span>${(f.size/1024).toFixed(1)} KB</span><a href="/api/files/${f.id}" aria-label="Download ${esc(f.name)}">Download</a></div>${badge(f.status)}${f.warning?`<details class="file-details"><summary>Processing details</summary><p>${esc(sourceText(f.warning))}</p></details>`:''}</div>`).join('')}</section></aside></div>`;
  main.querySelector('[role=tablist]').addEventListener('keydown',e=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;e.preventDefault();const cats=['stakeholders','inputs','outputs','impact'];let i=cats.indexOf(currentCategory);i=e.key==='Home'?0:e.key==='End'?3:(i+(e.key==='ArrowRight'?1:3))%4;selectedRecordIds.clear();currentCategory=cats[i];renderWorkspace();$('#tab-'+currentCategory).focus();});
  syncSelectionControls();
}

function recordForm(record=null,category=currentCategory) {
  category=record?.category||category;
  const types={...categoryFields(category)};
  if(record)for(const [k,v] of Object.entries(record.fields))if(!types[k])types[k]=typeof v==='number'?'number':'text';
  const keys=record?Object.keys(record.fields):Object.keys(types);
  openModal(record?'Edit record':`Add ${label(category).toLowerCase()} record`,`<p class="helper">Changes require another review.</p><form id="record-form">${field('title',sampleText(record?.title,activity.is_demo),'text',true)}<div class="form-grid">${keys.map(k=>field(k,displayValue(k,record?.fields[k],activity.is_demo),types[k])).join('')}</div>${actionsFooter('Save record')}</form>`);
  $('#record-form').addEventListener('submit',e=>{e.preventDefault();formSubmit(e.target,async fd=>{const fields={};for(const k of keys){const value=fd.get(k).trim();fields[k]=record&&value===String(displayValue(k,record.fields[k],activity.is_demo)??'')?record.fields[k]:value===''?null:['number','integer'].includes(types[k])?Number(value):value;}const title=record&&fd.get('title')===sampleText(record.title,activity.is_demo)?record.title:fd.get('title');const body={category,title,fields};if(!record)body.source={kind:'manual',label:'Manual entry'};activity=await api(record?`/records/${record.id}`:`/activities/${activity.id}/records`,record?'PATCH':'POST',body);modal.close();renderWorkspace();toast('Record saved. Ready for review.');});});
}

function deleteRecord(record) {
  openModal('Delete record',`<p>This permanently removes <strong>${esc(sampleText(record.title,activity.is_demo))}</strong> from this analysis. The original uploaded file will remain available.</p><form id="delete-form"><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button class="btn" type="button" data-action="close-modal">Cancel</button><button class="btn danger" type="submit">Delete record</button></div></form>`);
  $('#delete-form').addEventListener('submit',e=>{e.preventDefault();formSubmit(e.target,async()=>{activity=await api(`/records/${record.id}`,'DELETE');modal.close();renderWorkspace();toast('Record deleted.');});});
}

function deleteSelectedRecords(records) {
  openModal('Delete selected records',`<p>This permanently removes <strong>${records.length} selected record${records.length===1?'':'s'}</strong> from this analysis. Original uploaded files will remain available.</p><form id="delete-selected-form"><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button class="btn" type="button" data-action="close-modal">Cancel</button><button class="btn danger" type="submit">Delete ${records.length} record${records.length===1?'':'s'}</button></div></form>`);
  $('#delete-selected-form').addEventListener('submit',e=>{e.preventDefault();formSubmit(e.target,async()=>{const ids=records.map(record=>record.id);activity=await api(`/activities/${activity.id}/delete-records`,'POST',{record_ids:ids});ids.forEach(id=>selectedRecordIds.delete(id));modal.close();renderWorkspace();toast(`${ids.length} records deleted.`);});});
}

function uploadForm(kind) {
  const accept=kind==='excel'?'.xlsx,.xls':'.png,.jpg,.jpeg,.webp,.mp3,.wav,.m4a,.mp4,.mov';
  const notice=kind==='excel'?'The entire workbook will be imported into this analysis. Review extracted records before confirming them.':'The file will be saved locally. Media extraction is not connected yet.';
  openModal(kind==='excel'?'Upload Excel':'Upload media',`<p class="helper upload-notice">${notice}</p><form id="upload-form"><div class="form-field"><label for="upload-file">Choose file</label><input id="upload-file" type="file" accept="${accept}" required><p class="helper">Maximum 12 MB per file</p></div>${actionsFooter('Upload file')}</form>`);
  $('#upload-form').addEventListener('submit',e=>{e.preventDefault();formSubmit(e.target,async()=>{const f=$('#upload-file').files[0];if(!f)throw new Error('Choose a file first.');if(f.size>12*1024*1024)throw new Error('Maximum file size is 12 MB.');const content=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=()=>reject(new Error('Could not read this file.'));reader.readAsDataURL(f);});activity=await api(`/activities/${activity.id}/files`,'POST',{name:f.name,content});modal.close();renderWorkspace();toast('File saved.');});});
}

function renderReport() {
  const confirmed=activity.records.filter(r=>r.review_status==='confirmed'&&r.category!=='observations').length;
  $('#breadcrumb').textContent='Activities / Report';
  main.innerHTML=`<a class="back-link" href="#activity/${activity.id}">${icon('back')} Back to activity</a><div class="page-heading"><div><h1>Report preview</h1><p>Confirmed records: ${confirmed}</p></div><div class="actions"><a class="btn" href="/api/activities/${activity.id}/export">Download JSON</a><a class="btn primary" href="/api/activities/${activity.id}/report?download=1">${icon('download')} Download report</a></div></div><iframe class="report-frame" title="Activity report" src="/api/activities/${activity.id}/report" sandbox="allow-same-origin"></iframe>`;
}

async function route() {
  const generation=++routeGeneration;
  const [view,id]=location.hash.replace('#','').split('/');
  const section=['projects','project'].includes(view)?'#projects':'#activities';
  document.querySelectorAll('.nav-link').forEach(link=>link.classList.toggle('active',link.getAttribute('href')===section));
  main.innerHTML='<div class="loading-state">Loading…</div>';
  try {
    if(view==='projects'){const data=await api('/projects');if(generation!==routeGeneration)return;activity=null;renderProjects(data);}
    else if(view==='project'&&id){const data=await api(`/projects/${encodeURIComponent(id)}`);if(generation!==routeGeneration)return;activity=null;renderProject(data);}
    else if(['activity','report'].includes(view)&&id){const data=await api(`/activities/${encodeURIComponent(id)}`);if(generation!==routeGeneration)return;activity=data;view==='report'?renderReport():renderWorkspace();}
    else {const data=await api('/activities');if(generation!==routeGeneration)return;activities=data;activity=null;renderList();}
  }catch(e){main.innerHTML=`<div class="empty-state"><h1>Could not open this page.</h1><p>${esc(e.message)}</p><a class="btn" href="#activities">Back to activities</a></div>`;}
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
    if(action==='demo'){setButtonBusy(button,true);const result=await api('/demo','POST',{});location.hash=`activity/${result.id}`;}
    if(action==='tab'){selectedRecordIds.clear();currentCategory=button.dataset.category;renderWorkspace();$('#tab-'+currentCategory).focus();}
    if(action==='add-record')recordForm();
    if(action==='add-observation')recordForm(null,'observations');
    if(action==='edit-record')recordForm(activity.records.find(r=>r.id===button.dataset.id));
    if(action==='delete-record')deleteRecord(activity.records.find(r=>r.id===button.dataset.id));
    if(action==='confirm'){setButtonBusy(button,true);activity=await api(`/records/${button.dataset.id}/confirm`,'POST',{});selectedRecordIds.delete(button.dataset.id);renderWorkspace();toast('Record confirmed.');}
    if(action==='reopen'){const record=activity.records.find(r=>r.id===button.dataset.id);groupsToOpen.add(groupStateKey([record]));setButtonBusy(button,true);activity=await api(`/records/${button.dataset.id}/reopen`,'POST',{});selectedRecordIds.delete(button.dataset.id);renderWorkspace();toast('Record returned to review.');}
    if(action==='confirm-selected'){const current=categoryRecords();const ids=current.filter(record=>record.review_status!=='confirmed'&&selectedRecordIds.has(record.id)).map(record=>record.id);if(!ids.length)return;setButtonBusy(button,true);activity=await api(`/activities/${activity.id}/confirm`,'POST',{record_ids:ids});current.forEach(record=>selectedRecordIds.delete(record.id));renderWorkspace();toast(`${ids.length} records confirmed.`);}
    if(action==='reopen-selected'){const current=categoryRecords();const records=current.filter(record=>record.review_status==='confirmed'&&selectedRecordIds.has(record.id));const ids=records.map(record=>record.id);if(!ids.length)return;records.forEach(record=>groupsToOpen.add(groupStateKey([record])));setButtonBusy(button,true);activity=await api(`/activities/${activity.id}/reopen`,'POST',{record_ids:ids});current.forEach(record=>selectedRecordIds.delete(record.id));renderWorkspace();toast(`${ids.length} records returned to review.`);}
    if(action==='delete-selected'){const records=categoryRecords().filter(record=>selectedRecordIds.has(record.id));if(records.length)deleteSelectedRecords(records);}
    if(action==='source'){const record=activity.records.find(r=>r.id===button.dataset.id);openModal('Source',`<p class="muted">${esc(sampleText(record.title,activity.is_demo))}</p><p>Source: ${esc(sourceText(record.source.label)||"Not provided")}</p><details class="source-details"><summary>Source fields</summary><pre class="code">${esc(JSON.stringify(record.source,null,2))}</pre></details>${record.source.file_id?`<a class="btn" href="/api/files/${esc(record.source.file_id)}">Download original</a>`:''}<div class="modal-actions"><button class="btn" data-action="close-modal">Close</button></div>`);}
    if(action==='upload-excel')uploadForm('excel');
    if(action==='upload-media')uploadForm('media');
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
