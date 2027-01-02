'use strict';
// Workspace presentation layer. Existing extraction and record APIs remain usable.
const workspaceTabs = ['overview','evidence','data','review','impact','report'];
let workspacePage = 'overview', workspaceActivityId = null;
let dataQuery = '', dataStatus = 'active', dataSort = 'source', dataView = 'table', dataGroup = 'default', dataPage = 0;
// Set when SROI data is opened from an uploaded file: {ids, name, target}. Shows only that file's records and marks the clicked one.
let dataFocus = null;
const collapsedWorkbooks=new Set();
let reviewQueue = 'pending', evidenceQuery = '', listStatus = 'all', listProject = 'all', currentProject = null;
let overviewScope = 'confirmed', lastRoutedHash = '';
let archiveSelectionMode=false,archiveBusy=false,archiveVisibleIds=[];
const archiveSelectedIds=new Set();
const pageSize = 50, customColumns = {}, rawCache = new Map();
const groupPendingState = new Map();
let rawFile = null, rawSheet = '', rawPage = 0;
let rawTarget = null;
let rawReturnView = null;
const lastViewedRecords = new Map();
const rawSelected = new Set();
const fmt = value => present(value) ? (typeof value==='number' ? fmtNumber(value) : esc(value)) : `<span class="null-value">${t('common.null')}</span>`;
const nativeOpenModal = openModal;
openModal = (title,content) => {
  modal.classList.remove('detail-drawer','raw-dialog','map-dialog');
  delete modal.dataset.recordId;delete modal.dataset.recordView;delete modal.dataset.recordField;
  nativeOpenModal(title,content);
  modal.scrollTop=0;
};
const nativeBadge = badge;
badge = status => {const cls={excluded:'outline',saved:'green',no_records:'amber',needs_setup:'amber',needs_mapping:'amber'}[status];return cls?`<span class="badge ${cls}">${label(status)}</span>`:nativeBadge(status);};

activityForm = async function(edit=false,projectId='') {
  const a=edit?activity:{project_id:projectId}, projectList=await api('/projects');
  // Legacy activities keep their free-text project label until assigned to a project.
  const legacy=edit&&!a.project_id?a.project_name:'';
  const projectSelect=`<div class="form-field"><label for="f-project_id">${t('ws.project')}</label><select id="f-project_id" name="project_id"><option value="">${t('ws.no_project')}</option>${projectList.map(p=>`<option value="${p.id}" ${p.id===a.project_id?'selected':''}>${esc(p.name)}</option>`).join('')}</select>${legacy?`<p class="helper">${t('ws.previous_project_label',{label:esc(legacy)})}</p>`:''}<input type="hidden" name="project_name" value="${esc(legacy)}"></div>`;
  openModal(edit?t('ws.activity_details'):t('ws.new_activity'),`<form id="activity-form">${field('activity_name',a.activity_name,'text',true)}<div class="form-grid">${projectSelect}${field('organization_name',a.organization_name)}${field('reporting_period',a.reporting_period)}${field('activity_date',a.activity_date,'date')}${field('activity_time',a.activity_time)}${field('location',a.location)}</div>${field('notes',a.notes,'long')}${actionsFooter(edit?t('common.save_changes'):t('ws.create_activity'))}</form>`);
  $('#activity-form').onsubmit=e=>{e.preventDefault();formSubmit(e.target,async fd=>{activity=await api(edit?`/activities/${a.id}`:'/activities',edit?'PATCH':'POST',Object.fromEntries(fd));modal.close();if(edit)renderWorkspace();else location.hash=`activity/${activity.id}/overview`;toast(t('ws.activity_saved'));});};
};

renderList = function(query='') {
  $('#breadcrumb').textContent=t('shell.activities');
  const pending=activities.reduce((sum,a)=>sum+a.pending_count,0);
  main.innerHTML=`<div class="page-heading"><div><span class="eyebrow">${t('ws.workspace')}</span><h1>${t('shell.activities')}</h1><p>${t('ws.list_summary',{n:activities.length,pending})}</p></div><div class="actions">${activities.length?`<button type="button" class="btn" data-archive-picker>${icon('archive')} ${t('archive.action')}</button>`:''}<button class="btn primary" data-action="new">${icon('plus')} ${t('ws.new_activity')}</button></div></div><section class="panel"><div class="data-toolbar"><div class="search">${icon('search')}<input id="activity-search" type="search" value="${esc(query)}" aria-label="${t('ws.search_activities')}" placeholder="${t('ws.search_activities_placeholder')}"></div><select id="list-status" aria-label="${t('ws.filter_activity_status')}"><option value="all">${t('ws.all_statuses')}</option><option value="draft">${t('common.draft')}</option><option value="review">${t('common.in_review')}</option><option value="ready">${t('common.reviewed')}</option></select><select id="list-project" aria-label="${t('ws.filter_by_project')}"><option value="all">${t('ws.all_projects')}</option><option value="">${t('ws.no_project')}</option>${unique(activities.map(a=>a.project?.id)).map(id=>`<option value="${id}">${esc(activities.find(a=>a.project?.id===id).project.name)}</option>`).join('')}</select><button class="btn text" data-action="demo">${t('ws.open_sample')}</button></div><div id="activity-list"></div></section>`;
  $('#list-status').value=listStatus;
  $('#list-project').value=listProject;if($('#list-project').value!==listProject){listProject='all';$('#list-project').value='all';}
  bindSearchInput($('#activity-search'),value=>listRows(value));
  $('#list-status').onchange=e=>{listStatus=e.target.value;listRows($('#activity-search').value);};
  $('#list-project').onchange=e=>{listProject=e.target.value;listRows($('#activity-search').value);};
  listRows(query);
};
function archiveSelectionToolbar(){
  return `<div class="batch-toolbar" role="toolbar" aria-label="${t('archive.keep')}"><label class="select-all"><input type="checkbox" data-archive-all ${archiveBusy?'disabled':''}> ${t('ws.select_page')}</label><span role="status">${t('ws.n_selected',{n:archiveSelectedIds.size})}</span><div class="actions"><button type="button" class="btn danger" data-archive-submit ${!archiveSelectedIds.size||archiveBusy?'disabled':''}>${icon('archive')} ${t('archive.selected')}</button><button type="button" class="btn" data-archive-cancel ${archiveBusy?'disabled':''}>${t('common.cancel')}</button></div></div>`;
}
function toggleArchiveRow(id){
  archiveSelectedIds.has(id)?archiveSelectedIds.delete(id):archiveSelectedIds.add(id);
  listRows($('#activity-search').value);
  main.querySelector(`[data-activity-id="${id}"]`)?.focus();
}
document.addEventListener('click',async event=>{
  const query=()=>$('#activity-search')?.value||'';
  if(event.target.closest('[data-archive-picker]')){
    if(archiveBusy)return;
    archiveSelectionMode=true;renderList(query());return;
  }
  if(!archiveSelectionMode)return;
  const cancel=event.target.closest('[data-archive-cancel]'),all=event.target.closest('[data-archive-all]'),submit=event.target.closest('[data-archive-submit]');
  const row=event.target.closest('.activity-row[data-activity-id]');
  if(!cancel&&!all&&!submit&&!row)return;
  event.preventDefault();event.stopImmediatePropagation();if(archiveBusy)return;
  if(cancel){archiveSelectionMode=false;archiveSelectedIds.clear();renderList(query());return;}
  if(all){const select=!archiveVisibleIds.length?false:!archiveVisibleIds.every(id=>archiveSelectedIds.has(id));archiveVisibleIds.forEach(id=>select?archiveSelectedIds.add(id):archiveSelectedIds.delete(id));listRows(query());return;}
  if(row){toggleArchiveRow(row.dataset.activityId);return;}
  if(submit){
    const selected=activities.filter(a=>archiveSelectedIds.has(a.id));if(!selected.length)return;
    if(!(await askConfirm(t('archive.confirm_selected',{n:selected.length,names:selected.map(a=>a.activity_name).join('、')}),{ok:t('archive.action')})))return;
    archiveBusy=true;listRows(query());
    try{
      for(const a of selected){await api(`/activities/${a.id}/trash`,'POST',{});archiveSelectedIds.delete(a.id);}
      archiveSelectionMode=false;await route();toast(t('archive.completed',{n:selected.length}));
    }catch(error){activities=await api('/activities');renderList(query());toast(error.message);}
    finally{archiveBusy=false;if(archiveSelectionMode)listRows(query());}
  }
},true);
document.addEventListener('keydown',event=>{
  const row=event.target.closest('.activity-row[data-activity-id]');
  if(!archiveSelectionMode||!row||!['Enter',' '].includes(event.key))return;
  event.preventDefault();event.stopImmediatePropagation();if(!archiveBusy)toggleArchiveRow(row.dataset.activityId);
},true);
// Archive: activities moved here keep all their content and change history and can be restored. Permanent delete
// removes everything; one line (name, counts, time) stays in the deletion log.
function renderTrash(data){
  $('#breadcrumb').textContent=`${t('shell.activities')} / ${t('trash.title')}`;
  const rows=data.activities.map(a=>`<tr><td><strong>${esc(a.activity_name)}</strong><span class="subtext">${esc(a.project_name||t('common.not_provided'))}</span></td><td>${esc(fmtDateTime(a.deleted_at))}</td><td>${a.record_count}</td><td>${a.file_count}</td><td><div class="actions"><button type="button" class="btn small" data-activity-restore="${a.id}">${t('trash.restore')}</button><a class="btn small" href="#activity/${a.id}/overview">${t('common.open')}</a><button type="button" class="btn small danger-text" data-activity-purge="${a.id}" data-name="${esc(a.activity_name)}" data-records="${a.record_count}" data-files="${a.file_count}">${t('trash.purge')}</button></div></td></tr>`).join('');
  const log=data.deletions.map(d=>`<li><strong>${esc(d.activity_name)}</strong> <time>${esc(fmtDateTime(d.deleted_at))}</time><span class="subtext">${t('trash.log_line',{records:d.summary.records,files:(d.summary.files||[]).length})}</span></li>`).join('');
  main.innerHTML=`<a class="back-link" href="#activities">${icon('back')} ${t('shell.activities')}</a><div class="page-heading"><div><h1>${t('trash.title')}</h1><p>${t('trash.help')}</p></div></div><section class="panel">${rows?`<div class="table-scroll"><table class="dense-table"><thead><tr><th>${t('ws.col_activity_project')}</th><th>${t('trash.moved_at')}</th><th>${t('ws.records')}</th><th>${t('ws.files')}</th><th>${t('common.actions')}</th></tr></thead><tbody>${rows}</tbody></table></div>`:empty(t('trash.empty_title'),t('trash.empty_text'))}</section>${log?`<section class="panel trash-log"><h2>${t('trash.log_title')}</h2><ul>${log}</ul></section>`:''}`;
}
document.addEventListener('click',async e=>{
  const trash=e.target.closest('[data-activity-trash]'),restore=e.target.closest('[data-activity-restore]'),purge=e.target.closest('[data-activity-purge]');
  const button=trash||restore||purge;if(!button)return;
  e.preventDefault();e.stopImmediatePropagation();
  try{
    if(trash){
      if(!(await askConfirm(t('trash.confirm_move',{name:activity.activity_name,records:activity.records.length,files:activity.files.length}),{ok:t('trash.move')})))return;
      setButtonBusy(button,true);await api(`/activities/${activity.id}/trash`,'POST',{});toast(t('trash.moved',{name:activity.activity_name}));location.hash='activities';
    }
    if(restore){
      setButtonBusy(button,true);const restored=await api(`/activities/${restore.dataset.activityRestore}/restore`,'POST',{});toast(t('trash.restored',{name:restored.activity_name}));
      if(location.hash.startsWith('#trash'))route();else{activity=restored;renderWorkspace();}
    }
    if(purge){
      if(!(await askConfirm(t('trash.confirm_purge',{name:purge.dataset.name,records:purge.dataset.records,files:purge.dataset.files}),{ok:t('common.delete'),danger:true})))return;
      setButtonBusy(button,true);await api(`/activities/${purge.dataset.activityPurge}`,'DELETE');toast(t('trash.purged',{name:purge.dataset.name}));route();
    }
  }catch(error){toast(error.message);if(button.isConnected)setButtonBusy(button,false);}
},true);
listRows = function(query) {
  const rows=activities.filter(a=>[a.activity_name,a.project_name,a.organization_name,a.reporting_period].join(' ').toLowerCase().includes(query.toLowerCase())).filter(a=>listStatus==='all'||(listStatus==='draft'?!a.record_count:listStatus==='review'?a.pending_count>0:a.record_count>0&&!a.pending_count)).filter(a=>listProject==='all'||(a.project?.id||'')===listProject);
  archiveVisibleIds=rows.map(a=>a.id);
  $('#activity-list').innerHTML=(archiveSelectionMode?archiveSelectionToolbar():'')+(rows.length?activityTable(rows):activities.length?empty(t('ws.no_activities_found'),t('ws.no_activities_found_text')):firstActivityHtml());
  const all=main.querySelector('[data-archive-all]');if(all){const n=archiveVisibleIds.filter(id=>archiveSelectedIds.has(id)).length;all.checked=!!n&&n===archiveVisibleIds.length;all.indeterminate=n>0&&n<archiveVisibleIds.length;}

};
// The very first visit: what this tool does and two ways to start, instead of an empty search result.
function firstActivityHtml(){
  return `<div class="empty-state first-use"><div class="empty-symbol">${icon('file')}</div><h3>${t('ws.first_title')}</h3><p>${t('ws.first_text')}</p><ol class="first-steps"><li>${t('ws.first_step_upload')}</li><li>${t('ws.first_step_review')}</li><li>${t('ws.first_step_impact')}</li><li>${t('ws.first_step_report')}</li></ol><div class="actions"><button class="btn primary" data-action="new">${icon('plus')} ${t('ws.new_activity')}</button><button class="btn" data-action="demo">${t('ws.open_sample')}</button></div></div>`;
}
function activityTable(rows) {
  return `<div class="table-scroll"><table class="dense-table"><thead><tr>${archiveSelectionMode?`<th>${t('archive.select')}</th>`:''}<th>${t('ws.col_activity_project')}</th><th>${t('ws.organization')}</th><th>${t('ws.period')}</th><th>${t('ws.files')}</th><th>${t('ws.records')}</th><th>${t('label.review')}</th><th>${t('ws.updated')}</th></tr></thead><tbody>${rows.map(a=>`<tr class="activity-row ${archiveSelectionMode&&archiveSelectedIds.has(a.id)?'selected':''}" data-activity-id="${a.id}" tabindex="0" role="${archiveSelectionMode?'row':'link'}" aria-label="${t('ws.open_name',{name:esc(a.activity_name)})}">${archiveSelectionMode?`<td><input type="checkbox" data-archive-select="${a.id}" aria-label="${t('archive.select')} ${esc(a.activity_name)}" ${archiveSelectedIds.has(a.id)?'checked':''} ${archiveBusy?'disabled':''}></td>`:''}<td><strong>${esc(a.activity_name)}</strong>${a.is_demo?`<span class="badge outline">${t('common.sample')}</span>`:''}<span class="subtext">${esc(a.project_name||t('common.not_provided'))}</span></td><td>${fmt(a.organization_name)}</td><td>${fmt(a.reporting_period||a.activity_date)}</td><td>${a.file_count}</td><td>${a.record_count}</td><td>${a.pending_count?`<span class="badge amber">${t('ws.n_pending',{n:a.pending_count})}</span>`:a.record_count?`<span class="badge green">${t('common.reviewed')}</span>`:`<span class="badge outline">${t('common.draft')}</span>`}</td><td>${esc(fmtDate(a.updated_at))}</td></tr>`).join('')}</tbody></table></div>`;
}
function empty(title,text='') { return `<div class="empty-state"><div class="empty-symbol">${icon('folder')}</div><h3>${esc(title)}</h3>${text?`<p>${esc(text)}</p>`:''}</div>`; }
function metricCard(name,value,note='',key='',pending='') {return `<${key?'button':'div'} class="metric-card" ${key?'type="button" data-rt="'+key+'"':''}><span>${esc(name)}</span><strong>${fmt(value)}</strong>${pending?`<small class="pending-metric">${esc(pending)}</small>`:note?`<small>${esc(note)}</small>`:''}</${key?'button':'div'}>`;}
const DATA_TABS=['all','stakeholders','inputs','outputs','impact','observations','survey'];
function scopeRecords() {return activity.records.filter(r=>r.review_status!=='excluded');}
function queueMatches(record) {
  if(record.review_status==='excluded')return false;
  if(reviewQueue==='pending')return record.review_status==='pending_review';
  if(reviewQueue==='all')return record.review_status==='pending_review'||record.issues?.length;
  // A hint queue lists what still waits for a person: a confirmed or excluded record has been looked at.
  return record.review_status==='pending_review'&&record.issues?.some(issue=>issue.kind===reviewQueue);
}
function filteredRecords() {
  let records=activity.records.filter(r=>workspacePage==='review'?queueMatches(r):inDataTab(r,currentCategory));
  if(workspacePage!=='review'&&dataFocus)records=records.filter(r=>dataFocus.ids.has(r.id));
  else if(workspacePage!=='review')records=records.filter(r=>dataStatus==='all'||(dataStatus==='active'?r.review_status!=='excluded':r.review_status===dataStatus));
  records=records.filter(r=>[r.title,r.category,...Object.values(r.fields),...Object.values(r.source)].join(' ').toLowerCase().includes(dataQuery.toLowerCase()));
  if(dataSort==='title')records.sort((a,b)=>a.title.localeCompare(b.title));
  if(dataSort==='organization')records.sort((a,b)=>String(a.fields.organization_name||'').localeCompare(String(b.fields.organization_name||'')));
  if(dataSort==='updated')records.sort((a,b)=>b.updated_at.localeCompare(a.updated_at));
  // Pending review first, then confirmed, then excluded; the chosen order applies within each (stable sort).
  const rank={pending_review:0,confirmed:1,excluded:2};
  records.sort((a,b)=>(rank[a.review_status]??1)-(rank[b.review_status]??1));
  return records;
}
categoryRecords = () => {
  const {survey,rest}=splitSurvey(filteredRecords());
  return [...survey,...rest.slice(dataPage*pageSize,(dataPage+1)*pageSize)];
};
// A questionnaire is stored one question per record in several categories (ratings → impact, choice and open
// questions → observations, respondents/speakers → stakeholders/inputs/outputs). Screens show it as one unit.
const SURVEY_PARTS=[['rating','ws.survey_part.rating'],['choice','ws.survey_part.choice'],['text','ws.survey_part.text'],['derived','ws.survey_part.derived']];
function surveyKey(r){const s=r.source||{};return s.survey?`${s.file_id||''}::${s.sheet_name||''}`:'';}
function surveyPart(r){const rule=r.source.survey.rule||'';return rule==='rating_distribution'?'rating':rule==='open_text'?'text':/_counts$/.test(rule)?'choice':'derived';}
// Categories and the questionnaire source view reference the same record IDs.
// Questionnaire is an alternate view, not an additional report category.
function inDataTab(r,tab){
  if(tab==='survey')return !!surveyKey(r);
  if(tab==='all')return true;
  return r.category===tab;
}
function dataTabCount(tab){
  const rows=activity.records.filter(r=>inDataTab(r,tab)&&r.review_status!=='excluded');
  return tab==='survey'?new Set(rows.map(surveyKey)).size:rows.length;
}
function splitSurvey(records){
  return {survey:records.filter(surveyKey),rest:records.filter(r=>!surveyKey(r))};
}
function openSurveyView(key){
  const rows=activity.records.filter(r=>surveyKey(r)===key);if(!rows.length)return;
  const src=rows[0].source;
  dataFocus={ids:new Set(rows.map(r=>r.id)),name:[src.file_name,src.sheet_name].filter(Boolean).join(' › '),target:''};
  currentCategory='survey';dataStatus='all';dataQuery='';dataPage=0;selectedRecordIds.clear();
  groupsToOpen.add([activity.id,'survey',key].join(':::'));
  workspacePage='data';
  if(location.hash!==`#activity/${activity.id}/data`)location.hash=`activity/${activity.id}/data`;
  renderWorkspace();
}
const surveyGroupsSeen=new Set();
function surveyGroupOpen(key,defaultOpen=false){
  if(!surveyGroupsSeen.has(key)){surveyGroupsSeen.add(key);if(defaultOpen)expandedGroupKeys.add(key);}
  if(groupsToOpen.delete(key))expandedGroupKeys.add(key);
  return expandedGroupKeys.has(key)?'open':'';
}
function surveyCards(records){
  const groups=new Map();
  for(const r of records){const k=surveyKey(r);if(!groups.has(k))groups.set(k,[]);groups.get(k).push(r);}
  return [...groups].sort((a,b)=>Number(!a[1].some(r=>r.review_status==='pending_review'))-Number(!b[1].some(r=>r.review_status==='pending_review'))).map(([key,rows])=>{
    const src=rows[0].source, pending=rows.filter(r=>r.review_status==='pending_review').length, bulk=rows.filter(r=>r.review_status==='pending_review'&&surveyPart(r)!=='derived').length;
    const parts=SURVEY_PARTS.map(([part,title])=>[part,title,rows.filter(r=>surveyPart(r)===part)]).filter(([,,list])=>list.length);
    const groupKey=[activity.id,'survey',key,...(currentCategory==='survey'?[]:[currentCategory,workspacePage])].join(':::');
    return `<details class="record-group survey-card" data-group-key="${esc(groupKey)}" ${surveyGroupOpen(groupKey)}><summary><span><strong>${t('ws.survey_card_title',{name:esc(src.file_name||src.label||''),sheet:esc(src.sheet_name||'')})}</strong><small>${parts.map(([,title,list])=>t(title)+' '+list.length).join(' · ')}</small></span><span class="group-meta">${pending?t('ws.n_pending',{n:pending}):t('label.confirmed')}</span></summary>${pending?`<div class="survey-card-actions"><span class="muted">${t('ws.survey_card_hint')}${pending>bulk?` ${t('ws.survey_derived_one_by_one',{n:pending-bulk})}`:''}</span>${bulk?`<button type="button" class="btn small soft" data-work="survey-confirm" data-value="${esc(key)}">${icon('check')} ${t('ws.survey_confirm_all',{n:bulk})}</button>`:''}</div>`:''}${pending<rows.length?`<p class="survey-report-link">${t('usage.data_hint')} <button type="button" class="text-link" data-work="survey-report">${t('usage.data_link')}</button></p>`:''}${parts.map(([part,title,list])=>`<h4 class="survey-part">${t(title)}${part==='derived'?` <small>${t('ws.survey_part.derived_note')}</small>`:''}</h4>${recordsTable(list,part==='rating'?['quantitative_results']:[])}`).join('')}</details>`;
  }).join('');
}
function tableColumns(category=currentCategory) {
  if(customColumns[category])return customColumns[category];
  const shared=(activity.custom_fields||[]).filter(f=>f.category===category).map(f=>f.key);
  return [...(({stakeholders:['participant_group','organization_name','personnel_role'],inputs:['personnel_type','personnel_count','working_hours','total_person_hours','resource_item','resource_quantity'],outputs:['participant_group','organization_name','participant_count','activity_duration_hours'],impact:['evaluation_method','quantitative_results','evidence_reference'],observations:['content_description'],all:['organization_name','participant_group']})[category]||[]),...shared];
}
function recordRow(record,columns) {
  const problems=record.issues?.length||0;
  const focused=dataFocus?.target===record.id&&workspacePage!=='review';
  return `<tr data-detail-record="${record.id}" class="${focused?'focus-target':''}" tabindex="0" aria-label="${t('ws.open_details_for',{name:esc(record.title)})}"><td class="select-cell"><input type="checkbox" data-select-record data-id="${record.id}" aria-label="${t('ws.select_name',{name:esc(record.title)})}" ${selectedRecordIds.has(record.id)?'checked':''}></td><td class="record-name"><button class="cell-link" data-work="detail" data-id="${record.id}">${esc(record.title)}</button><span class="subtext">${esc(record.source.activity_name||label(record.category))}${problems?` · <button class="issue-link" data-work="detail" data-id="${record.id}">${t('ws.n_review_hints',{n:problems})}</button>`:''}</span></td>${columns.map(key=>`<td><button class="cell-edit" data-work="inline" data-id="${record.id}" data-field="${key}" aria-label="${t('ws.edit_field_for',{field:esc(label(key)),name:esc(record.title)})}">${fmt(displayValue(key,record.fields[key]))}</button></td>`).join('')}<td>${badge(record.review_status)}</td><td class="source-cell"><button class="source-link" data-work="detail" data-id="${record.id}">${esc(record.source_label||record.source.label||t('label.manual'))}</button>${surveyKey(record)&&currentCategory!=='survey'?`<button type="button" class="text-link" data-work="survey-view" data-value="${esc(surveyKey(record))}">${t('ws.view_whole_survey')}</button>`:''}<small>${!record.evidence_ids.length&&activity.files.some(f=>f.id===record.source.file_id)?t('ws.from_uploaded_file'):t('ws.n_linked_evidence',{n:record.evidence_ids.length})}</small></td><td><button class="btn icon-btn" data-work="detail" data-id="${record.id}" aria-label="${t('ws.open_name',{name:esc(record.title)})}">${icon('arrow')}</button></td></tr>`;
}
function recordsTable(records,columns=tableColumns()) {
  return `<div class="table-scroll"><table class="dense-table data-table"><thead><tr><th class="select-cell">${t('common.select')}</th><th>${t('ws.record')}</th>${columns.map(key=>`<th>${esc(label(key))}</th>`).join('')}<th>${t('common.status')}</th><th>${t('ws.source_evidence')}</th><th><span class="sr-only">${t('common.details')}</span></th></tr></thead><tbody>${records.map(r=>recordRow(r,columns)).join('')}</tbody></table></div>`;
}
function groupedRecords(records) {
  const groups=new Map();
  for(const r of records) {
    const key=dataGroup==='organization'?r.fields.organization_name||t('ws.organization_not_provided'):dataGroup==='activity'?recordActivity(r):currentCategory==='all'?label(r.category):groupTitle(r);
    if(!groups.has(key))groups.set(key,[]);groups.get(key).push(r);
  }
  return [...groups].map(([title,rows])=>{
    const key=[activity.id,currentCategory,title].join(':::');
    const pending=rows.filter(r=>r.review_status!=='confirmed').length;
    if(groupPendingState.get(key)>0&&!pending)expandedGroupKeys.delete(key);
    groupPendingState.set(key,pending);
    if(groupsToOpen.delete(key))expandedGroupKeys.add(key);
    return `<details class="record-group" data-group-key="${esc(key)}" ${expandedGroupKeys.has(key)?'open':''}><summary><span><strong>${esc(title)}</strong><small>${esc(groupDescription(rows[0].category,rows))}</small></span><span class="group-meta">${t('ws.n_records',{n:rows.length})} · ${pending?t('ws.n_pending',{n:pending}):t('label.confirmed')}</span></summary>${recordsTable(rows)}</details>`;
  }).join('');
}
function bulkToolbar() {
  return `<div class="batch-toolbar"><label class="select-all"><input type="checkbox" data-select-all aria-label="${t('ws.select_all_visible')}"> ${t('ws.select_page')}</label><span class="selection-count" aria-live="polite">${t('ws.n_selected',{n:0})}</span><button class="btn small soft" data-action="confirm-selected" disabled>${icon('check')} ${t('common.confirm')}</button><button class="btn small" data-action="reopen-selected" disabled>${icon('review')} ${t('common.return_to_review')}</button><button class="btn small" data-work="batch-edit" disabled>${t('ws.edit_selected')}</button><button class="btn small" data-work="exclude" disabled>${t('ws.exclude')}</button><button class="btn small danger-text" data-action="delete-selected" disabled>${icon('trash')} ${t('common.delete')}</button></div>`;
}
function dataBody() {
  const {survey,rest:all}=splitSurvey(filteredRecords());
  dataPage=Math.min(dataPage,Math.max(0,Math.ceil(all.length/pageSize)-1));
  const page=all.slice(dataPage*pageSize,(dataPage+1)*pageSize);
  return `<div class="data-toolbar"><div class="search">${icon('search')}<input id="record-query" type="search" aria-label="${t('ws.search_records')}" placeholder="${t('ws.search_records_placeholder')}" value="${esc(dataQuery)}"></div>${workspacePage!=='review'?`<select id="data-status" aria-label="${t('ws.review_status')}">${[['active','ws.active_records'],['all','ws.all_statuses'],['pending_review','label.pending_review'],['confirmed','label.confirmed'],['excluded','label.excluded']].map(([value,key])=>`<option value="${value}" ${dataStatus===value?'selected':''}>${t(key)}</option>`).join('')}</select>`:''}<select id="data-sort" aria-label="${t('ws.sort_records')}">${[['source','ws.sort_source'],['title','ws.sort_title'],['organization','ws.organization'],['updated','ws.sort_updated']].map(([value,key])=>`<option value="${value}" ${dataSort===value?'selected':''}>${t(key)}</option>`).join('')}</select><button class="btn small" data-work="columns">${t('ws.columns')}</button><button class="btn small" data-work="find-replace">${icon('search')} ${t('replace.open')}</button><div class="view-switch" aria-label="${t('ws.data_view')}"><button class="${dataView==='table'?'active':''}" data-work="view" data-value="table" aria-pressed="${dataView==='table'}">${t('ws.view_table')}</button><button class="${dataView==='grouped'?'active':''}" data-work="view" data-value="grouped" aria-pressed="${dataView==='grouped'}">${t('ws.view_grouped')}</button></div></div>${dataView==='grouped'?`<div class="group-controls"><label for="data-group">${t('ws.group_by')}</label><select id="data-group"><option value="default">${t('ws.group_default')}</option><option value="organization">${t('label.organization_name')}</option><option value="activity">${t('ws.group_activity')}</option></select></div>`:''}${workspacePage!=='review'&&dataFocus?`<div class="focus-banner" role="status"><span>${t('ws.focus_file',{name:esc(dataFocus.name),n:dataFocus.ids.size})}</span><button type="button" class="btn small" data-work="focus-clear">${t('ws.focus_clear')}</button></div>`:''}${bulkToolbar()}<div class="table-content">${survey.length?`<div class="survey-cards">${surveyCards(survey)}</div>`:''}${page.length?(dataView==='table'?recordsTable(page):groupedRecords(page)):survey.length?'':empty(t('ws.no_matching_records'),workspacePage==='review'?t('ws.empty_review_queue'):t('ws.empty_data_text'))}</div>${!all.length&&survey.length?'':`<div class="pagination"><span>${t('ws.page_range',{start:all.length?dataPage*pageSize+1:0,end:Math.min((dataPage+1)*pageSize,all.length),total:all.length})}</span><div class="actions"><button class="btn small" data-work="page" data-value="-1" ${dataPage?'':'disabled'}>${t('common.previous')}</button><span>${t('ws.page_of',{page:dataPage+1,pages:Math.max(1,Math.ceil(all.length/pageSize))})}</span><button class="btn small" data-work="page" data-value="1" ${(dataPage+1)*pageSize<all.length?'':'disabled'}>${t('common.next')}</button></div></div>`}`;
}
// One suggested next step on the overview, from where the activity stands (files → review → impact → report).
function nextStepHtml(){
  const pending=activity.records.filter(r=>r.review_status==='pending_review').length;
  const impact=activity.records.some(r=>r.category==='impact'&&r.review_status==='confirmed'&&!r.source?.survey);
  const unsetFiles=activity.files.filter(f=>unresolved(f)).length;
  const [title,text,action]=!activity.files.length&&!activity.records.length?['ws.next.upload','ws.next.upload_text',`<button class="btn primary" data-action="upload-data">${icon('upload')} ${t('ws.import_data')}</button>`]:
    unsetFiles?['ws.next.setup','ws.next.setup_text',`<a class="btn primary" href="#activity/${activity.id}/evidence">${t('ws.next.open_files')}</a>`]:
    pending?['ws.next.review','ws.next.review_text',`<a class="btn primary" href="#activity/${activity.id}/review">${t('ws.next.open_review',{n:pending})}</a>`]:
    !impact?['ws.next.impact','ws.next.impact_text',`<a class="btn primary" href="#activity/${activity.id}/impact">${t('ws.next.open_impact')}</a>`]:
    ['ws.next.report','ws.next.report_text',`<a class="btn primary" href="#activity/${activity.id}/report">${t('imp.step.view_report')}</a>`];
  return `<div class="next-step"><div><strong>${t(title)}</strong><span>${t(text,{n:unsetFiles})}</span></div>${action}</div>`;
}
function overviewPanel() {
  const s=activity.summary, active=scopeRecords(), confirmed=active.filter(r=>r.review_status==='confirmed');
  // Use the same actual-only and exact-count rules as the report summary.
  const exact=r=>r.report_actual&&!(r.source?.kind==='manual_count'&&r.source.approx);
  const selected=(overviewScope==='all'?active:confirmed).filter(exact);
  const pending=active.filter(r=>r.review_status==='pending_review'&&r.report_actual);
  const pendingMetric=(category,key,message)=>{
    const values=pending.filter(r=>r.category===category&&exact(r)).map(r=>r.fields[key]).filter(Number.isFinite);
    return values.length?t(message,{n:fmtNumber(values.reduce((a,b)=>a+b,0))}):'';
  };
  const organizations=rows=>new Set(rows.filter(r=>r.report_actual&&r.category!=='observations')
    .map(r=>r.fields.organization_name).filter(present));
  const newOrgs=organizations(pending);
  for(const name of organizations(confirmed))newOrgs.delete(name);
  const categories=Object.entries(s.categories);
  const all=overviewScope==='all', scopeLabel=all?t('ws.scope_all_label'):t('ws.confirmed_records_only');
  return `${nextStepHtml()}${reviewOverview()}
    <div class="scope-toolbar"><span>${scopeLabel}</span><label for="overview-scope">${t('ws.summary_scope')}</label><select id="overview-scope"><option value="all" ${all?'selected':''}>${t('ws.all_active_records')}</option><option value="confirmed" ${all?'':'selected'}>${t('ws.confirmed_only')}</option></select></div>
    <div class="metrics">
      ${metricCard(t('label.participant_count'),all?s.recorded_participant_attendances:s.participant_attendances,scopeLabel,"participant_count",all?'':pendingMetric('outputs','participant_count','ws.pending_visits'))}
      ${metricCard(t('ws.personnel_hours'),all?s.recorded_personnel_hours:s.personnel_hours,all?t('ws.person_hours_all'):t('ws.person_hours_confirmed'),'total_person_hours',all?'':pendingMetric('inputs','total_person_hours','ws.pending_hours'))}
      ${metricCard(t('ws.organizations'),all?s.recorded_organization_count:s.organization_count,all?t('ws.across_active'):t('ws.across_confirmed'),'organization_name',!all&&newOrgs.size?t('ws.pending_orgs',{n:fmtNumber(newOrgs.size)}):'')}
      ${metricCard(t('ws.supporting_files'),activity.files.length,t('ws.original_files_retained'),'evidence')}
    </div>
    <div class="overview-grid">
      <section class="panel overview-section"><div class="section-head"><h2>${t('ws.data_by_category')}</h2><a class="text-link" href="#activity/${activity.id}/data">${t('ws.open_data')} ${icon('arrow')}</a></div>
        <table class="dense-table"><thead><tr><th>${t('ws.category')}</th><th>${t('ws.total')}</th><th>${t('label.confirmed')}</th><th>${t('ws.progress')}</th></tr></thead><tbody>${categories.map(([c,v])=>`<tr><td><button class="cell-link" data-work="category-link" data-value="${c}">${label(c)}</button></td><td>${v.total}</td><td>${v.confirmed}</td><td><progress value="${v.confirmed}" max="${v.total||1}" aria-label="${t('ws.category_confirmation',{category:label(c)})}"></progress></td></tr>`).join('')}</tbody></table>
        ${!s.categories.impact.confirmed?`<p class="section-note">${t('ws.no_confirmed_impact')}</p>`:''}
      </section>
      <section class="panel overview-section"><div class="section-head"><h2>${t('ws.review_progress')}</h2><a class="text-link" href="#activity/${activity.id}/review">${t('label.review')} ${icon('arrow')}</a></div>
        <div class="progress-number">${active.length?Math.round(100*confirmed.length/active.length):0}<small>${t('ws.percent_confirmed')}</small></div><progress value="${confirmed.length}" max="${active.length||1}" aria-label="${t('ws.review_completion')}"></progress>
        <div class="review-stats"><span>${t('ws.stat_pending',{n:`<strong>${s.pending_count}</strong>`})}</span><span>${t('ws.stat_hints',{n:`<strong>${s.attention_count}</strong>`})}</span><span>${t('ws.stat_excluded',{n:`<strong>${s.excluded_count}</strong>`})}</span></div>
        <div class="coverage"><strong>${t('ws.field_coverage',{value:s.field_coverage===null?t('ws.not_available'):s.field_coverage+'%'})}</strong><p>${t('ws.field_coverage_note')}</p></div>
      </section>
      <section class="panel overview-section"><h2>${t('ws.attendances_by_org')}</h2>${barChart(selected.filter(r=>r.category==='outputs'),'organization_name','participant_count')}</section>
      <section class="panel overview-section"><h2>${t('ws.hours_by_type')}</h2>${barChart(selected.filter(r=>r.category==='inputs'),'personnel_type','total_person_hours')}</section>
    </div>
    <section class="panel overview-section"><div class="section-head"><h2>${t('ws.activity_information')}</h2><div class="actions"><button class="btn small" data-action="duplicate-activity" title="${esc(t('app.duplicate_tip'))}">${icon('plus')} ${t('app.duplicate')}</button><button class="btn small" data-action="edit-activity">${icon('edit')} ${t('common.edit')}</button></div></div><dl class="info-grid">${[[t('ws.project'),activity.project_name],[t('ws.organization'),activity.organization_name],[t('label.reporting_period'),activity.reporting_period||activity.activity_date],[t('label.activity_date'),activity.activity_date],[t('label.activity_time'),activity.activity_time],[t('label.location'),activity.location],[t('label.description'),activity.notes]].map(([key,value])=>`<div><dt>${key}</dt><dd>${fmt(value)}${['activity_date','activity_time','location'].map(k=>label(k)===key?proposalActivitySourceLink(k):'').join('')}</dd></div>`).join('')}</dl></section>`;
}
function barChart(records,groupKey,valueKey) {
  const groups=new Map();
  for(const record of records) {
    const value=record.fields[valueKey];if(typeof value!=='number')continue;
    const key=displayValue(groupKey,record.fields[groupKey])||t('common.not_provided');groups.set(key,(groups.get(key)||0)+value);
  }
  const sorted=[...groups].sort((a,b)=>b[1]-a[1]).slice(0,8), max=Math.max(...sorted.map(([,v])=>v),1);
  return sorted.length?`<div class="bar-chart">${sorted.map(([key,value])=>`<div class="bar-row"><span>${esc(key)}</span><div class="bar-track"><div style="width:${100*value/max}%"></div></div><strong>${fmt(value)}</strong></div>`).join('')}</div><p class="section-note">${overviewScope==='all'?t('ws.all_active_records'):t('ws.confirmed_records_only')} · ${label(valueKey)}${groups.size>8?` · ${t('ws.top_8_groups')}`:''}</p>`:`<p class="chart-empty">${t('ws.no_numeric_data')}</p>`;
}
// Data conflicts (server: conflicts.py). Values are shown side by side with their sources; a person adopts one,
// edits the data, or says both are right with a note. Every decision can be undone.
const conflictKinds={value:'conflict.kind.value',logic:'conflict.kind.logic',name:'conflict.kind.name',approx:'conflict.kind.approx',row:'conflict.kind.row'};
function conflictItem(c,item,i){
  const record=item.ref.record_id?activity.records.find(r=>r.id===item.ref.record_id):null,adopted=c.decision?.decision==='adopt'&&(c.decision.choices||[c.decision.choice]).includes(i),dropped=['reject','manual'].includes(c.decision?.decision)||c.decision?.decision==='adopt'&&!adopted;
  const view=record?`<button type="button" class="btn small" data-work="detail" data-id="${record.id}">${t('conflict.view_source')}</button>`:item.file_id?.startsWith('rec_')?`<button type="button" class="btn small" data-work="detail" data-id="${item.file_id}">${t('conflict.view_source')}</button>`:item.file_id?`<button type="button" class="btn small" data-work="evidence-detail" data-id="${item.file_id}">${t('conflict.view_source')}</button>`:'';
  return `<div class="conflict-item ${adopted?'adopted':''} ${dropped?'dropped':''}"><div class="conflict-value">${esc(item.value||'—')}${item.approx?`<span class="badge outline">${t('conflict.approximate')}</span>`:''}${adopted?`<span class="badge green">${t('conflict.adopted')}</span>`:''}${dropped?`<span class="badge">${t('conflict.not_adopted')}</span>`:''}</div><div class="conflict-src"><strong>${esc(item.ref.clue_id?t('conflict.from_clue'):item.title)}</strong>${item.location?`<span>${esc(item.location)}</span>`:''}${item.quote?`<q>${esc(item.quote)}</q>`:''}</div><div class="actions">${view}${c.open?`<button type="button" class="btn small" data-conflict-adopt="${c.key}" data-choice="${i}">${t('conflict.adopt')}</button>`:''}${record&&c.kind!=='approx'?`<button type="button" class="btn small" data-action="edit-record" data-id="${record.id}">${t('conflict.edit_data')}</button>`:''}</div></div>`;
}
// Count-correction questions: [option label, help shown after choosing]. Keys are written out for the catalog check.
const COUNT_CHOICES={
  measure:{attended:['count_fix.measure.attended','count_fix.measure.attended.help'],online:['count_fix.measure.online','count_fix.measure.online.help'],
    registered:['count_fix.measure.registered','count_fix.measure.registered.help'],responses:['count_fix.measure.responses','count_fix.measure.responses.help']},
  repeat:{each:['count_fix.repeat.each','count_fix.repeat.each.help'],once:['count_fix.repeat.once','count_fix.repeat.once.help']},
  span:{whole:['count_fix.span.whole','count_fix.span.whole.help'],session:['count_fix.span.session','count_fix.span.session.help']}};
const COUNT_UNITS={attended:{each:'count_unit.attended.each',once:'count_unit.attended.once'},online:{each:'count_unit.online.each',once:'count_unit.online.once'},
  registered:{each:'count_unit.registered.each',once:'count_unit.registered.once'},responses:{each:'count_unit.responses.each',once:'count_unit.responses.once'}};
// Decisions saved before the three questions existed.
const COUNT_LEGACY={attendances:['attended','each'],unique_people:['attended','once'],session:['attended','each']};
const countSummary=d=>{const [kind,repeat]=COUNT_LEGACY[d.measure]||[d.measure,d.repeat];return `${d.approx?t('count_fix.approx_short'):''}${d.value} ${t(COUNT_UNITS[kind]?.[repeat]||'count_fix.manual')}`;};
const countChoice=name=>`<select name="${name}" required><option value="">${t('count_fix.choose')}</option>${Object.entries(COUNT_CHOICES[name]).map(([v,[label]])=>`<option value="${v}">${t(label)}</option>`).join('')}</select><span class="helper" data-help="${name}"></span>`;
function conflictCard(c){
  const d=c.decision;
  const fix=(c.fields||[c.field]).includes('participant_count')&&!c.document_report&&!['reject','manual'].includes(d?.decision)?`<button type="button" class="btn small" data-count-fix="${c.key}">${t('count_fix.button')}</button>`:'';
  const footer=c.kind==='approx'&&!['manual','reject'].includes(d?.decision)?`<p class="helper">${t('conflict.approx_help')}</p>${fix?`<div class="conflict-both">${fix}</div>`:''}`:c.open?`<div class="conflict-both"><input type="text" maxlength="500" data-conflict-note="${c.key}" placeholder="${t('conflict.note_placeholder')}" aria-label="${t('conflict.note_placeholder')}"><button type="button" class="btn small" data-conflict-both="${c.key}">${t('conflict.both_right')}</button>${fix}</div>`
    :`<div class="conflict-decided">${d.decision==='both'?`<span class="badge green">${t('conflict.both_right')}</span><input type="text" maxlength="500" data-conflict-note="${c.key}" value="${esc(d.note||'')}" aria-label="${t('conflict.note_placeholder')}"><button type="button" class="btn small" data-conflict-both="${c.key}">${t('conflict.update_note')}</button>`:`<span class="muted">${t('conflict.decided_at',{time:esc(fmtDateTime(d.updated_at))})}</span>`}<button type="button" class="btn small" data-conflict-undo="${c.key}">${t('conflict.undo')}</button>${fix}</div>`;
  const correction=['reject','manual'].includes(d?.decision)?`<div class="upload-notice"><strong>${t(d.decision==='manual'?'count_fix.manual':'count_fix.reject')}</strong>${d.decision==='manual'?`<p>${esc(d.scope)} · ${countSummary(d)} ${esc(d.date||'')}</p><button type="button" class="btn small" data-work="detail" data-id="${d.record_id}">${t('count_fix.review_record')}</button>`:''}<p>${esc(d.note)}</p></div>`:'';
  return `<article class="conflict-card ${c.open?'open':'closed'} kind-${c.kind}"><header><span class="badge ${c.open?'amber':''}">${t(conflictKinds[c.kind])}</span><strong>${esc(c.message)}</strong></header><div class="conflict-items">${c.items.map((item,i)=>conflictItem(c,item,i)).join('')}</div>${correction}${footer}</article>`;
}

document.addEventListener('click',event=>{
  const button=event.target.closest('[data-count-fix]');if(!button)return;
  const c=activity.conflicts.find(c=>c.key===button.dataset.countFix);if(!c)return;
  openModal(t('count_fix.button'),`<p class="upload-notice">${t('count_fix.effect')}</p><form id="count-fix-form"><label>${t('count_fix.action')}<select name="decision" id="count-fix-action"><option value="manual">${t('count_fix.manual')}</option><option value="reject">${t('count_fix.reject')}</option></select></label><div id="count-fix-values"><label>${t('count_fix.q_measure')}${countChoice('measure')}</label><label>${t('count_fix.q_repeat')}${countChoice('repeat')}</label><label>${t('count_fix.q_span')}${countChoice('span')}</label><label id="count-fix-date-label" hidden>${t('count_fix.date')}<input type="date" name="date" id="count-fix-date"></label><label>${t('count_fix.value')}<input type="number" name="value" min="0" step="1" required></label><label class="inline-check"><input type="checkbox" name="approx"> ${t('count_fix.approx_check')}</label><label>${t('count_fix.scope')}<input name="scope" maxlength="160" value="${esc(activity.activity_name)}" required></label></div><label>${t('count_fix.basis')}<textarea name="note" maxlength="500" required rows="3" placeholder="${esc(t('count_fix.basis_placeholder'))}">${esc(c.decision?.note||'')}</textarea></label><p class="helper">${t('count_fix.pending')}</p><p id="form-error" class="form-error" role="alert"></p><div class="modal-actions"><button type="button" class="btn" data-action="close-modal">${t('common.cancel')}</button><button class="btn primary" type="submit">${t('count_fix.save')}</button></div></form>`);
  const form=$('#count-fix-form');
  const sync=()=>{const manual=form.decision.value==='manual',session=manual&&form.span.value==='session';$('#count-fix-values').hidden=!manual;$('#count-fix-values').querySelectorAll('input,select').forEach(el=>el.disabled=!manual);$('#count-fix-date-label').hidden=!session;$('#count-fix-date').required=session;for(const name of ['measure','repeat','span'])form.querySelector(`[data-help="${name}"]`).textContent=form[name].value?t(COUNT_CHOICES[name][form[name].value][1]):'';};
  form.addEventListener('change',sync);sync();
  form.onsubmit=e=>{e.preventDefault();formSubmit(e.target,async fd=>{const body={key:c.key,decision:fd.get('decision'),note:fd.get('note')};if(body.decision==='manual')Object.assign(body,{value:Number(fd.get('value')),measure:fd.get('measure'),repeat:fd.get('repeat'),span:fd.get('span'),approx:fd.get('approx')==='on',scope:fd.get('scope'),date:fd.get('span')==='session'?fd.get('date')||'':''});activity=await api(`/activities/${activity.id}/conflicts`,'PATCH',body);modal.close();renderWorkspace();toast(t('count_fix.saved'));});};
});
function conflictsPanel(){
  const list=[...(activity.conflicts||[])].sort((a,b)=>(b.open-a.open)||((a.kind==='approx')-(b.kind==='approx')));
  return list.length?`<div class="conflict-panel"><p class="helper conflict-intro">${t('conflict.intro')}</p>${list.some(c=>c.document_report)?`<p class="helper">${t('document_report.conflict_help')}</p>`:''}<div class="conflict-list">${list.map(conflictCard).join('')}</div></div>`:empty(t('conflict.none_title'),t('conflict.none_text'));
}
document.addEventListener('click',async e=>{
  const adopt=e.target.closest('[data-conflict-adopt]'),both=e.target.closest('[data-conflict-both]'),undo=e.target.closest('[data-conflict-undo]');
  const button=adopt||both||undo;if(!button)return;
  const key=button.dataset.conflictAdopt||button.dataset.conflictBoth||button.dataset.conflictUndo;
  const body=adopt?{key,decision:'adopt',choice:Number(adopt.dataset.choice)}:both?{key,decision:'both',note:document.querySelector(`[data-conflict-note="${key}"]`)?.value||''}:{key,decision:null};
  setButtonBusy(button,true);
  const excludedBefore=activity.records.filter(r=>r.review_status==='excluded').length;
  try{activity=await api(`/activities/${activity.id}/conflicts`,'PATCH',body);renderWorkspace();
    const n=activity.records.filter(r=>r.review_status==='excluded').length-excludedBefore;
    if(adopt)toast(n>0?t('conflict.adopted_excluded',{n}):t('conflict.adopted_note_only'));}catch(error){toast(error.message);if(button.isConnected)setButtonBusy(button,false);}
});
// Change history: every change keeps what changed (before → after). The server has one shared login, so who
// made a change is not recorded.
const historyFields={status:'history.field.status',title:'history.field.title',text:'history.field.text',location:'history.field.location',purpose:'history.field.purpose',evidence:'history.field.evidence',citations:'history.field.citations',decision:'history.field.decision',attendance_rows:'history.field.attendance_rows',survey_rows:'history.field.survey_rows'};
const historyEntities={record:'history.entity.record',file:'history.entity.file',slide:'history.entity.slide',conflict:'history.entity.conflict',activity:'history.entity.activity'};
function historyValue(value){
  if(value==null||value==='')return '—';
  if(Array.isArray(value))return value.length?value.map(historyValue).join('、'):'—';
  if(typeof value==='object'){
    if(value.decision)return value.decision==='adopt'?t('history.decision.adopt',{value:value.adopted??''}):t('history.decision.both',{note:value.note||'—'});
    return Object.entries(value).filter(([k])=>k!=='updated_at').map(([k,v])=>`${k}: ${historyValue(v)}`).join('；');
  }
  if(typeof value==='string'&&['pending_review','confirmed','excluded','integrated'].includes(value))return label(value);
  return typeof value==='number'?fmtNumber(value):String(value);
}
function historyDetails(event){
  const d=event.details||{},parts=[];
  if(d.changes?.length)parts.push(`<ul class="history-changes">${d.changes.map(c=>`<li><span>${esc(historyFields[c.field]?t(historyFields[c.field]):label(c.field))}</span> <del>${esc(historyValue(c.before))}</del> → <ins>${esc(historyValue(c.after))}</ins></li>`).join('')}</ul>`);
  if(d.before?.fields)parts.push(`<details class="history-snapshot"><summary>${t('history.deleted_content')}</summary><ul>${Object.entries(d.before.fields).map(([k,v])=>`<li>${esc(label(k))}：${esc(historyValue(v))}</li>`).join('')}</ul></details>`);
  if(d.after?.fields&&event.action!=='imported')parts.push(`<details class="history-snapshot"><summary>${t('history.created_content')}</summary><ul>${Object.entries(d.after.fields).map(([k,v])=>`<li>${esc(label(k))}：${esc(historyValue(v))}</li>`).join('')}</ul></details>`);
  const extra=[d.message&&esc(d.message),d.values&&t('history.values',{values:esc(historyValue(d.values))}),d.sheet&&t('history.sheet',{sheet:esc(d.sheet)}),d.count!=null&&t('history.rows',{n:d.count}),d.reason&&esc(label(d.reason)),d.note&&esc(d.note),d.column!=null&&t('history.column',{column:esc(String(d.column))}),d.setting&&esc(label(d.setting)),d.item&&esc(d.item),d.records!=null&&t('history.records',{n:d.records}),d.records_deleted!=null&&t('history.records_deleted',{n:d.records_deleted}),d.kept!=null&&t('history.clues',{n:d.kept}),d.into?.length&&t('history.into',{titles:esc(d.into.join('、'))}),d.removed_files?.length&&t('history.removed_files',{files:esc(d.removed_files.join('、'))}),d.file&&t('history.with_file',{file:esc(d.file)})].filter(Boolean);
  if(extra.length)parts.push(`<p class="history-extra">${extra.join(' · ')}</p>`);
  return parts.join('');
}
function historyItem(event,withSubject=false){
  return `<li><div class="history-head"><strong>${esc(label(event.action))}</strong><time>${esc(fmtDateTime(event.created_at))}</time></div>${withSubject?`<div class="history-subject"><span class="badge outline">${t(historyEntities[event.entity]||'history.entity.record')}</span> ${esc(event.label||event.record_id)}</div>`:''}${historyDetails(event)}</li>`;
}
function historyList(events,withSubject=false){return events?.length?`<ol class="history">${events.map(e=>historyItem(e,withSubject)).join('')}</ol>`:`<p class="muted">${t('ws.no_history')}</p>`;}
function changeLogPanel(){
  const filter=changeLogFilter,list=(activity.change_log||[]).filter(e=>filter==='all'||e.entity===filter);
  return `<div class="change-log-tools"><label for="change-log-filter">${t('history.filter')}</label><select id="change-log-filter">${['all','record','file','slide','conflict','activity'].map(k=>`<option value="${k}" ${filter===k?'selected':''}>${k==='all'?t('label.all'):t(historyEntities[k])}</option>`).join('')}</select><span class="muted small">${t('history.note')}</span></div>${historyList(list,true)}`;
}
let changeLogFilter='all';
document.addEventListener('change',e=>{if(e.target.id==='change-log-filter'){changeLogFilter=e.target.value;renderWorkspace();}});
function reviewPanel() {
  const queues=[['pending','label.pending_review'],['imports','ws.queue_import'],['missing','ws.queue_missing'],['duplicate','ws.queue_duplicate'],['conflict','ws.queue_conflict'],['ai','ws.queue_ai'],['inferred','ws.queue_inferred'],['suggestion','ws.queue_suggestion'],['evidence','ws.queue_evidence'],['changes','ws.queue_changes']];
  return `<div class="review-layout"><aside class="panel queue-list"><h2>${t('ws.review_queues')}</h2>${queues.map(([key,title])=>{const count=key==='imports'?importRows().length:key==='changes'?(activity.change_log||[]).length:key==='conflict'?(activity.summary.open_conflicts||0):scopeRecords().filter(r=>r.review_status==='pending_review'&&(key==='pending'||r.issues?.some(i=>i.kind===key))).length;return `<button class="queue ${reviewQueue===key?'active':''}" data-work="queue" data-value="${key}" aria-pressed="${reviewQueue===key}"><span>${t(title)}</span><span>${count}</span></button>`;}).join('')}<div class="queue-divider"></div><a class="queue" href="#activity/${activity.id}/evidence"><span>${t('ws.import_issues')}</span><span>${activity.files.filter(f=>['error','no_records','awaiting_adapter','needs_mapping','needs_setup'].includes(f.status)||f.warning).length}</span></a></aside><section class="panel"><div class="section-head review-title"><h2>${t(queues.find(([key])=>key===reviewQueue)?.[1]||'label.review')}</h2><span class="muted">${t('ws.hints_human')}</span></div>${reviewQueue==='imports'?importPanel():reviewQueue==='conflict'?conflictsPanel():reviewQueue==='changes'?changeLogPanel():dataBody()}</section></div>`;
}
// Open SROI data with only the records of one uploaded file (or worksheet); the clicked record is marked and scrolled to.
function openRelatedRecords(fileId,sheet,target){
  const file=activity.files.find(f=>f.id===fileId);if(!file)return;
  const ids=new Set(uploadedFileUsage(sheet?worksheetFile(file,sheet):file).records.map(r=>r.id));
  const record=activity.records.find(r=>r.id===target);
  // Prefer the existing detail/authoring entry when an uploaded-file link targets a written Impact.
  if(record&&record.category==='impact'&&!surveyKey(record)){detailDrawer(record);return;}
  modal.close();
  dataFocus={scroll:!!record,ids,name:sheet&&(file.worksheets||[]).filter(s=>!s.deleted_at).length>1?`${file.name} › ${sheet}`:file.name,target:record?.id||''};
  currentCategory=record?(surveyKey(record)?'survey':record.category):'all';
  dataQuery='';dataPage=0;selectedRecordIds.clear();
  workspacePage='data';
  if(record&&!surveyKey(record)){dataView='table';const idx=filteredRecords().filter(r=>!surveyKey(r)||currentCategory!=='survey').findIndex(r=>r.id===record.id);dataPage=Math.max(0,Math.floor(idx/pageSize));}
  if(record&&surveyKey(record))groupsToOpen.add([activity.id,'survey',surveyKey(record)].join(':::'));
  if(location.hash!==`#activity/${activity.id}/data`)location.hash=`activity/${activity.id}/data`;
  renderWorkspace();
}
function worksheetFile(file,name){
  const entry=file.worksheets?.find(s=>s.sheet_name===name);
  return entry?{...file,sheet_name:name,worksheet_entry:entry,survey_stats:(file.survey_stats||[]).filter(s=>s.sheet_name===name)}:file;
}
function relatedRecordsHeading(actions='',file=null,sheet=''){
  return `<div class="section-head related-records-head"><div class="related-records-title"><h3>${t('imp.detail.related_records')}</h3><a class="text-link" href="#activity/${activity.id}/data" data-work="related-records" ${file?`data-file="${file.id}" data-sheet="${esc(sheet)}"`:''} aria-label="${t('ws.open_data')}">${t('label.data')} ${icon('arrow')}</a></div>${actions}</div>`;
}
function worksheetDetail(file,name){
  if(!file)return;
  const scoped=worksheetFile(file,name),entry=scoped.worksheet_entry;
  if(!entry||entry.deleted_at)return;
  const single=(file.worksheets||[]).filter(s=>!s.deleted_at).length===1;
  const records=uploadedFileUsage(scoped).records;
  const imported=records.filter(r=>r.source.file_id===file.id&&r.source.sheet_name===name);
  const categories=Object.keys(definitions).map(c=>[c,imported.filter(r=>r.category===c).length]).filter(([,n])=>n);
  const attrs=`data-id="${file.id}" data-sheet="${esc(name)}"`;
  const info=[[t('worksheet.original_file'),file.name],[t('imp.detail.uploaded'),fmtDateTime(file.created_at)],
    [t('imp.detail.imported_records'),categories.length?categories.map(([c,n])=>`${label(c)} ${n}`).join(' · '):t('common.none')],
    [t('imp.detail.linked_records'),String(records.length-imported.length)]];
  openModal(single?file.name:name,`<div class="drawer-status">${preparationStatus(scoped)}${uploadedFileUsageStatus(scoped)}</div>
    ${sourceBar({file,name:file.name,extra:`<button class="btn small" data-work="worksheet-open" ${attrs}>${t('worksheet.open')}</button>`})}
    <div class="drawer-actions"><button class="btn small" data-work="worksheet-edit" ${attrs}>${t('common.edit')}</button>
    ${single?'':`<button class="btn small" data-work="evidence-detail" data-id="${file.id}">${t('worksheet.source_details')}</button>`}
    <button class="btn small danger-text" data-work="worksheet-remove" ${attrs}>${t('common.delete')}</button></div>
    <section class="drawer-section"><h3>${t('worksheet.details')}</h3><dl class="info-grid">${info.map(([k,v])=>`<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl></section>
    ${single&&file.warning?`<section class="drawer-section"><h3>${t('imp.detail.processing_details')}</h3><p class="helper">${esc(file.warning)}</p></section>`:''}
    ${entry.kind==='survey'||scoped.survey_stats.length?statisticsSection(scoped):''}<section class="drawer-section">${relatedRecordsHeading('',file,name)}
    ${records.map(r=>`<div class="evidence-record"><button class="cell-link" data-work="related-records" data-target="${r.id}" data-file="${file.id}" data-sheet="${esc(name)}">${esc(r.title)}</button>${badge(r.review_status)}<small>${esc(label(r.category))} · ${t(imported.includes(r)?'imp.detail.imported_here':'imp.detail.linked_evidence')}</small></div>`).join('')||`<p class="muted">${t('imp.detail.no_related')}</p>`}</section>`);
  modal.classList.add('detail-drawer');
}
function toggleWorkbook(id){
  if(collapsedWorkbooks.has(id))collapsedWorkbooks.delete(id);else collapsedWorkbooks.add(id);
  renderWorkspace();
  document.querySelector(`[data-work="workbook-toggle"][data-id="${id}"]`)?.focus({preventScroll:true});
}
function workbookRows(file){
  const query=evidenceQuery.toLowerCase(),whole=file.name.toLowerCase().includes(query);
  const activeSheets=file.worksheets.filter(s=>!s.deleted_at),single=activeSheets.length===1;
  const sheets=activeSheets.filter(s=>whole||s.sheet_name.toLowerCase().includes(query));
  if(single)collapsedWorkbooks.delete(file.id);
  const collapsed=!single&&collapsedWorkbooks.has(file.id);
  const group=single?'':`<tr class="workbook-source" data-workbook="${file.id}"><td colspan="5"><div class="section-head"><div><button type="button" class="workbook-toggle" data-work="workbook-toggle" data-id="${file.id}" aria-expanded="${!collapsed}" aria-label="${esc(t(collapsed?'worksheet.expand':'worksheet.collapse',{name:file.name}))}"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="${collapsed?'m9 5 7 7-7 7':'m5 9 7 7 7-7'}"/></svg><strong>${esc(file.name)}</strong></button><span class="subtext">${t('worksheet.source_note',{n:sheets.length})}</span></div><div class="actions"><button class="btn small" data-work="evidence-detail" data-id="${file.id}">${t('worksheet.source_details')}</button><a class="btn small" href="/api/files/${file.id}">${t('common.download_original')}</a></div></div></td></tr>`;
  if(collapsed)return group;
  if(!sheets.length)return group+`<tr><td colspan="5" class="muted">${t('worksheet.none_visible')}</td></tr>`;
  return group+sheets.map(sheet=>{
    const name=sheet.sheet_name,attrs=`data-id="${file.id}" data-sheet="${esc(name)}"`;
    const count=activity.records.filter(r=>r.source.file_id===file.id&&r.source.sheet_name===name).length;
    return `<tr data-evidence-file="${file.id}" data-sheet-name="${esc(name)}" tabindex="0" aria-label="${esc(t('ws.open_details_for',{name}))}"><td><div class="file-title">${icon('file')}<div><button type="button" class="file-name-link" data-work="worksheet-detail" ${attrs}>${esc(single?file.name:name)}</button><span class="subtext">${esc(single?name:file.name)}</span></div></div></td><td>${badge(sheet.status)}</td><td>${count}</td><td>${esc(fmtDate(file.created_at))}</td><td><div class="actions file-row-actions">${fileRowActions(file,name)}</div></td></tr>`;
  }).join('');
}
async function removeWorksheet(file,name){
  const preview=await api(`/files/${file.id}/worksheets/removal-preview`,'POST',{sheet_name:name});
  openModal(t('worksheet.remove_title'),`<p>${esc(t('worksheet.remove_warning',{name,n:preview.records.length}))}</p><p class="helper">${t('worksheet.remove_restore')}</p>${preview.records.length?`<ul>${preview.records.map(r=>`<li>${esc(r.title)} ${badge(r.review_status)}</li>`).join('')}</ul>`:''}${preview.impact_drafts.length?`<p class="upload-notice">${t('worksheet.draft_warning',{n:preview.impact_drafts.length})}</p>`:''}<p id="form-error" class="form-error" role="alert"></p><div class="modal-actions"><button class="btn" data-action="close-modal">${t('common.cancel')}</button><button class="btn danger" id="worksheet-confirm-remove">${t('worksheet.confirm_remove')}</button></div>`);
  $('#worksheet-confirm-remove').onclick=async e=>{
    setButtonBusy(e.target,true);
    try{activity=await api(`/files/${file.id}/worksheets/remove`,'POST',{sheet_name:name,confirmed:true,fingerprint:preview.fingerprint});rawCache.delete(file.id);modal.close();renderWorkspace();toast(t('worksheet.removed'));}
    catch(error){$('#form-error').textContent=error.message;setButtonBusy(e.target,false);}
  };
}
async function editEvidenceFile(file,sheetName=''){
  if(!file)return;
  const entry=sheetName?file.worksheets?.find(s=>s.sheet_name===sheetName):null;
  if(entry){
    if(entry.kind==='survey')return surveySetup(file.id,sheetName);
    if(['pending','skipped','routed'].includes(entry.mapping_status))return sheetMapping(file.id,sheetName);
    return rawPreview(file.id,sheetName);
  }
  if(/\.xlsx$/i.test(file.name)){
    const active=(file.worksheets||[]).filter(s=>!s.deleted_at);
    if(active.length===1)return editEvidenceFile(file,active[0].sheet_name);
  }
  if(file.sheet_mapping?.pending)return sheetMapping(file.id);
  return prepareFile(file);
}
function originalViewLabel(file){
  const ext=file.name.split('.').pop().toLowerCase();
  if(['xlsx','xls','csv'].includes(ext))return t('file_actions.view_sheet');
  if(['png','jpg','jpeg','webp','heic','heif'].includes(ext))return t('file_actions.view_image');
  if(['mp3','wav','m4a'].includes(ext))return t('file_actions.play_audio');
  if(['mp4','mov'].includes(ext))return t('file_actions.play_video');
  return t('file_actions.view_document');
}
function fileRowActions(file,sheetName=''){
  const attrs=`data-id="${file.id}"${sheetName?` data-sheet="${esc(sheetName)}"`:''}`;
  const edit=`<button class="btn small file-edit" data-work="${sheetName?'worksheet-edit':'file-edit'}" ${attrs}>${t('common.edit')}</button>`;
  const view=sheetName?`<button class="file-view" data-work="worksheet-open" ${attrs}>${originalViewLabel(file)}</button>`:originalFileAction(file,originalViewLabel(file),'file-view');
  return `${edit}${view}<button type="button" class="file-more" data-work="file-more" ${attrs} aria-haspopup="menu" aria-expanded="false" aria-label="${esc(t('file_actions.more_for',{name:sheetName||file.name}))}">⋯</button>`;
}
let fileMoreTrigger=null;
function closeFileMore(restoreFocus=false){
  document.getElementById('file-actions-menu')?.remove();
  const trigger=fileMoreTrigger;fileMoreTrigger=null;trigger?.setAttribute('aria-expanded','false');
  if(restoreFocus&&trigger?.isConnected)trigger.focus({preventScroll:true});
}
function showFileMore(file,sheetName,trigger){
  if(fileMoreTrigger===trigger){closeFileMore(true);return;}
  closeFileMore();fileMoreTrigger=trigger;trigger.setAttribute('aria-expanded','true');
  const menu=document.createElement('div');menu.id='file-actions-menu';menu.className='file-more-menu';menu.setAttribute('role','menu');
  menu.setAttribute('aria-label',t('file_actions.more_for',{name:sheetName||file.name}));
  menu.innerHTML=`<a role="menuitem" href="/api/files/${file.id}">${t('common.download_original')}</a><button role="menuitem" class="danger-text" ${sheetName?`data-work="worksheet-remove" data-sheet="${esc(sheetName)}"`:'data-impact="delete-file"'} data-id="${file.id}">${t('file_actions.delete')}</button>`;
  document.body.append(menu);positionFileMore();
  menu.addEventListener('click',event=>{const download=!!event.target.closest('a');setTimeout(()=>closeFileMore(download),0);});menu.querySelector('[role="menuitem"]').focus({preventScroll:true});
}
function positionFileMore(){
  const menu=document.getElementById('file-actions-menu');if(!menu||!fileMoreTrigger)return;
  if(!fileMoreTrigger.isConnected){closeFileMore();return;}
  const rect=fileMoreTrigger.getBoundingClientRect(),box=menu.getBoundingClientRect();
  if(rect.bottom<0||rect.top>innerHeight){closeFileMore();return;}
  menu.style.left=Math.max(8,Math.min(rect.right-box.width,innerWidth-box.width-8))+'px';
  menu.style.top=(rect.bottom+box.height+4>innerHeight?Math.max(8,rect.top-box.height-4):rect.bottom+4)+'px';
}
document.addEventListener('click',event=>{
  if(fileMoreTrigger&&!event.target.closest('#file-actions-menu,[data-work="file-more"]'))closeFileMore();
},true);
document.addEventListener('keydown',event=>{
  if(event.target.matches('[data-work="file-more"]')&&['ArrowDown','ArrowUp'].includes(event.key)){
    event.preventDefault();showFileMore(activity.files.find(f=>f.id===event.target.dataset.id),event.target.dataset.sheet||'',event.target);return;
  }
  const menu=document.getElementById('file-actions-menu');if(!menu)return;
  if(event.key==='Escape'){event.preventDefault();event.stopImmediatePropagation();closeFileMore(true);return;}
  if(event.key==='Tab'){closeFileMore(true);return;}
  if(['ArrowDown','ArrowUp','Home','End'].includes(event.key)){
    event.preventDefault();const items=[...menu.querySelectorAll('[role="menuitem"]')],index=items.indexOf(document.activeElement);
    const next=event.key==='Home'?0:event.key==='End'?items.length-1:(index+(event.key==='ArrowDown'?1:-1)+items.length)%items.length;
    items[next].focus();
  }
},true);
window.addEventListener('resize',()=>closeFileMore());
window.addEventListener('scroll',()=>{if(fileMoreTrigger)positionFileMore();},true);

function evidencePanel() {
  const files=activity.files.filter(f=>f.name.toLowerCase().includes(evidenceQuery.toLowerCase())||(f.worksheets||[]).some(s=>!s.deleted_at&&s.sheet_name.toLowerCase().includes(evidenceQuery.toLowerCase())));
  return `<section class="panel"><div class="data-toolbar"><div class="search">${icon('search')}<input id="evidence-query" type="search" placeholder="${t('ws.search_files')}" aria-label="${t('ws.search_evidence_files')}" value="${esc(evidenceQuery)}"></div><button class="btn primary" data-action="upload-data">${icon('upload')} ${t('ws.import_data')}</button></div><div class="table-scroll"><table class="dense-table"><thead><tr><th>${t('ws.file')}</th><th>${t('common.status')}</th><th>${t('ws.records')}</th><th>${t('ws.uploaded')}</th><th>${t('common.actions')}</th></tr></thead><tbody>${files.map(f=>{if(f.worksheets?.length&&/\.xlsx$/i.test(f.name))return workbookRows(f);const rows=activity.records.filter(r=>r.source.file_id===f.id||r.evidence_ids.includes(f.id));return `<tr data-evidence-file="${f.id}" tabindex="0" aria-label="${t('ws.open_details_for',{name:esc(f.name)})}"><td><div class="file-title">${icon(f.kind==='excel'?'file':f.kind==='media'?'image':'folder')}<div><button type="button" class="file-name-link" data-work="evidence-detail" data-id="${f.id}">${esc(f.name)}</button><span class="subtext">${esc(label(f.kind))} · ${(f.size/1024).toFixed(1)} KB</span></div></div></td><td>${badge(f.status)}</td><td>${rows.length}</td><td>${esc(fmtDate(f.created_at))}</td><td><div class="actions file-row-actions">${fileRowActions(f)}</div></td></tr>`;}).join('')}</tbody></table></div>${files.length?'':empty(t('ws.no_source_files'),t('ws.no_source_files_text'))}</section>`;
}
// Slide table: the client's one-slide summary (four cells), generated from confirmed records and editable.
// Edits are saved per cell; "Reset" goes back to the generated text. "＿" marks values that are still missing.
let slideData=null,slideTimers={},slideGeneration=0;
function slideCellFoot(key){
  const c=slideData.cells[key];
  if(c.usage_changed)return `<span class="badge outline">${t('slide.usage_changed')}</span><details class="slide-saved-edit"><summary>${t('slide.previous_manual')}</summary><pre>${esc(c.saved_text||'')}</pre></details><button type="button" class="text-link" data-slide-reset="${key}">${t('slide.reset')}</button>`;
  return c.edited?`<span class="badge outline">${t('slide.edited')}</span><button type="button" class="text-link" data-slide-reset="${key}">${t('slide.reset')}</button>`:`<span class="muted small">${t('slide.generated')}</span>`;
}
function currentSlide(context){
  return context.generation===slideGeneration&&context.activityId===activity?.id&&workspacePage==='report'&&!!$('#slide-body');
}
function slideCellHtml(key){
  const c=slideData.cells[key];
  return `<td>${c.conflicts.length?`<div class="slide-conflict" title="${esc(c.conflicts.join('\n'))}">⚠ ${t('slide.conflicts',{n:c.conflicts.length})}</div>`:''}<textarea data-slide-cell="${key}" class="${c.missing?'missing':''}" aria-label="${esc(slideData.headings[key])}" spellcheck="false">${esc(c.text)}</textarea><div class="slide-cell-foot" data-slide-foot="${key}">${slideCellFoot(key)}</div>${slideSurveyLine(key)}</td>`;
}
// Questionnaire content is chosen here, under the cell it changes (survey_usage.py). Each item is the line it adds.
function slideSurveyLine(key){
  const items=slideData.cells[key].survey_choices||[];if(!items.length)return '';
  const n=items.filter(i=>i.selected).length;
  return `<div class="slide-survey"><span>${t(key==='outputs'?'usage.cell_ratings':'usage.cell_count',{n})}</span><button type="button" class="text-link" data-slide-survey="${key}">${t('usage.choose')}</button></div>`;
}
function openSurveyChoices(key){
  const items=slideData.cells[key].survey_choices||[],context={activityId:activity.id,generation:slideGeneration};
  const sheets=new Map();for(const item of items){const name=[item.file_name,item.sheet_name].filter(Boolean).join(' › ');if(!sheets.has(name))sheets.set(name,[]);sheets.get(name).push(item);}
  const row=item=>`<label class="survey-choice ${item.ready?'':'not-ready'}"><input type="checkbox" value="${item.id}" ${item.selected?'checked':''} ${item.ready||item.selected?'':'disabled'}><span>${esc(item.text)}${item.ready?'':`<small>${t('usage.not_ready')}</small>`}</span></label>`;
  openModal(t('usage.dialog_title',{cell:slideData.headings[key]}),`<form id="survey-choice-form"><p class="muted">${t(key==='outputs'?'usage.dialog_hint_outputs':'usage.dialog_hint')}</p><div class="survey-choice-tools"><button type="button" class="btn small" data-choice-all="1">${t('usage.select_all')}</button><button type="button" class="btn small" data-choice-all="0">${t('usage.clear_all')}</button></div><div class="survey-choice-list">${[...sheets].map(([name,list])=>`${sheets.size>1?`<h4>${esc(name)}</h4>`:''}${list.map(row).join('')}`).join('')}</div>${actionsFooter(t('common.save_changes'))}</form>`);
  modal.querySelectorAll('[data-choice-all]').forEach(b=>b.onclick=()=>modal.querySelectorAll('.survey-choice input:not(:disabled)').forEach(box=>box.checked=b.dataset.choiceAll==='1'));
  $('#survey-choice-form').addEventListener('submit',e=>{e.preventDefault();formSubmit(e.target,async()=>{
    const boxes=[...modal.querySelectorAll('.survey-choice input')],ready=new Set(items.filter(i=>i.ready).map(i=>i.id));
    // Every listed item gets an explicit choice, so a worksheet's default questions no longer apply once it was chosen.
    const on=boxes.filter(b=>b.checked&&ready.has(b.value)).map(b=>b.value),off=boxes.filter(b=>!b.checked).map(b=>b.value);
    let result=null;
    if(on.length)result=await api(`/activities/${context.activityId}/survey-usage`,'POST',{record_ids:on,adopted:true});
    if(off.length)result=await api(`/activities/${context.activityId}/survey-usage`,'POST',{record_ids:off,adopted:false});
    modal.close();
    if(result&&activity?.id===context.activityId)activity=result;
    await loadSlide(context);toast(t('usage.saved'));
  });});
}
function slidePanelHtml(){
  if(!slideData)return `<p class="muted">${t('common.loading')}</p>`;
  const missing=slideData.order.filter(k=>slideData.cells[k].missing).map(k=>slideData.headings[k]);
  const conflicts=slideData.order.flatMap(k=>slideData.cells[k].conflicts);
  return `${missing.length?`<p class="slide-warning">${t('slide.missing',{cells:esc(missing.join('、'))})}</p>`:''}${conflicts.length?`<div class="slide-warning conflict"><strong>${t('slide.open_conflicts',{n:conflicts.length})}</strong><ul>${conflicts.map(m=>`<li>${esc(m)}</li>`).join('')}</ul><a class="text-link" href="#activity/${activity.id}/review" data-slide-review>${t('slide.go_review')}</a></div>`:''}<div class="table-scroll slide-frame"><div class="slide-band"><h3>${esc(activity.activity_name||'')}</h3><span class="slide-logo"></span></div><table class="slide-table"><colgroup><col style="width:16%"><col style="width:17%"><col style="width:33%"><col style="width:34%"></colgroup><thead><tr>${slideData.order.map(k=>`<th>${esc(slideData.headings[k])}</th>`).join('')}</tr></thead><tbody><tr>${slideData.order.map(slideCellHtml).join('')}</tr></tbody></table><div class="slide-foot"></div></div>`;
}
function slideFit(area){area.style.height='auto';area.style.height=area.scrollHeight+4+'px';}
function paintSlide(){
  const box=$('#slide-body');if(!box)return;box.innerHTML=slidePanelHtml();
  const context={activityId:activity.id,generation:slideGeneration};
  box.querySelectorAll('[data-slide-cell]').forEach(area=>{slideFit(area);area.oninput=()=>{slideFit(area);area.classList.toggle('missing',area.value.includes('＿'));clearTimeout(slideTimers[area.dataset.slideCell]);slideTimers[area.dataset.slideCell]=setTimeout(()=>saveSlideCell(area.dataset.slideCell,area.value,context),700);};area.onblur=()=>{if(slideTimers[area.dataset.slideCell]){clearTimeout(slideTimers[area.dataset.slideCell]);delete slideTimers[area.dataset.slideCell];saveSlideCell(area.dataset.slideCell,area.value,context);}};});
}
async function loadSlide(context){
  if(!currentSlide(context))return;
  try{
    const result=await api(`/activities/${context.activityId}/slide`);
    if(!currentSlide(context))return;
    slideData=result;paintSlide();
  }catch(error){if(currentSlide(context))$('#slide-body').innerHTML=`<p class="form-error">${esc(error.message)}</p>`;}
}
async function saveSlideCell(key,text,context={activityId:activity.id,generation:slideGeneration}){
  delete slideTimers[key];
  try{
    const result=await api(`/activities/${context.activityId}/slide`,'PATCH',{cell:key,text});
    if(!currentSlide(context))return;
    slideData=result;
    const foot=document.querySelector(`[data-slide-foot="${key}"]`);
    if(foot){const c=slideData.cells[key];foot.innerHTML=slideCellFoot(key);}
    const warn=$('.slide-warning'),missing=slideData.order.filter(k=>slideData.cells[k].missing).map(k=>slideData.headings[k]);
    if(warn&&!missing.length)warn.remove();else if(warn)warn.textContent=t('slide.missing',{cells:missing.join('、')});
  }catch(error){if(currentSlide(context))toast(error.message);}
}
// The copied table carries inline styles so PowerPoint / Word keep the client's colours.
function slideClipboardHtml(){
  // Client layout: blue title band with a narrow light logo box, green headings, pale green cells, blue footer band.
  // Five grid columns so the logo box stays narrow: the last heading and cell span the last two.
  const cell=k=>esc(slideData.cells[k].text).replace(/\n/g,'<br>'),order=slideData.order,last=order.length-1;
  const font="font-family:'Microsoft JhengHei','Noto Sans TC',sans-serif;";
  const td=`vertical-align:top;padding:6px 8px;border:1px solid #cfe9bd;background:#eef7e8;color:#404040;font-size:11pt;height:300pt;${font}`;
  const span=i=>i===last?' colspan="2"':'';
  return `<table style="border-collapse:collapse;width:100%;${font}"><colgroup>${[16,17,33,24,10].map(w=>`<col style="width:${w}%">`).join('')}</colgroup><tr><td colspan="${order.length}" style="background:#3aa9cb;color:#ffffff;font-size:26pt;font-weight:bold;padding:14px 24px;${font}">${esc(activity.activity_name||'')}</td><td style="background:#e6f3f8"></td></tr><tr>${order.map((k,i)=>`<th${span(i)} style="background:#7ccf3a;color:#ffffff;font-size:14pt;padding:2px 4px;border:1px solid #cfe9bd;text-align:center;${font}">${esc(slideData.headings[k])}</th>`).join('')}</tr><tr>${order.map((k,i)=>`<td${span(i)} style="${td}">${cell(k)}</td>`).join('')}</tr><tr><td colspan="${order.length+1}" style="background:#3aa9cb;height:28px"></td></tr></table>`;
}
async function copySlide(){
  if(Object.keys(slideTimers).length)await Promise.all(Object.keys(slideTimers).map(k=>saveSlideCell(k,document.querySelector(`[data-slide-cell="${k}"]`).value)));
  if(slideData.order.some(k=>slideData.cells[k].missing||slideData.cells[k].conflicts.length)&&!(await askConfirm(t('slide.missing_confirm'),{ok:t('slide.copy')})))return;
  const htmlText=slideClipboardHtml(),plain=slideData.order.map(k=>`${slideData.headings[k]}\n${slideData.cells[k].text}`).join('\n\n');
  try{await navigator.clipboard.write([new ClipboardItem({'text/html':new Blob([htmlText],{type:'text/html'}),'text/plain':new Blob([plain],{type:'text/plain'})})]);}
  catch{const box=document.createElement('div');box.innerHTML=htmlText;box.style.position='fixed';box.style.left='-9999px';document.body.appendChild(box);const range=document.createRange();range.selectNodeContents(box);const sel=getSelection();sel.removeAllRanges();sel.addRange(range);document.execCommand('copy');sel.removeAllRanges();box.remove();}
  toast(t('slide.copied'));
}
document.addEventListener('click',async e=>{
  const reset=e.target.closest('[data-slide-reset]');
  if(reset){const key=reset.dataset.slideReset,context={activityId:activity.id,generation:slideGeneration};clearTimeout(slideTimers[key]);delete slideTimers[key];const result=await api(`/activities/${context.activityId}/slide`,'PATCH',{cell:key,text:null});if(currentSlide(context)){slideData=result;paintSlide();}return;}
  const choose=e.target.closest('[data-slide-survey]');if(choose){openSurveyChoices(choose.dataset.slideSurvey);return;}
  if(e.target.closest('[data-slide="copy"]')){copySlide();return;}
  // Downloads save pending cell edits first and say when cells still have gaps.
  const download=e.target.closest('[data-export]');
  if(download){
    e.preventDefault();download.closest('details')?.removeAttribute('open');
    if(Object.keys(slideTimers).length)await Promise.all(Object.keys(slideTimers).map(k=>saveSlideCell(k,document.querySelector(`[data-slide-cell="${k}"]`).value)));
    if(slideData?.order.some(k=>slideData.cells[k].missing||slideData.cells[k].conflicts.length)&&!(await askConfirm(t('slide.missing_confirm'),{ok:t('export.download')})))return;
    if(!await reviewExport())return;
    location.href=withLang(download.getAttribute('href'));return;
  }
  if(e.target.closest('[data-slide-review]')){reviewQueue='conflict';}
});
function reportPanel() {
  const context={activityId:activity.id,generation:++slideGeneration};
  slideData=null;setTimeout(()=>loadSlide(context));
  return `<section class="panel slide-panel"><div class="section-head slide-head"><div><h2>${t('slide.title')}</h2><p class="muted">${t('slide.help')}</p></div><div class="actions">${reviewButton("checks",rt("匯出前檢查","Export checks"))}<details class="more-menu export-menu"><summary class="btn">${icon('download')} ${t('export.download')}</summary><div class="more-menu-list" role="menu">${[['pptx','export.pptx'],['docx','export.docx'],['xlsx','export.xlsx']].map(([f,k])=>`<a role="menuitem" data-export="${f}" href="/api/activities/${activity.id}/export?format=${f}">${t(k)}</a>`).join('')}<a role="menuitem" data-export="html" href="/api/activities/${activity.id}/slide?download=1">${t('export.html')}</a></div></details><button type="button" class="btn primary" data-slide="copy">${t('slide.copy')}</button></div></div><div id="slide-body"><p class="muted">${t('common.loading')}</p></div></section><h2 class="report-appendix-title">${t('slide.appendix')}</h2><div class="report-tools"><span class="muted">${t('ws.report_summary',{confirmed:activity.summary.confirmed_count,pending:activity.summary.pending_count})}</span><div class="actions"><a class="btn" href="${withLang(`/api/activities/${activity.id}/export`)}">${icon('download')} JSON</a><button class="btn" data-work="print">${t('ws.print_pdf')}</button><a class="btn primary" data-export="report" href="/api/activities/${activity.id}/report?download=1">${icon('download')} ${t('ws.download_html')}</a></div></div><iframe class="report-frame" title="${t('ws.report_frame_title')}" src="${withLang(`/api/activities/${activity.id}/report`)}" sandbox="allow-same-origin allow-modals"></iframe>`;
}
renderWorkspace = function() {
  rememberExpandedGroups();
  const scroll=window.scrollY;
  if(workspaceActivityId!==activity.id) {
    overviewScope='confirmed';workspaceActivityId=activity.id;selectedRecordIds.clear();dataQuery='';dataStatus='active';dataPage=0;currentCategory='all';rawCache.clear();
  }
  // Legacy writing-desk links include a draft ID; data/impact now selects SROI impact records.
  const hashParts=location.hash.split('/');
  if(hashParts[2]==='data'&&hashParts[3]==='impact'&&hashParts.length>4){hashParts.splice(2,1);history.replaceState(null,'',hashParts.join('/'));}
  const requested=location.hash.split('/')[2];
  workspacePage=workspaceTabs.includes(requested)?requested:'overview';
  if(workspacePage!=='data')dataFocus=null;
  // #activity/<id>/data/<category> selects the Data category when the URL changes (reload, Back, links).
  const hashCategory=location.hash.split('/')[3];
  if(workspacePage==='data'&&location.hash!==lastRoutedHash&&DATA_TABS.includes(hashCategory))currentCategory=hashCategory;
  if(workspacePage==='review'&&hashCategory==='imports'&&location.hash!==lastRoutedHash)reviewQueue='imports';
  lastRoutedHash=location.hash;
  const valid=new Set(activity.records.map(r=>r.id));for(const id of selectedRecordIds)if(!valid.has(id))selectedRecordIds.delete(id);
  const s=activity.summary;
  $('#breadcrumb').textContent=`${t('shell.activities')} / ${activity.activity_name} / ${label(workspacePage)}`;
  main.innerHTML=`<a class="back-link" href="#activities">${icon('back')} ${t('shell.activities')}</a><div class="page-heading workspace-heading"><div><div class="title-line"><h1>${esc(activity.activity_name)}</h1>${activity.is_demo?`<span class="badge outline">${t('common.sample_data')}</span>`:''}${(()=>{const data=activity.records.some(r=>r.category!=='observations'&&r.review_status!=='excluded');return `<span class="badge ${!data?'outline':s.pending_count?'amber':'green'}">${!data?t('common.draft'):s.pending_count?t('common.in_review'):t('common.reviewed')}</span>`;})()}</div><p>${activity.project?`<a class="text-link" href="#project/${activity.project.id}">${esc(activity.project.name)}</a>`:esc(activity.project_name||t('ws.project_not_provided'))} · ${esc(activity.reporting_period||activity.activity_date||t('ws.period_not_provided'))}</p></div><div class="actions"><button class="btn" data-activity-trash>${icon('archive')} ${t('trash.move')}</button><button class="btn" data-action="edit-activity">${icon('edit')} ${t('common.edit')}</button><button class="btn" data-work="quick-note">${icon('edit')} ${t('note.open')}</button><button class="btn primary" data-action="upload-data">${icon('upload')} ${t('ws.import_data')}</button></div></div><nav class="workspace-nav" aria-label="${t('ws.activity_workspace')}">${workspaceTabs.map(tab=>`<a class="${workspacePage===tab?'selected':''}" href="#activity/${activity.id}/${tab}" ${workspacePage===tab?'aria-current="page"':''}>${label(tab)}${tab==='review'&&s.pending_count?`<span class="count">${s.pending_count}</span>`:''}</a>`).join('')}</nav>${activity.deleted_at?`<div class="trash-banner" role="status"><strong>${t('trash.banner',{time:esc(fmtDateTime(activity.deleted_at))})}</strong><button type="button" class="btn small primary" data-activity-restore="${activity.id}">${t('trash.restore')}</button></div>`:''}<div id="workspace-content">${workspacePage==='overview'?overviewPanel():workspacePage==='evidence'?evidencePanel():workspacePage==='review'?reviewPanel():workspacePage==='report'?reportPanel():workspacePage==='impact'?`<section class="impact-page">${impactPanel()}</section>`:`<section class="panel"><div class="category-tabs" role="tablist" aria-label="${t('ws.data_categories')}">${DATA_TABS.map(c=>`<button id="tab-${c}" role="tab" aria-selected="${currentCategory===c}" class="${currentCategory===c?'selected':''}" data-work="category" data-value="${c}">${c==='all'?t('label.all'):c==='survey'?t('ws.survey_tab'):c==='impact'?t('ws.impact_data'):label(c)} <span class="count">${dataTabCount(c)}</span></button>`).join('')}<button class="btn small" data-action="add-record">${icon('plus')} ${t('ws.add_record')}</button></div>${dataBody()}</section>`}</div>`;
  bindWorkspaceControls();syncSelectionControls();markViewedRecord();window.scrollTo(0,scroll);
  const focusRow=dataFocus?.scroll&&main.querySelector('tr.focus-target');if(focusRow){dataFocus.scroll=false;focusRow.scrollIntoView({block:'center'});}
};
renderReport = function() {location.hash=`activity/${activity.id}/report`;};
const nativeSyncSelection = syncSelectionControls;
syncSelectionControls = function() {
  nativeSyncSelection();
  const count=categoryRecords().filter(r=>selectedRecordIds.has(r.id)).length;
  main.querySelectorAll('[data-work="batch-edit"],[data-work="exclude"]').forEach(button=>button.disabled=!count);
  const selected=categoryRecords().filter(r=>selectedRecordIds.has(r.id));
  const confirm=main.querySelector('[data-action="confirm-selected"]');if(confirm)confirm.disabled=!selected.some(r=>r.review_status==='pending_review');
  const restore=main.querySelector('[data-action="reopen-selected"]');if(restore)restore.disabled=!selected.some(r=>r.review_status!=='pending_review');
};
function refreshData() {
  const focus=document.activeElement?.id, start=document.activeElement?.selectionStart,end=document.activeElement?.selectionEnd,direction=document.activeElement?.selectionDirection;
  rememberExpandedGroups();renderWorkspace();
  const input=focus?document.getElementById(focus):null;if(input){input.focus();if(typeof start==='number')input.setSelectionRange?.(start,end,direction);}
}
function bindWorkspaceControls() {
  if($('#overview-scope'))$('#overview-scope').onchange=e=>{overviewScope=e.target.value;renderWorkspace();};
  bindSearchInput($('#record-query'),value=>{dataQuery=value;dataPage=0;selectedRecordIds.clear();refreshData();});
  for(const [id,setter] of [['data-status',v=>dataStatus=v],['data-sort',v=>dataSort=v],['data-group',v=>dataGroup=v]]) {
    const select=document.getElementById(id);if(select)select.onchange=e=>{setter(e.target.value);dataPage=0;selectedRecordIds.clear();refreshData();};
  }
  if($('#data-group'))$('#data-group').value=dataGroup;
  bindSearchInput($('#evidence-query'),value=>{evidenceQuery=value;collapsedWorkbooks.clear();refreshData();});
  main.querySelectorAll('details.record-group').forEach(group=>group.addEventListener('toggle',()=>{group.open?expandedGroupKeys.add(group.dataset.groupKey):expandedGroupKeys.delete(group.dataset.groupKey);}));
  const tabs=main.querySelector('.category-tabs');if(tabs)tabs.onkeydown=event=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;const categories=DATA_TABS;let index=categories.indexOf(currentCategory);index=event.key==='Home'?0:event.key==='End'?categories.length-1:(index+(event.key==='ArrowRight'?1:categories.length-1))%categories.length;event.preventDefault();currentCategory=categories[index];selectedRecordIds.clear();dataPage=0;renderWorkspace();$('#tab-'+currentCategory).focus();};
}

// Shared "where this came from" bar, shown at the top of the Data record and Evidence file drawers
// (and the citation source dialog) so the original file is always one click away without scrolling.
function originalFileAction(file,text=t('common.open_original'),className='btn'){
  if(!file)return '';
  if(/\.xlsx$/i.test(file.name))return `<button type="button" class="${className}" data-work="raw" data-id="${file.id}">${esc(text)}</button>`;
  return `<a class="${className}" href="/api/files/${file.id}/view?lang=${encodeURIComponent(uiLang)}" target="_blank" rel="noopener">${esc(text)}</a>`;
}

function sourceBar({file=null,name='',meta='',extra='',workbook=false}={}) {
  const ext=file?file.name.split('.').pop().toLowerCase():'';
  const actions=file?`${ext==='xlsx'?(workbook?originalFileAction(file,t('ws.workbook_view'),'btn small'):''):originalFileAction(file,t('common.open_original'),'btn small')}${extra}<a class="btn small" href="/api/files/${file.id}">${icon('download')} ${t('common.download')}</a>`:extra;
  return `<section class="source-bar" aria-label="${t('common.source')}"><div class="source-bar-file">${icon(file?'file':'edit')}<div><span class="source-bar-label">${t('common.source')}</span><strong>${esc(name||file?.name||'')}</strong>${meta?`<span class="subtext">${meta}</span>`:''}</div></div>${actions?`<div class="actions">${actions}</div>`:''}</section>`;
}
function detailDrawer(record) {
  lastViewedRecords.set(activity.id,record.id);
  markViewedRecord();
  const fields=[...new Set([...Object.keys(categoryFields(record.category)),...Object.keys(record.fields)])];
  const source=record.source, file=activity.files.find(f=>f.id===source.file_id), f=record.fields;
  const calculation=record.category==='inputs'&&typeof f.personnel_count==='number'&&typeof f.working_hours==='number'?`<section class="drawer-section"><h3>${t('ws.calculation')}</h3><p class="calculation">${t('ws.calculation_formula',{people:fmt(f.personnel_count),hours:fmt(f.working_hours),total:fmt(f.personnel_count*f.working_hours)})}</p><p class="muted">${t('ws.recorded_total',{total:fmt(f.total_person_hours)})}</p></section>`:'';
  const meta=[source.sheet_name&&esc(source.sheet_name),source.row_number&&t('ws.row_n',{n:source.row_number}),source.survey&&typeof source.survey.responses==='number'&&t('ws.survey_meta',{n:source.survey.responses,excluded:source.survey.excluded||0}),source.activity_date&&esc(source.activity_date)].filter(Boolean).join(' · ');
  const rowButton=file&&source.sheet_name&&source.row_number&&/\.xlsx$/i.test(file.name)?`<button class="btn small" data-work="raw" data-id="${file.id}" data-sheet="${esc(source.sheet_name)}" data-row="${source.row_number}">${t('ws.view_original_row')}</button>`:file&&/\.xlsx$/i.test(file.name)&&source.sheet_name&&source.survey?.from_columns?.length?source.survey.from_columns.slice(0,4).map(c=>`<button class="btn small" data-work="raw-jump" data-id="${file.id}" data-sheet="${esc(source.sheet_name)}" data-column="${c.column}" title="${esc(c.question)}">${t('ws.view_original_column',{column:esc(c.column_letter)})}</button>`).join(''):file&&/\.xlsx$/i.test(file.name)&&source.sheet_name&&typeof source.survey?.column==='number'?`<button class="btn small" data-work="raw-jump" data-id="${file.id}" data-sheet="${esc(source.sheet_name)}" data-column="${source.survey.column}">${t('ws.view_original_column',{column:esc(source.survey.column_letter||rawLetter(source.survey.column))})}</button>`:file&&/\.xlsx$/i.test(file.name)?`<button class="btn small" data-work="raw" data-id="${file.id}" ${source.sheet_name?`data-sheet="${esc(source.sheet_name)}"`:''}>${t('ws.workbook_view')}</button>`:'';
  // Same inline preview as the Evidence drawer, so a photo or recording can be checked without leaving Data.
  const ext=file?file.name.split('.').pop().toLowerCase():'',url=file?`/api/files/${file.id}/content`:'';
  const preview=!file?'':['png','jpg','jpeg','webp','heic','heif'].includes(ext)?`<img class="evidence-preview" src="${url}" alt="${esc(file.name)}">`:['mp4','mov'].includes(ext)?`<video class="evidence-preview" src="${url}" controls></video>`:['mp3','wav','m4a'].includes(ext)?`<audio src="${url}" controls preload="none"></audio>`:'';
  openModal(record.title,`<div class="drawer-status">${badge(record.review_status)}<span>${label(record.category)}</span></div>${sourceBar({file,name:file?.name||record.source_label||source.label||t('label.manual'),meta,extra:rowButton})}${preview}${record.import_check?.results.length?importResults(record):""}<div class="drawer-actions"><button class="btn small" data-action="edit-record" data-id="${record.id}">${icon('edit')} ${t('common.edit')}</button><button class="btn small ${record.review_status==='confirmed'?'':'soft'}" data-work="detail-status" data-id="${record.id}" data-value="${record.review_status==='confirmed'?'reopen':'confirm'}">${record.review_status==='confirmed'?t('common.return_to_review'):t('common.confirm')}</button><button class="btn small danger-text" data-action="delete-record" data-id="${record.id}">${icon('trash')} ${t('common.delete')}</button></div>${record.issues.length?`<section class="drawer-section"><h3>${t('ws.review_hints')}</h3><ul class="hint-list">${record.issues.map(i=>`<li>${esc(i.message)}</li>`).join('')}</ul></section>`:''}<section class="drawer-section"><h3>${t('ws.record_details')}</h3><dl class="info-grid">${fields.map(key=>`<div><dt>${esc(label(key))}</dt><dd>${fmt(displayValue(key,record.fields[key]))}</dd></div>`).join('')}</dl></section>${calculation}<section class="drawer-section"><div class="section-head"><h3>${t('ws.linked_evidence')}</h3><button class="btn small" data-work="link-evidence" data-id="${record.id}">${t('ws.link_files')}</button></div>${record.evidence_ids.map(id=>`<p>${originalFileAction(activity.files.find(f=>f.id===id),activity.files.find(f=>f.id===id)?.name||id,'text-link')}</p>`).join('')||`<p class="muted">${t('ws.no_evidence_linked')}</p>`}</section><section class="drawer-section"><details><summary>${t('ws.source_metadata')}</summary><pre class="code">${esc(JSON.stringify(source,null,2))}</pre></details></section><section class="drawer-section"><h3>${t('ws.review_history')}</h3>${historyList(record.history)}</section>`);
  if(record.issues.some(issue=>issue.kind==='duplicate'))modal.querySelector('.hint-list').insertAdjacentHTML('afterend',`${reviewButton('duplicates',rt('比較重複紀錄','Compare duplicates'))}<button class="btn small" data-work="keep-separate" data-id="${record.id}">${t('ws.keep_separate')}</button>`);
  if(record.category==='impact'&&!record.source.survey)modal.querySelector('.drawer-status').insertAdjacentHTML('beforeend',reviewButton('matrix',rt('SROI 證據對照','SROI evidence map'),record.id));
  const items=modal.querySelector('.info-grid')?.children;
  if(items)fields.forEach((key,index)=>{
    if(typeof record.fields[key]!=='number')return;
    const link=originalFieldButton(record,key,record.fields[key]);
    if(link)items[index].querySelector('dd').innerHTML=link;
  });
  // Cell references written into survey summaries, e.g. "R002（K4）", jump to that exact cell.
  if(file&&/\.xlsx$/i.test(file.name)&&source.sheet_name)modal.querySelectorAll('.info-grid dd').forEach(dd=>{
    if(!/（[A-Z]{1,3}\d+）/.test(dd.innerHTML)||dd.querySelector('button'))return;
    dd.innerHTML=dd.innerHTML.replace(/（([A-Z]{1,3})(\d+)）/g,(m,col,row)=>`（<button type="button" class="cell-ref" data-work="raw-jump" data-id="${file.id}" data-sheet="${esc(source.sheet_name)}" data-row="${row}" data-column="${rawColumnIndex(col)}" title="${t('ws.view_original_cell')}">${col}${row}</button>）`);
  });
  const originalRow=modal.querySelector('[data-work="raw"]:not([data-field])');
  if(originalRow)originalRow.dataset.sourceRecord=record.id;
  modal.classList.add('detail-drawer');
  modal.dataset.recordId=record.id;modal.dataset.recordView='detail';
}
function markViewedRecord() {
  const id=lastViewedRecords.get(activity?.id);
  main.querySelectorAll('[data-detail-record]').forEach(row=>row.classList.toggle('last-viewed',row.dataset.detailRecord===id));
}
function returnFromOriginal() {
  if(!modal.classList.contains('raw-dialog')||!rawReturnView)return false;
  const previous=rawReturnView;rawReturnView=null;
  const record=activity.records.find(r=>r.id===previous.id);
  if(!record)return false;
  if(previous.kind==='edit'){
    inlineEdit(record,previous.field);
    const input=document.getElementById('f-'+previous.field);if(input)input.value=previous.value;
  }else detailDrawer(record);
  modal.scrollTop=previous.scroll;
  const focus=previous.kind==='edit'?document.getElementById('f-'+previous.field):
    (previous.sourceField?modal.querySelector(`.source-value[data-field="${previous.sourceField}"]`):null)||modal.querySelector('.close-btn');
  focus?.focus({preventScroll:true});
  return true;
}
modal.addEventListener('cancel',event=>{if(returnFromOriginal())event.preventDefault();});
const nativeRecordForm = recordForm;
recordForm = function(record=null,category=currentCategory) {
  if(!record&&(category==='all'||!definitions[category])) {
    openModal(t('ws.add_record'),`<label for="new-category">${t('ws.category')}</label><select id="new-category">${Object.keys(definitions).map(c=>`<option value="${c}">${label(c)}</option>`).join('')}</select><div class="modal-actions"><button class="btn primary" data-work="new-category">${t('common.continue')}</button></div>`);return;
  }
  // Show missing fields alongside imported values; preserve extension fields.
  if(record){const fields={...Object.fromEntries(Object.keys(categoryFields(record.category)).map(k=>[k,null])),...record.fields};if(Object.keys(fields).length<=40)record={...record,fields};}
  nativeRecordForm(record,category);
};
function inlineEdit(record,key) {
  const type=categoryFields(record.category)[key]||(typeof record.fields[key]==='number'?'number':'text');
  openModal(t('ws.edit_field',{field:label(key)}),`<form id="inline-form">${field(key,record.fields[key],type)}${actionsFooter(t('ws.save_return_review'))}</form>`);
  const sourceLink=originalFieldButton(record,key);
  if(sourceLink)$('#inline-form .modal-actions').insertAdjacentHTML('beforebegin',sourceLink);
  modal.dataset.recordId=record.id;modal.dataset.recordView='edit';modal.dataset.recordField=key;
  $('#inline-form').onsubmit=e=>{e.preventDefault();formSubmit(e.target,async fd=>{const raw=fd.get(key).trim(),value=raw===''?null:['number','integer'].includes(type)?Number(raw):raw;activity=await api(`/records/${record.id}`,'PATCH',{fields:{...record.fields,[key]:value}});modal.close();renderWorkspace();toast(t('ws.value_saved'));});};
}
function columnPicker() {
  const keys=[...new Set(filteredRecords().flatMap(r=>Object.keys(r.fields)))];
  const selected=tableColumns();
  openModal(t('ws.visible_columns'),`<form id="columns-form"><div class="checkbox-list">${unique([...selected,...keys]).map(key=>`<label><input type="checkbox" name="columns" value="${esc(key)}" ${selected.includes(key)?'checked':''}> ${esc(label(key))}</label>`).join('')}</div>${actionsFooter(t('common.apply'))}</form>`);
  $('#columns-form').onsubmit=e=>{e.preventDefault();customColumns[currentCategory]=new FormData(e.target).getAll('columns');modal.close();renderWorkspace();};
}
// Find and replace across this activity's records (server: find_replace.py). Search → preview every match → replace the ticked ones.
function replaceMark(text,find,matchCase){
  const re=new RegExp(find.replace(/[.*+?^${}()|[\]\\]/g,'\\$&'),matchCase?'g':'gi');
  let out='',last=0;for(const m of String(text).matchAll(re)){out+=esc(text.slice(last,m.index))+`<mark>${esc(m[0])}</mark>`;last=m.index+m[0].length;}
  return out+esc(String(text).slice(last));
}
function replaceSnippet(text,find,matchCase){
  // Long texts: show the area around the first match only.
  const i=matchCase?text.indexOf(find):text.toLowerCase().indexOf(find.toLowerCase());
  if(text.length<=160||i<0)return text;
  const start=Math.max(0,i-60);return (start?'…':'')+text.slice(start,i+find.length+90)+(i+find.length+90<text.length?'…':'');
}
// A blank note for what no file records (what staff saw or heard), optionally with photos (server: notes.py).
// Optional AI tidy-up first: the result is shown as 「我這樣理解有對嗎？」 and saved only after the person agrees.
// Saved straight away as a confirmed observation; then clues are extracted from it for review.
const NOTE_IMAGE=/\.(png|jpe?g|webp)$/i;
// The editor holds text and photo figures. New photos stay in the browser (object URLs) until Save.
function noteFigure(photo){
  const src=photo.fileId?`/api/files/${photo.fileId}/content`:photo.url;
  return `<figure class="note-photo" contenteditable="false" data-photo="${photo.key}"><img src="${src}" alt=""><figcaption>${esc(photo.name)}</figcaption><button type="button" class="note-photo-remove" data-note-photo-remove aria-label="${esc(t('common.delete'))}">×</button></figure>`;
}
// Editor → blocks [{text}|{photo:key}]; text keeps line breaks.
function noteBlocks(editor){
  const blocks=[];let text='';
  const flush=()=>{if(text.replace(/\n+$/,'').trim())blocks.push({text:text.replace(/^\n+|\n+$/g,'')});text='';};
  const walk=node=>{
    for(const child of node.childNodes){
      if(child.nodeType===3){text+=child.nodeValue.replace(/ /g,' ');continue;}
      if(child.nodeType!==1)continue;
      if(child.matches('figure[data-photo]')){flush();blocks.push({photo:child.dataset.photo});continue;}
      if(child.tagName==='BR'){if(!(child===child.parentNode.lastChild&&child.parentNode!==editor&&text&&!text.endsWith('\n')))text+='\n';continue;}
      const block=/^(DIV|P|LI|H\d|UL|OL)$/.test(child.tagName);
      if(block&&text&&!text.endsWith('\n'))text+='\n';
      if(child.tagName==='LI'){
        const list=child.parentNode,items=[...list.children].filter(n=>n.tagName==='LI');
        text+=list.tagName==='OL'?`${(Number(list.getAttribute('start'))||1)+items.indexOf(child)}. `:'• ';
      }
      walk(child);
      if(block&&!text.endsWith('\n'))text+='\n';
    }
  };
  walk(editor);flush();return blocks;
}
// Plain-text note lines as HTML: 「• 」 lines become a bulleted list, 「1. 」 lines a numbered list, others one <div> each.
function noteLinesHtml(text,line=esc){
  const out=[];let list=null;
  const close=()=>{if(list){out.push(`</${list}>`);list=null;}};
  for(const raw of String(text||'').split('\n')){
    const bullet=raw.match(/^• ?(.*)$/),number=raw.match(/^(\d+)\. (.*)$/);
    const kind=bullet?'ul':number?'ol':null;
    if(kind!==list){close();if(kind){out.push(kind==='ol'&&number[1]!=='1'?`<ol start="${Number(number[1])}">`:`<${kind}>`);list=kind;}}
    if(kind)out.push(`<li>${line(bullet?bullet[1]:number[2])||'<br>'}</li>`);
    else out.push(`<div>${line(raw)||'<br>'}</div>`);
  }
  close();return out.join('');
}
function noteBlocksHtml(blocks,photos){
  return blocks.map(b=>b.photo?(photos.get(b.photo)?noteFigure(photos.get(b.photo)):''):noteLinesHtml(b.text)).join('')||'';
}
// Note text for display: lines starting with 【重點】 are highlighted; bullets stay as typed.
const NOTE_KEY='【重點】';
function noteTextHtml(text){
  return `<div class="note-text">${noteLinesHtml(text,line=>line.startsWith(NOTE_KEY)?`<mark class="note-key">${esc(line)}</mark>`:esc(line))}</div>`;
}
// Unsaved note drafts stay in this browser (IndexedDB, one per activity) until the note is saved or discarded,
// including pasted photos. Nothing is sent anywhere.
const noteDraftStore=(()=>{
  let db=null;
  const open=()=>db||(db=new Promise((resolve,reject)=>{
    if(!window.indexedDB)return reject(new Error('no indexedDB'));
    const req=indexedDB.open('fieldnote-notes',1);
    req.onupgradeneeded=()=>req.result.createObjectStore('drafts');
    req.onsuccess=()=>resolve(req.result);req.onerror=()=>reject(req.error);
  }));
  const run=(mode,fn)=>open().then(d=>new Promise((resolve,reject)=>{const tx=d.transaction('drafts',mode),req=fn(tx.objectStore('drafts'));tx.oncomplete=()=>resolve(req?.result);tx.onerror=()=>reject(tx.error);}));
  return {get:id=>run('readonly',st=>st.get(id)).catch(()=>null),put:(id,value)=>run('readwrite',st=>st.put(value,id)).catch(()=>{}),
          remove:id=>run('readwrite',st=>st.delete(id)).catch(()=>{})};
})();
function quickNote(){
  const existing=activity.files.filter(f=>NOTE_IMAGE.test(f.name));
  const photos=new Map();let seq=0;  // key → {key,name,fileId?,file?,url?}
  openModal(t('note.title'),`<form id="note-form" class="note-form" data-no-draft><div id="note-check" class="note-check" hidden><strong>${t('note.check_title')}</strong><p class="helper">${t('note.check_help')}</p><ul id="note-gaps" class="note-gaps"></ul></div>
    <div id="note-draft" class="note-draft" role="status" hidden></div><div class="note-toolbar" role="toolbar" aria-label="${esc(t('note.title'))}"><label class="btn small" for="note-upload">${icon('upload')} ${t('note.insert_photo')}</label><input id="note-upload" type="file" accept=".png,.jpg,.jpeg,.webp" multiple hidden><button type="button" class="btn small" id="note-bullet" title="${esc(t('note.bullet_tip'))}">• ${t('note.bullet')}</button><button type="button" class="btn small" id="note-number" title="${esc(t('note.number_tip'))}">1. ${t('note.number')}</button><button type="button" class="btn small" id="note-key" title="${esc(t('note.key_tip'))}">⭐ ${t('note.key')}</button>${existing.length?`<button type="button" class="btn small" id="note-pick">${t('note.pick_existing',{n:existing.length})}</button>`:''}<span class="muted note-tip">${t('note.paste_tip')}</span></div>
    <div id="note-picker" class="note-picker" hidden><div class="note-grid">${existing.map(f=>`<button type="button" class="note-thumb" data-note-existing="${f.id}"><img src="/api/files/${f.id}/content" alt="" loading="lazy"><span>${esc(f.name)}</span></button>`).join('')}</div></div>
    <div id="note-editor" class="note-editor" contenteditable="true" role="textbox" aria-multiline="true" aria-label="${esc(t('note.title'))}" data-placeholder="${esc(t('note.placeholder'))}"></div>
    <div id="note-review" class="note-review" hidden></div>
    <p class="helper">${t('note.helper')}</p><p id="form-error" class="form-error" role="alert"></p><div class="modal-actions" id="note-actions"></div></form>`);
  modal.classList.add('note-dialog');
  const editor=$('#note-editor');let range=null,original=null;  // original: {blocks, text} while an AI version is shown
  const keep=()=>{const sel=getSelection();if(sel.rangeCount&&editor.contains(sel.anchorNode))range=sel.getRangeAt(0).cloneRange();};
  document.addEventListener('selectionchange',keep);modal.addEventListener('close',()=>document.removeEventListener('selectionchange',keep),{once:true});
  const insertHtml=html=>{
    editor.focus();const sel=getSelection();
    if(range){sel.removeAllRanges();sel.addRange(range);}else{const r=document.createRange();r.selectNodeContents(editor);r.collapse(false);sel.removeAllRanges();sel.addRange(r);}
    document.execCommand('insertHTML',false,html+'<div><br></div>');keep();saveDraft();
  };
  const addFiles=files=>{let html='';for(const file of files){
    if(!NOTE_IMAGE.test(file.name||'')&&!/^image\/(png|jpeg|webp)$/.test(file.type)){continue;}
    if(file.size>12*1024*1024){toast(t('note.too_large',{name:file.name||'image'}));continue;}
    const ext=(file.type.split('/')[1]||'png').replace('jpeg','jpg'),name=NOTE_IMAGE.test(file.name||'')&&file.name!=='image.png'?file.name:`${t('note.pasted_name')}-${new Date().toISOString().slice(0,19).replace(/[-:T]/g,'')}-${seq+1}.${ext}`;
    const photo={key:'p'+(++seq),name,file,url:URL.createObjectURL(file)};photos.set(photo.key,photo);html+=noteFigure(photo);}
    if(html)insertHtml(html);};
  editor.addEventListener('paste',e=>{
    const files=[...(e.clipboardData?.files||[])].filter(f=>f.type.startsWith('image/'));
    e.preventDefault();
    if(files.length){addFiles(files);return;}
    document.execCommand('insertText',false,e.clipboardData.getData('text/plain'));
  });
  editor.addEventListener('drop',e=>{const files=[...(e.dataTransfer?.files||[])];if(!files.length)return;e.preventDefault();
    const r=document.caretRangeFromPoint?.(e.clientX,e.clientY);if(r)range=r;addFiles(files);});
  editor.addEventListener('click',e=>{const b=e.target.closest('[data-note-photo-remove]');if(b){b.closest('figure').remove();keep();}});
  $('#note-upload').onchange=e=>{addFiles([...e.target.files]);e.target.value='';};
  $('#note-pick')?.addEventListener('click',()=>{$('#note-picker').hidden=!$('#note-picker').hidden;});
  $('#note-picker').onclick=e=>{const b=e.target.closest('[data-note-existing]');if(!b)return;const f=existing.find(x=>x.id===b.dataset.noteExisting);
    const photo={key:'p'+(++seq),name:f.name,fileId:f.id};photos.set(photo.key,photo);insertHtml(noteFigure(photo));$('#note-picker').hidden=true;};
  // Lists are the browser's own (Enter adds an item, Enter on an empty item ends the list, like a word processor).
  // Typing 「- 」/「* 」 or 「1. 」 at the start of a line starts one. Saved as plain-text 「• 」/「1. 」 lines.
  const BLOCK=/^(DIV|P|FIGURE|UL|OL)$/;
  const normalize=()=>{
    if(![...editor.childNodes].some(n=>!(n.nodeType===1&&BLOCK.test(n.tagName))))return;
    const sel=getSelection(),r=sel.rangeCount?sel.getRangeAt(0):null,at=r&&editor.contains(r.startContainer)&&r.startContainer!==editor?[r.startContainer,r.startOffset]:null;
    let run=[];
    const flush=before=>{if(!run.length)return;const div=document.createElement('div');editor.insertBefore(div,before);run.forEach(n=>div.appendChild(n));if(!div.firstChild)div.appendChild(document.createElement('br'));run=[];};
    for(const n of [...editor.childNodes]){
      if(n.nodeType===1&&BLOCK.test(n.tagName)){flush(n);continue;}
      if(n.nodeName==='BR'){flush(n);n.remove();continue;}
      if(n.nodeType===3&&!n.data&&!run.length)continue;
      run.push(n);
    }
    flush(null);
    if(at){const c=document.createRange();c.setStart(at[0],Math.min(at[1],at[0].nodeType===3?at[0].length:at[0].childNodes.length));c.collapse(true);sel.removeAllRanges();sel.addRange(c);}
  };
  // The line holding the caret (a list item, or a direct <div> of the editor) and the text before the caret on it.
  const lineStart=()=>{
    normalize();
    const sel=getSelection();if(!sel.rangeCount)return null;
    const r=sel.getRangeAt(0);if(!editor.contains(r.startContainer)||r.startContainer===editor)return null;
    let line=r.startContainer.nodeType===1?r.startContainer:r.startContainer.parentNode;
    while(line&&line!==editor&&!(line.tagName==='LI'||(line.parentNode===editor&&/^(DIV|P)$/.test(line.tagName))))line=line.parentNode;
    if(!line||line===editor)return null;
    const before=document.createRange();before.setStart(line,0);before.setEnd(r.startContainer,r.startOffset);
    return {before,text:before.toString(),line};
  };
  editor.addEventListener('input',e=>{
    if(e.inputType!=='insertText'||e.data!==' ')return;
    const info=lineStart();if(!info||info.line.tagName==='LI')return;
    const kind=/^[-*•] $/.test(info.text)?'insertUnorderedList':/^1[.)] $/.test(info.text)?'insertOrderedList':null;
    if(!kind)return;
    const sel=getSelection();sel.removeAllRanges();sel.addRange(info.before);document.execCommand('delete');
    document.execCommand(kind);saveDraft();
  });
  editor.addEventListener('keydown',e=>{if(e.key==='s'&&(e.ctrlKey||e.metaKey)){e.preventDefault();$('#note-form').requestSubmit();}});
  const listCommand=kind=>{editor.focus();if(range&&editor.contains(range.startContainer)){const sel=getSelection();sel.removeAllRanges();sel.addRange(range);}normalize();document.execCommand(kind);keep();saveDraft();};
  $('#note-bullet').onclick=()=>listCommand('insertUnorderedList');
  $('#note-number').onclick=()=>listCommand('insertOrderedList');
  // Toolbar: put 【重點】 at the start of the current line, or take it away when it is already there.
  const toggleStart=mark=>{
    editor.focus();const sel=getSelection();
    if(range&&editor.contains(range.startContainer)){sel.removeAllRanges();sel.addRange(range);}
    if(!editor.textContent.trim()&&!editor.querySelector('figure')){document.execCommand('insertText',false,mark);keep();saveDraft();return;}
    const info=lineStart();if(!info)return;
    const first=document.createTreeWalker(info.line,NodeFilter.SHOW_TEXT).nextNode(),r=document.createRange();
    if(first&&info.line.textContent.startsWith(mark)&&first.data.startsWith(mark)){r.setStart(first,0);r.setEnd(first,mark.length);sel.removeAllRanges();sel.addRange(r);document.execCommand('delete');}
    else{if(first)r.setStart(first,0);else r.setStart(info.line,0);r.collapse(true);sel.removeAllRanges();sel.addRange(r);document.execCommand('insertText',false,mark);}
    keep();saveDraft();
  };
  $('#note-key').onclick=()=>toggleStart(NOTE_KEY);
  // Draft: saved a moment after each change, restored when the editor opens again, removed on save or discard.
  let draftTimer=null;
  let noteSaved=false;
  const writeDraft=()=>{
    draftTimer=null;if(noteSaved)return;
    const blocks=noteBlocks(editor);
    if(!blocks.length){noteDraftStore.remove(activity.id);return;}
    const used=[...new Set(blocks.filter(b=>b.photo).map(b=>b.photo))].map(k=>photos.get(k)).filter(Boolean);
    // An open AI review is kept too (suggestions, edits to them, rejections, 待補 questions), so leaving never loses it.
    if(review)keepEdits();
    noteDraftStore.put(activity.id,{saved_at:new Date().toISOString(),blocks,photos:used.map(p=>({key:p.key,name:p.name,fileId:p.fileId||null,file:p.fileId?null:p.file})),
      original:original?{blocks:original.blocks,text:original.text}:null,
      review:review?{seq:review.seq,rewrites:[...review.rewrites],rejected:[...review.rejected],gaps:review.gaps||[]}:null});
  };
  const saveDraft=()=>{clearTimeout(draftTimer);draftTimer=setTimeout(writeDraft,600);};
  // Closing the editor (or leaving the page) writes a pending change at once.
  modal.addEventListener('close',()=>{if(draftTimer){clearTimeout(draftTimer);writeDraft();}},{once:true});
  const flushOnLeave=()=>{if(draftTimer){clearTimeout(draftTimer);writeDraft();}};
  window.addEventListener('pagehide',flushOnLeave);modal.addEventListener('close',()=>window.removeEventListener('pagehide',flushOnLeave),{once:true});
  editor.addEventListener('input',saveDraft);
  editor.addEventListener('click',e=>{if(e.target.closest('[data-note-photo-remove]'))saveDraft();});
  noteDraftStore.get(activity.id).then(draft=>{
    if(!draft||!modal.contains(editor)||noteBlocks(editor).length||!Array.isArray(draft.blocks)||!draft.blocks.length)return;
    for(const p of draft.photos||[]){
      if(p.fileId&&!activity.files.some(f=>f.id===p.fileId))continue;
      if(!p.fileId&&!(p.file instanceof Blob))continue;
      photos.set(p.key,{key:p.key,name:p.name,...(p.fileId?{fileId:p.fileId}:{file:p.file,url:URL.createObjectURL(p.file)})});
      seq=Math.max(seq,Number(String(p.key).slice(1))||0);
    }
    editor.innerHTML=noteBlocksHtml(draft.blocks.filter(b=>!b.photo||photos.has(b.photo)),photos);
    if(draft.original&&Array.isArray(draft.original.blocks))original={blocks:draft.original.blocks.filter(b=>!b.photo||photos.has(b.photo)),text:String(draft.original.text||'')};
    if(draft.review&&original&&Array.isArray(draft.review.seq)){
      review={seq:draft.review.seq.filter(x=>!x.photo||photos.has(x.photo)),rewrites:new Map(draft.review.rewrites||[]),rejected:new Set(draft.review.rejected||[]),gaps:draft.review.gaps||[]};
      actions();showReview(review.gaps);
    }
    const bar=$('#note-draft');
    bar.innerHTML=`<span>${t(review?'note.draft_restored_review':'note.draft_restored',{time:new Date(draft.saved_at).toLocaleString()})}</span><button type="button" class="btn small" id="note-draft-discard">${t('note.draft_discard')}</button>`;
    bar.hidden=false;
    $('#note-draft-discard').onclick=()=>{if(!confirm(t('note.draft_discard_confirm')))return;review=null;original=null;actions();showReview([]);editor.innerHTML='';photos.clear();noteDraftStore.remove(activity.id);bar.hidden=true;editor.focus();};
  });
  // AI 整理, paragraph by paragraph: paragraphs are what the person separated with blank lines (a photo also ends one).
  // The review shows each rewrite right under its original; the person keeps the rewrite or the original.
  let review=null;  // {seq:[{para:i,text}|{photo:key}], rewrites:Map(index→text), rejected:Set(index)}
  const actions=()=>{
    const bar=$('#note-actions');bar.classList.toggle('note-ai-bar',!!review);
    bar.innerHTML=!review
      ?`<button type="button" class="btn" data-action="close-modal">${t('common.cancel')}</button>${activity.ai_enabled?`<button type="button" class="btn" id="note-polish">✨ ${t('note.polish')}</button>`:''}<button type="submit" class="btn primary">${t('note.save')}</button>`
      :`<span class="note-ai-label">✦ ${t('note.ai_suggestions',{n:review.rewrites.size-review.rejected.size})}</span><button type="button" class="btn note-pill" id="note-reject">${t('note.reject_all')}</button><button type="button" class="btn note-pill accept" id="note-accept">✓ ${t('note.accept')}</button>`;
    $('#note-polish')&&($('#note-polish').onclick=polish);
    $('#note-reject')&&($('#note-reject').onclick=restore);
    $('#note-accept')&&($('#note-accept').onclick=accept);
  };
  // Suggestion view: the note as a document; rewritten paragraphs sit in place with a light highlight and can be edited.
  const paragraphHtml=item=>{
    const n=item.para,rewrite=review.rewrites.get(n);
    if(rewrite===undefined)return `<div class="note-para">${noteTextHtml(item.text)}</div>`;
    const rejected=review.rejected.has(n);
    return `<div class="note-para note-sugg${rejected?' rejected':''}" data-sugg="${n}">
      <div class="note-sugg-tools"><button type="button" class="note-chip" data-sugg-original="${n}">${t('note.show_original')}</button><button type="button" class="note-chip" data-sugg-toggle="${n}">${rejected?t('note.use_suggestion'):t('note.reject')}</button></div>
      <div class="note-sugg-original" hidden>${noteTextHtml(item.text)}</div>
      ${rejected?`<div class="note-sugg-kept">${noteTextHtml(item.text)}</div>`:`<div class="note-sugg-text" contenteditable="true" spellcheck="false" data-sugg-text="${n}">${noteLinesHtml(rewrite)}</div>`}
    </div>`;
  };
  const showReview=gaps=>{
    const on=!!review;$('#note-check').hidden=!on;$('#note-review').hidden=!on;editor.hidden=on;$('.note-toolbar').hidden=on;$('#note-picker').hidden=true;
    $('#note-gaps').innerHTML=(gaps||[]).map(g=>`<li>${esc(g)}</li>`).join('');
    if(!on){$('#note-review').innerHTML='';return;}
    $('#note-review').innerHTML=(review.rewrites.size?'':`<p class="helper">${t('note.nothing_to_change')}</p>`)+review.seq.map(item=>{
      if(item.photo){const photo=photos.get(item.photo);return photo?`<div class="note-review-photo">${noteFigure(photo).replace(/<button[^>]*data-note-photo-remove[^>]*>×<\/button>/,'')}</div>`:'';}
      return paragraphHtml(item);
    }).join('');
  };
  // Keep edits typed into a suggestion when the view is redrawn.
  const reviewEl=$('#note-review');
  const keepEdits=()=>reviewEl.querySelectorAll('[data-sugg-text]').forEach(el=>{const text=noteBlocks(el).map(b=>b.text).join('\n').trim();if(text)review.rewrites.set(Number(el.dataset.suggText),text);});
  $('#note-review').addEventListener('click',e=>{
    const show=e.target.closest('[data-sugg-original]');
    if(show){const box=show.closest('.note-sugg').querySelector('.note-sugg-original');box.hidden=!box.hidden;show.classList.toggle('on',!box.hidden);return;}
    const toggle=e.target.closest('[data-sugg-toggle]');if(!toggle)return;
    keepEdits();const n=Number(toggle.dataset.suggToggle);
    review.rejected.has(n)?review.rejected.delete(n):review.rejected.add(n);saveDraft();
    const item=review.seq.find(x=>x.para===n);toggle.closest('.note-sugg').outerHTML=paragraphHtml(item);actions();
  });
  // Blocks from the suggestion view: accepted (possibly edited) rewrites, rejected ones as written.
  const reviewBlocks=()=>{
    keepEdits();
    const out=[];let text=[];const flush=()=>{if(text.length)out.push({text:text.join('\n\n')});text=[];};
    for(const item of review.seq){
      if(item.photo){flush();out.push({photo:item.photo});continue;}
      const value=review.rewrites.has(item.para)&&!review.rejected.has(item.para)?review.rewrites.get(item.para):item.text;
      if(value)text.push(value);
    }
    flush();return out;
  };
  // 接受: the chosen versions go back into the editor to keep writing; the note remembers it was tidied.
  function accept(){
    const blocks=reviewBlocks(),count=review.rewrites.size-review.rejected.size;
    editor.innerHTML=noteBlocksHtml(blocks,photos);review=null;actions();showReview([]);editor.focus();saveDraft();
    if(!count)original=null;
    toast(t('note.accepted',{n:count}));
  }
  async function polish(){
    const blocks=noteBlocks(editor);if(!blocks.some(b=>b.text)){$('#form-error').textContent=t('note.empty');return;}
    const seq=[],paragraphs=[];
    for(const b of blocks){
      if(b.photo){seq.push({photo:b.photo});continue;}
      for(const para of b.text.split(/\n\s*\n/).map(p=>p.trim()).filter(Boolean)){seq.push({para:paragraphs.length,text:para});paragraphs.push(para);}
    }
    const button=$('#note-polish');setButtonBusy(button,true);$('#form-error').textContent='';
    try{
      const result=await api(`/activities/${activity.id}/note-polish`,'POST',{paragraphs});
      original={blocks,text:blocks.map(b=>b.photo?`〔${photos.get(b.photo)?.name}〕`:b.text).join('\n')};
      review={seq,rewrites:new Map(result.rewrites.map(r=>[r.index,r.text])),rejected:new Set(),gaps:result.gaps};actions();showReview(result.gaps);saveDraft();
    }catch(error){$('#form-error').textContent=error.message;setButtonBusy(button,false);}
  }
  function restore(){editor.innerHTML=noteBlocksHtml(original.blocks,photos);original=null;review=null;actions();showReview([]);editor.focus();saveDraft();}
  $('#note-review').addEventListener('input',saveDraft);
  actions();editor.focus();
  $('#note-form').onsubmit=e=>{e.preventDefault();formSubmit(e.target,async()=>{
    const blocks=review?reviewBlocks():noteBlocks(editor);if(!blocks.some(b=>b.text))throw new Error(t('note.empty'));
    const plain=blocks.filter(b=>b.text).map(b=>b.text).join('\n');
    if(/〔待補[:：]/.test(plain)&&!confirm(t('note.gaps_left')))return;
    // Upload new photos now (in document order), then store the note with photo positions.
    for(const block of blocks){const photo=block.photo&&photos.get(block.photo);if(!photo||photo.fileId)continue;
      const content=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=()=>reject(new Error(t('ws.cannot_read_file')));reader.readAsDataURL(photo.file);});
      activity=await api(`/activities/${activity.id}/files`,'POST',{name:photo.name,content,purpose:'photo'});photo.fileId=activity.files[0].id;}
    const doc=blocks.map(b=>b.photo?{photo:photos.get(b.photo).fileId}:{text:b.text}).filter(b=>b.text||b.photo);
    const text=doc.map(b=>b.photo?`〔照片：${activity.files.find(f=>f.id===b.photo)?.name||''}〕`:b.text).join('\n');
    const fileIds=[...new Set(doc.filter(b=>b.photo).map(b=>b.photo))];
    const first=plain.split('\n').find(l=>l.trim())||plain;
    activity=await api(`/activities/${activity.id}/records`,'POST',{category:'observations',title:t('note.record_title',{text:first.trim().slice(0,40)+(first.trim().length>40?'…':'')}).slice(0,180),
      fields:{content_description:text},source:{kind:'manual',note:true,label:t('note.source'),doc,...(original?{original_text:original.text,ai_polished:true}:{})}});
    const record=activity.records[activity.records.length-1];
    if(fileIds.length)activity=await api(`/records/${record.id}/evidence`,'POST',{file_ids:fileIds});
    // Written by a person on purpose: no review step.
    activity=await api(`/activities/${activity.id}/confirm`,'POST',{record_ids:[record.id]});
    photos.forEach(p=>p.url&&URL.revokeObjectURL(p.url));
    noteSaved=true;clearTimeout(draftTimer);draftTimer=null;noteDraftStore.remove(activity.id);
    modal.close();renderWorkspace();toast(t(fileIds.length?'note.saved_photos':'note.saved',{n:fileIds.length}));
    if(activity.ai_enabled)extractNoteClues(record.id,true);
    describeNotePhotos(doc);
  });};
}
// Photos in a note are described with the text right before and after them (the model ignores it when it does
// not fit the photo). Photos that already have a description are left as they are.
async function describeNotePhotos(doc){
  const jobs=doc.map((b,i)=>b.photo?{id:b.photo,context:[doc.slice(0,i).reverse().find(x=>x.text)?.text.slice(-700),doc.slice(i+1).find(x=>x.text)?.text.slice(0,700)].filter(Boolean).join('\n…\n')}:null).filter(Boolean);
  let done=0;
  for(const job of jobs){
    const file=activity.files.find(f=>f.id===job.id),p=file?.preparation;
    if(!file||p?.payload?.text||filePurpose(file)!=='photo')continue;
    try{const result=await api(`/files/${file.id}/process`,'POST',{revision:p?.revision||0,consent:true,context:job.context.slice(0,1500)});if(result.available){activity=result.activity;done++;}}
    catch(error){toast(t('note.photo_failed',{name:file.name,message:error.message}));}
  }
  if(done){renderWorkspace();toast(t('note.photos_described',{n:done}));}
}
async function extractNoteClues(id,open=false){
  try{
    const result=await api(`/records/${id}/clues`,'POST',{});activity=result.activity;renderWorkspace();
    const record=activity.records.find(r=>r.id===id);
    if(open&&result.kept)detailDrawer(record);
    else if(modal.open&&modal.classList.contains('detail-drawer')&&modal.querySelector(`[data-note-clues="${id}"]`))detailDrawer(record);
    toast(result.kept?t('note.clues_found',{n:result.kept}):t('note.clues_none'));
  }catch(error){toast(t('clue.failed',{message:error.message}));}
}
// Note details: what was found in it (clues) with the usual adopt / view actions, and a button to look again.
const noteBaseDetail=detailDrawer;
detailDrawer=function(record){
  noteBaseDetail(record);
  const source=record?.source||{};
  if(!(record?.category==='observations'&&source.kind==='manual'&&source.note===true))return;
  const list=(activity.clues||[]).filter(c=>c.file_id===record.id);
  const button=activity.ai_enabled&&record.review_status==='confirmed'?`<button type="button" class="btn small" data-note-clues="${record.id}">${list.length?t('clue.re_extract'):t('clue.extract')}</button>`:'';
  let html=list.length?clueSection({id:record.id}):`<section class="drawer-section clue-section"><div class="section-head"><h3>${t('clue.title')}</h3></div><p class="helper">${t('clue.help')}</p><p class="muted">${t('clue.none')}</p></section>`;
  const doc=Array.isArray(source.doc)?source.doc:null;
  const written=doc?`<section class="drawer-section"><h3>${t('note.content')}</h3><div class="note-view">${doc.map(b=>b.photo?(activity.files.some(f=>f.id===b.photo)?`<figure class="note-photo"><img src="/api/files/${b.photo}/content" alt="" loading="lazy"><figcaption>${esc(activity.files.find(f=>f.id===b.photo).name)}</figcaption></figure>`:''):noteTextHtml(b.text)).join('')}</div></section>`:'';
  const original=source.original_text?`<section class="drawer-section"><details class="photo-raw"><summary>${t('note.original')}</summary><pre>${esc(source.original_text)}</pre></details></section>`:'';
  const firstSection=modal.querySelector('.drawer-section');
  if(written)firstSection?firstSection.insertAdjacentHTML('beforebegin',written):modal.querySelector('.modal-head').insertAdjacentHTML('afterend',written);
  modal.querySelector('.modal-head').parentElement.insertAdjacentHTML('beforeend',original+html);
  const head=modal.querySelector('.clue-section:last-of-type .section-head');if(head&&button&&!head.querySelector('[data-clue="extract"]'))head.insertAdjacentHTML('beforeend',button);
};
document.addEventListener('click',e=>{const b=e.target.closest('[data-note-clues]');if(!b||b.disabled)return;e.preventDefault();e.stopImmediatePropagation();setButtonBusy(b,true);extractNoteClues(b.dataset.noteClues);},true);
function findReplace(){
  openModal(t('replace.title'),`<form id="replace-form" class="replace-form"><div class="replace-inputs"><div class="form-field"><label for="replace-find">${t('replace.find')}</label><input id="replace-find" name="find" maxlength="200" required value="${esc(dataQuery)}"></div><div class="form-field"><label for="replace-with">${t('replace.with')}</label><input id="replace-with" name="replace" maxlength="500"></div></div><label class="replace-case"><input type="checkbox" name="match_case"> ${t('replace.match_case')}</label><div class="modal-actions"><button type="submit" class="btn">${icon('search')} ${t('replace.search')}</button></div><div id="replace-results" aria-live="polite"></div><p id="form-error" class="form-error" role="alert"></p></form>`);
  modal.classList.add('replace-dialog');
  const form=$('#replace-form'),results=$('#replace-results');let query=null,matches=[];
  const body=()=>({find:form.find.value,replace:form.replace.value,match_case:form.match_case.checked});
  const count=()=>{const n=results.querySelectorAll('[data-replace-key]:checked').length;const go=$('#replace-apply');if(go){go.disabled=!n;go.textContent=t('replace.apply',{n});}};
  form.oninput=e=>{if(e.target.matches('[data-replace-key],[data-replace-all]'))return;if(query){query=null;results.innerHTML=`<p class="helper">${t('replace.search_again')}</p>`;}};
  form.onsubmit=e=>{e.preventDefault();formSubmit(form,async()=>{
    query=body();matches=(await api(`/activities/${activity.id}/replace`,'POST',query)).matches;
    if(!matches.length){results.innerHTML=`<p class="helper">${t('replace.none')}</p>`;return;}
    const records=new Set(matches.map(m=>m.record_id)).size;
    results.innerHTML=`<div class="replace-summary"><strong>${t('replace.found',{n:matches.length,records})}</strong><label><input type="checkbox" data-replace-all checked> ${t('replace.select_all')}</label></div><ul class="replace-list">${matches.map(m=>`<li><label><input type="checkbox" data-replace-key value="${esc(m.key)}" checked><span><strong>${esc(m.title)}</strong> <small>${esc(label(m.category))} · ${esc(m.field==='title'?t('replace.field_title'):label(m.field))}${m.status==='confirmed'?` · ${t('label.confirmed')}`:''}</small><span class="replace-before">${replaceMark(replaceSnippet(m.before,query.find,query.match_case),query.find,query.match_case)}</span><span class="replace-after">→ ${esc(replaceSnippet(m.after,query.replace||' ',true))}</span></span></label></li>`).join('')}</ul><p class="helper">${t('replace.helper')}</p><div class="modal-actions"><button type="button" class="btn" data-action="close-modal">${t('common.cancel')}</button><button type="button" class="btn primary" id="replace-apply"></button></div>`;
    results.querySelector('[data-replace-all]').onchange=e=>{results.querySelectorAll('[data-replace-key]').forEach(c=>c.checked=e.target.checked);count();};
    results.querySelectorAll('[data-replace-key]').forEach(c=>c.onchange=count);count();
    $('#replace-apply').onclick=async()=>{
      const keys=[...results.querySelectorAll('[data-replace-key]:checked')].map(c=>c.value);if(!keys.length)return;
      const button=$('#replace-apply');setButtonBusy(button,true);
      try{const result=await api(`/activities/${activity.id}/replace`,'POST',{...query,keys,confirmed:true});activity=result.activity;modal.close();renderWorkspace();toast(t('replace.done',{n:result.replaced,records:result.records}));}
      catch(error){$('#form-error').textContent=error.message;setButtonBusy(button,false);}
    };
  });};
  $('#replace-find').focus();
}
function batchEdit() {
  const records=categoryRecords().filter(r=>selectedRecordIds.has(r.id));
  const keys=unique(records.flatMap(r=>Object.keys(r.fields)));
  openModal(t('ws.batch_edit_title',{n:records.length}),`<form id="batch-edit-form"><div class="form-field"><label for="batch-key">${t('ws.field')}</label><select id="batch-key" name="key">${keys.map(key=>`<option value="${key}">${esc(label(key))}</option>`).join('')}</select></div><div class="form-field"><label for="batch-value">${t('ws.new_value')}</label><input id="batch-value" name="value"></div><p class="helper">${t('ws.batch_edit_helper')}</p>${actionsFooter(t('ws.update_selected'))}</form>`);
  $('#batch-edit-form').onsubmit=e=>{e.preventDefault();formSubmit(e.target,async fd=>{const key=fd.get('key'),raw=fd.get('value').trim(),numeric=['personnel_count','participant_count','working_hours','total_person_hours','resource_quantity','activity_duration_hours','financial_amount','output_quantity','session_count','unique_participant_count','registration_count','response_count'].includes(key)||(activity.custom_fields||[]).some(f=>f.key===key&&f.field_type==='number');const value=raw===''?null:numeric?Number(raw):raw;if(numeric&&raw!==''&&!Number.isFinite(value))throw new Error(t('ws.enter_valid_number'));activity=await api(`/activities/${activity.id}/batch-edit`,'POST',{record_ids:records.map(r=>r.id),fields:{[key]:value}});selectedRecordIds.clear();modal.close();renderWorkspace();toast(t('ws.selected_updated'));});};
}
function linkEvidence(record) {
  openModal(t('ws.link_evidence_title'),`<form id="link-form"><div class="checkbox-list">${activity.files.map(file=>`<label><input type="checkbox" name="files" value="${file.id}" ${record.evidence_ids.includes(file.id)?'checked':''}> ${esc(file.name)}</label>`).join('')||`<p>${t('ws.no_files_uploaded')}</p>`}</div>${actionsFooter(t('ws.save_links'))}</form>`);
  $('#link-form').onsubmit=e=>{e.preventDefault();formSubmit(e.target,async fd=>{activity=await api(`/records/${record.id}/evidence`,'POST',{file_ids:fd.getAll('files')});renderWorkspace();detailDrawer(activity.records.find(r=>r.id===record.id));toast(t('ws.evidence_linked'));});};
}
function evidenceDetail(file) {
  const records=activity.records.filter(r=>r.source.file_id===file.id||r.evidence_ids.includes(file.id));
  const ext=file.name.split('.').pop().toLowerCase(),url=`/api/files/${file.id}/content`;
  const preview=['png','jpg','jpeg','webp','heic','heif'].includes(ext)?`<img class="evidence-preview" src="${url}" alt="${esc(file.name)}">`:['mp4','mov'].includes(ext)?`<video class="evidence-preview" src="${url}" controls></video>`:['mp3','wav','m4a'].includes(ext)?`<audio src="${url}" controls></audio>`:'';
  openModal(file.name,`${badge(file.status)}${preview}${file.warning?`<p class="helper">${esc(file.warning)}</p>`:''}<section class="drawer-section"><h3>${t('ws.descriptions_related')}</h3>${records.map(r=>`<div class="evidence-record"><button class="cell-link" data-work="detail" data-id="${r.id}">${esc(r.title)}</button>${badge(r.review_status)}${r.fields.content_description?`<p>${esc(r.fields.content_description)}</p><small>${r.source.kind==='manual'?t('ws.human_description'):t('ws.extracted_description')}</small>`:''}</div>`).join('')||`<p class="muted">${t('ws.no_related_records')}</p>`}</section><div class="actions"><button class="btn" data-work="describe" data-id="${file.id}">${t('ws.add_description')}</button><a class="btn" href="/api/files/${file.id}">${t('common.download_original')}</a></div>`);modal.classList.add('detail-drawer');
}
function describeFile(file) {
  openModal(t('ws.add_evidence_description'),`<form id="description-form">${field('content_description','','long',true)}${actionsFooter(t('ws.save_description'))}</form>`);
  $('#description-form').onsubmit=e=>{e.preventDefault();formSubmit(e.target,async fd=>{activity=await api(`/activities/${activity.id}/records`,'POST',{category:'observations',title:t('ws.description_title',{name:file.name}).slice(0,180),fields:{content_description:fd.get('content_description')},source:{kind:'manual',file_id:file.id,label:file.name}});modal.close();renderWorkspace();toast(t('ws.description_saved'));});};
}
uploadForm = function() {
  const mode=activity.ai_mode||'ask';
  const aiDefault=mode==='auto'?'checked':mode==='offline'?'disabled':'';
  openModal(t('ws.import_data'),`<form id="upload-form"><p class="helper">${mode==="offline"?rt("離線模式已開啟","Offline mode"):rt("勾選 AI 會將相關內容傳送至 OpenAI。","Enabling AI sends the selected content to OpenAI.")}</p><div class="form-field"><label for="upload-file">${t('ws.choose_file')}</label><input id="upload-file" type="file" multiple accept="${purposeAccept.evidence}" required aria-describedby="upload-help"><p class="helper" id="upload-help">${t('ws.max_12mb')} ${t('ws.import_help')}</p></div><div id="upload-batch-fields" hidden></div><div id="upload-purpose-fields" hidden><div class="form-field" id="upload-single-purpose"><label for="upload-purpose">${t('ws.file_purpose')}</label><select id="upload-purpose" required></select><p class="helper" id="upload-purpose-help"></p></div><div id="upload-photo-options" hidden><label class="inline-check"><input id="upload-photo-auto" type="checkbox" ${aiDefault}>${t('photo.auto_upload')}</label><p class="helper">${t('photo.upload_notice')}</p></div><div id="upload-excel-options" hidden><label class="inline-check"><input id="upload-excel-ai" type="checkbox" ${aiDefault}>${t('map.upload_ai')}</label></div><div id="upload-document-options" hidden><label class="inline-check"><input id="upload-document-auto" type="checkbox" ${aiDefault}>${t('proposal.auto')}</label><p class="helper">${t('proposal.notice')}</p></div></div>${actionsFooter(t('ws.import_data'))}</form>`);
  const fileInput=$('#upload-file'),purposeInput=$('#upload-purpose');
  let manualPurpose=false,batchJobs=[];
  const updatePurpose=()=>{
    const purposes=batchJobs.length>1?batchJobs.map(j=>j.purpose):[purposeInput.value];
    const purpose=purposeInput.value;
    $('#upload-photo-options').hidden=!purposes.includes('photo');
    $('#upload-document-options').hidden=!purposes.includes('document');
    $('#upload-excel-options').hidden=!purposes.includes('excel');
    $('#upload-purpose-help').textContent=t(purpose==='excel'?'ws.upload_help_excel':purpose==='survey'?'ws.import_help_survey':'ws.import_help_other');
  };
  fileInput.onchange=()=>{
    const selectedFiles=[...fileInput.files],multiple=selectedFiles.length>1;
    batchJobs=multiple?selectedFiles.map(file=>({file,purpose:defaultUploadPurpose(file.name)})):[];
    $('#upload-batch-fields').hidden=!multiple;
    $('#upload-single-purpose').hidden=multiple;purposeInput.disabled=multiple;
    if(multiple){
      $('#upload-purpose-fields').hidden=false;
      $('#upload-batch-fields').innerHTML=`<p class="helper">${t('upload_batch.selection',{n:batchJobs.length})}</p><div class="upload-batch-list">${batchJobs.map((job,i)=>{
        const ext='.'+job.file.name.split('.').pop().toLowerCase();
        const compatible=Object.keys(purposeLabels).filter(key=>purposeAccept[key].split(',').includes(ext));
        return `<div class="upload-batch-item"><div><strong>${esc(job.file.name)}</strong><span class="subtext">${(job.file.size/1024).toFixed(1)} KB${job.file.size>12*1024*1024?` · ${t('ws.choose_file_12mb')}`:''}</span></div><label>${t('ws.file_purpose')}<select data-upload-purpose="${i}" aria-label="${esc(t('upload_batch.purpose_for',{name:job.file.name}))}">${compatible.map(key=>`<option value="${key}" ${key===job.purpose?'selected':''}>${purposeLabel(key)}</option>`).join('')||`<option value="">${t('ws.import_invalid_purpose')}</option>`}</select></label></div>`;
      }).join('')}</div>`;
      modal.classList.add('upload-batch-dialog');
      modal.querySelectorAll('[data-upload-purpose]').forEach(select=>select.onchange=()=>{batchJobs[Number(select.dataset.uploadPurpose)].purpose=select.value;updatePurpose();});
      updatePurpose();return;
    }
    modal.classList.remove('upload-batch-dialog');
    const file=fileInput.files[0];
    $('#upload-purpose-fields').hidden=!file;
    if(!file){purposeInput.innerHTML='';return;}
    const ext='.'+file.name.split('.').pop().toLowerCase();
    const compatible=Object.keys(purposeLabels).filter(key=>purposeAccept[key].split(',').includes(ext));
    if(!compatible.includes(purposeInput.value))manualPurpose=false;
    const preferred=defaultUploadPurpose(file.name);
    const selected=manualPurpose&&compatible.includes(purposeInput.value)?purposeInput.value:preferred;
    purposeInput.innerHTML=compatible.map(key=>`<option value="${key}" ${key===selected?'selected':''}>${purposeLabel(key)}</option>`).join('');
    if(!compatible.includes(selected))purposeInput.value=compatible[0]||'';
    if(selected!==purposeInput.value)manualPurpose=false;
    updatePurpose();
  };
  purposeInput.onchange=()=>{manualPurpose=true;updatePurpose();};
  $('#upload-form').onsubmit=e=>{e.preventDefault();formSubmit(e.target,async()=>{
    if(batchJobs.length>1){
      await uploadBatchFiles(batchJobs,{
        photo:$('#upload-photo-auto').checked,document:$('#upload-document-auto').checked,excel:$('#upload-excel-ai').checked,
      });return;
    }
    const file=fileInput.files[0];if(!file||file.size>12*1024*1024)throw new Error(t('ws.choose_file_12mb'));
    const purpose=purposeInput.value;
    const ext='.'+file.name.split('.').pop().toLowerCase();
    if(!purpose||!purposeAccept[purpose]?.split(',').includes(ext))throw new Error(t('ws.import_invalid_purpose'));
    const content=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=()=>reject(new Error(t('ws.cannot_read_file')));reader.readAsDataURL(file);});
    const autoPhoto=purpose==='photo'&&$('#upload-photo-auto').checked,previousFileIds=new Set(activity.files.map(f=>f.id));
    const autoDocument=purpose==='document'&&$('#upload-document-auto').checked;
    activity=await api(`/activities/${activity.id}/files`,'POST',{name:file.name,content,purpose,...(purpose==='excel'?{ai_assist:$('#upload-excel-ai').checked}:{})});rawCache.clear();modal.close();renderWorkspace();
    const uploaded=activity.files.find(f=>!previousFileIds.has(f.id))||activity.files.find(f=>f.id===activity.upload_result?.file_id);
    if(activity.upload_result?.duplicate){toast(t(activity.upload_result.restored_sheets.length?'worksheet.restored':'worksheet.already_present',{n:activity.upload_result.restored_sheets.length}));return;}
    if(autoPhoto&&uploaded.status!=='error'){preparePhotoFile(uploaded,true);return;}
    if(autoDocument&&uploaded.status!=='error'){prepareDocumentFile(uploaded,true);return;}
    if(uploaded.status==='needs_setup'){await surveySetup(uploaded.id);toast(t('ws.confirm_question_types'));return;}
    if(uploaded.sheet_mapping?.pending&&uploaded.status!=='error'){await sheetMapping(uploaded.id);toast(t('map.upload_toast',{n:uploaded.sheet_mapping.pending}));return;}
    toast(uploaded.status==='error'?t('ws.processing_failed_toast'):t('ws.file_saved_toast'));
    if(uploaded.kind==='excel'&&uploaded.warning)showImportWarnings(uploaded);
  });};
}

// File names usually say what a file is (簽到表, 問卷回饋, 企劃書); the extension decides only when they do not.
const UPLOAD_NAME_HINTS=[['attendance',/簽到|簽名|出席|點名|attendance|sign[-_ ]?in/i],['survey',/問卷|回饋|回覆|滿意度|survey|feedback|questionnaire/i],['document',/企劃|計畫書|計劃書|提案|成果報告|結案|proposal/i]];
function defaultUploadPurpose(name){
  const ext='.'+name.split('.').pop().toLowerCase();
  const hinted=UPLOAD_NAME_HINTS.find(([purpose,pattern])=>pattern.test(name)&&purposeAccept[purpose]?.split(',').includes(ext));
  if(hinted)return hinted[0];
  return ['.xlsx','.xls','.csv'].includes(ext)?'excel':['.png','.jpg','.jpeg','.webp','.heic','.heif'].includes(ext)?'photo':['.mp3','.wav','.m4a'].includes(ext)?'audio':['.pdf','.txt','.docx','.pptx'].includes(ext)?'document':'evidence';
}
async function uploadBatchFiles(selection,options){
  const activityId=activity.id,jobs=selection.map(j=>({...j,status:'queued',message:'',fileId:null}));
  let stop=false,done=0,latestActivity=activity;
  const form=$('#upload-form');
  const controls=[...modal.querySelectorAll('input,select,button')].map(el=>[el,el.disabled]);
  controls.forEach(([el])=>el.disabled=true);form.setAttribute('aria-busy','true');
  $('#upload-batch-fields').innerHTML=`<p id="upload-batch-progress" role="status" aria-live="polite"></p><progress id="upload-batch-meter" max="${jobs.length}" value="0" aria-label="${t('upload_batch.progress')}"></progress><p class="helper" id="upload-batch-note">${t('upload_batch.keep_open')}</p><div id="upload-batch-results" class="upload-batch-list"></div><button type="button" class="btn" id="upload-batch-stop">${t('upload_batch.stop')}</button>`;
  const progress=$('#upload-batch-progress'),meter=$('#upload-batch-meter'),results=$('#upload-batch-results');
  $('#upload-batch-stop').onclick=e=>{stop=true;e.target.disabled=true;};
  const preventClose=e=>e.preventDefault();modal.addEventListener('cancel',preventClose);
  const redraw=()=>{
    progress.textContent=t('upload_batch.progress_n',{done,n:jobs.length});meter.value=done;
    results.innerHTML=jobs.map(job=>`<div class="upload-batch-item"><div><strong>${esc(job.file.name)}</strong><span class="subtext">${esc(purposeLabel(job.purpose))}</span></div><div><span>${t(uploadBatchStatusText[job.status])}</span>${job.message?`<p class="helper">${esc(job.message)}</p>`:''}</div></div>`).join('');
  };
  try{
    for(const job of jobs){
      if(stop){job.status='stopped';redraw();continue;}
      job.status='uploading';redraw();
      try{
        if(job.file.size>12*1024*1024)throw new Error(t('ws.choose_file_12mb'));
        const ext='.'+job.file.name.split('.').pop().toLowerCase();
        if(!purposeAccept[job.purpose]?.split(',').includes(ext))throw new Error(t('ws.import_invalid_purpose'));
        const content=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=()=>reject(new Error(t('ws.cannot_read_file')));reader.readAsDataURL(job.file);});
        const previousIds=new Set(latestActivity.files.map(f=>f.id));
        const updated=await api(`/activities/${activityId}/files`,'POST',{name:job.file.name,content,purpose:job.purpose,...(job.purpose==='excel'?{ai_assist:options.excel}:{})});
        const uploaded=updated.files.find(f=>f.id===updated.upload_result?.file_id)||updated.files.find(f=>!previousIds.has(f.id));
        if(!uploaded)throw new Error(t('ws.processing_failed_toast'));
        job.fileId=uploaded.id;latestActivity=updated;if(activity?.id===activityId)activity=updated;rawCache.clear();
        if(updated.upload_result?.duplicate){
          job.status='duplicate';job.message=t(updated.upload_result.restored_sheets.length?'worksheet.restored':'worksheet.already_present',{n:updated.upload_result.restored_sheets.length});
        }else if(uploaded.status==='error'){
          job.status='saved_error';job.message=uploaded.warning||t('ws.processing_failed_toast');
        }else{
          job.status='uploaded';
          if(!stop&&options[job.purpose]&&['photo','document'].includes(job.purpose)){
            job.status='processing';redraw();
            try{
              const processed=await api(`/files/${uploaded.id}/process`,'POST',{revision:uploaded.preparation?.revision||0,consent:true,overwrite:false});
              if(processed.activity){latestActivity=processed.activity;if(activity?.id===activityId)activity=processed.activity;}
              job.status=processed.available?'uploaded':'saved_error';job.message=processed.message||'';
            }catch(error){job.status='saved_error';job.message=error.message;}
          }
        }
      }catch(error){job.status='failed';job.message=error.message;}
      done++;redraw();
    }
  }finally{
    modal.removeEventListener('cancel',preventClose);
    controls.forEach(([el,disabled])=>el.disabled=disabled);
    if(form.isConnected)form.setAttribute('aria-busy','false');
    if(activity.id===activityId)renderWorkspace();
  }
  const saved=jobs.filter(j=>j.fileId).length;
  if(activity?.id!==activityId){toast(t('upload_batch.summary',{saved,n:jobs.length}));return;}
  openModal(t('upload_batch.finished'),`<p role="status">${t('upload_batch.summary',{saved,n:jobs.length})}</p><div class="upload-batch-list">${jobs.map(job=>`<div class="upload-batch-item"><div><strong>${esc(job.file.name)}</strong><span class="subtext">${esc(purposeLabel(job.purpose))}</span></div><div><span>${t(uploadBatchStatusText[job.status])}</span>${job.message?`<p class="helper">${esc(job.message)}</p>`:''}${job.fileId?`<button class="btn small" data-work="evidence-detail" data-id="${job.fileId}">${t('common.details')}</button>`:''}</div></div>`).join('')}</div><div class="modal-actions"><button type="button" class="btn primary" data-action="close-modal">${t('common.close')}</button></div>`);
  modal.classList.add('upload-batch-dialog');
}
const uploadBatchStatusText={queued:'upload_batch.queued',uploading:'upload_batch.uploading',processing:'upload_batch.processing',uploaded:'upload_batch.uploaded',duplicate:'upload_batch.duplicate',saved_error:'upload_batch.saved_error',failed:'upload_batch.failed',stopped:'upload_batch.stopped'};

function showImportWarnings(file) {
  openModal(t('ws.check_workbook'),`<p><strong>${esc(file.name)}</strong></p><p class="helper">${t('ws.check_workbook_helper')}</p><p class="upload-notice">${esc(file.warning)}</p><div class="modal-actions"><button class="btn" data-action="close-modal">${t('common.close')}</button>${file.name.toLowerCase().endsWith('.xlsx')?`<button class="btn" data-work="raw" data-id="${file.id}">${t('ws.view_original_mapping')}</button>`:''}<button class="btn primary" data-work="review-import">${t('ws.review_imported')}</button></div>`);
}

function originalFieldButton(record,key,value=null) {
  const source=record.source;
  const file=activity.files.find(f=>f.id===source.file_id);
  if(!file?.name.toLowerCase().endsWith('.xlsx')||!source.sheet_name||!source.row_number)return '';
  const numeric=typeof value==='number';
  return `<button type="button" class="${numeric?'source-value':'btn small'}" data-work="raw" data-id="${file.id}" data-sheet="${esc(source.sheet_name)}" data-row="${source.row_number}" data-source-record="${record.id}" data-field="${esc(key)}" title="${t('ws.view_original_cell')}" aria-label="${t('ws.view_original_cell_for',{field:esc(label(key))})}">${numeric?fmt(value):t('ws.view_original_cell')}</button>`;
}
function excelColumnName(index) {
  let name='';for(let n=index+1;n>0;n=Math.floor((n-1)/26))name=String.fromCharCode(65+(n-1)%26)+name;return name;
}
function sourceColumns(record,key,rows) {
  if(!record||!key)return [];
  const exact=record.source.field_columns?.[key]??record.source.mapping?.[key];
  if(exact!==undefined)return (Array.isArray(exact)?exact:[exact]).filter(c=>Number.isInteger(c)&&c>=0);
  const headers={personnel_type:['人力類別'],personnel_role:['人員名稱'],personnel_count:['人數'],working_hours:['工時'],
    contribution_stage:['投入區間'],resource_quantity:['數量'],resource_unit:['單位'],participant_group:['參與對象'],organization_name:['所屬單位/學校'],
    participant_count:['參與人數'],activity_duration_hours:['活動時數'],evaluation_method:['成效評估方式'],quantitative_results:['量化評估結果'],
    evaluation_notes:['評估特殊事項'],notes:['備註'],activity_name:['活動名稱'],activity_date:['活動日期']};
  if(key==='total_person_hours')headers[key]=typeof record.fields.personnel_count==='number'&&typeof record.fields.working_hours==='number'?['人數','工時']:['小計'];
  const custom=record.source.custom_field_labels?.[key]||activity.field_labels?.[key];
  const wanted=custom?[custom]:headers[key]||[];
  const normalize=value=>String(value??'').replace(/\s/g,'').toLowerCase();
  for(const row of rows.slice(0,10)) {
    if(row.row_number>=record.source.row_number)break;
    const found=[];
    for(const label of wanted) {
      const cols=Object.entries(row.values).filter(([,value])=>normalize(value)===normalize(label)).map(([c])=>Number(c));
      if(cols.length!==1){found.length=0;break;}found.push(cols[0]);
    }
    if(found.length)return found;
    if(key==='resource_item'){
      const cols=Object.entries(row.values).filter(([,value])=>normalize(value).startsWith('製造資本')).map(([c])=>Number(c));
      if(cols.length===1)return cols;
    }
  }
  return [];
}
// Workbook view: every row and column as in Excel (row numbers, column letters, cell colours), read live from the
// original file. Per-row keep/exclude decisions, per-column Anonymize and the To resolve checklist are stored on the server.
const rawPageSize=100;let rawFocus=null;
async function rawPreview(fileId,sheetName='',rowNumber=null,recordId=null,fieldKey=null,refresh=false) {
  if(refresh||!rawCache.has(fileId))rawCache.set(fileId,await api(`/files/${fileId}/preview`));
  rawFile=rawCache.get(fileId);rawSheet=sheetName&&rawFile.sheets.some(s=>s.name===sheetName)?sheetName:rawFile.sheets[0]?.name||'';rawSelected.clear();
  const rows=rawFile.sheets.find(s=>s.name===rawSheet)?.rows||[];
  const record=activity.records.find(r=>r.id===recordId);
  rawTarget=rowNumber?{sheet:rawSheet,row:Number(rowNumber),columns:sourceColumns(record,fieldKey,rows),field:fieldKey}:null;
  rawFocus=rowNumber?{row:Number(rowNumber)}:null;rawPage=rowNumber?rawPageOf(Number(rowNumber)):0;
  renderRaw();
}
function rawPageOf(row){return Math.max(0,Math.floor((row-1)/rawPageSize));}
function rawColor(color){return /^#[0-9A-F]{6}$/i.test(color||'')?color:'';}
function rawColumnIndex(letters){let n=0;for(const c of letters)n=n*26+c.charCodeAt(0)-64;return n-1;}
function rawLetter(i){let s='';i=Number(i)+1;while(i){const r=(i-1)%26;s=String.fromCharCode(65+r)+s;i=Math.floor((i-1)/26);}return s;}
function checklistItem(item,fileId) {
  const jump=`data-work="raw-jump" data-id="${fileId}" data-sheet="${esc(item.sheet)}" ${item.row?`data-row="${item.row}"`:''} ${item.column!=null?`data-column="${item.column}"`:''}`;
  const res=(text,on)=>`<button type="button" class="btn small" data-work="raw-resolve" data-id="${fileId}" data-sheet="${esc(item.kind==='identical_sheets'?'':item.sheet)}" data-key="${esc(item.key)}" data-value="${on?'0':'1'}">${on?t('common.undo'):text}</button>`;
  // Every open item can also be ignored; blocking ones ask first because the rows/column are then kept as they are.
  const ignore=`<button type="button" class="btn small" data-work="raw-resolve" data-id="${fileId}" data-sheet="${esc(item.kind==='identical_sheets'?'':item.sheet)}" data-key="${esc(item.key)}" data-value="1" data-resolution="ignored" ${item.blocking?`data-confirm="${esc(item.kind==='duplicate'?t('ws.ignore_duplicate_confirm'):t('ws.ignore_name_confirm'))}"`:''}>${t('ws.ignore')}</button>`;
  let actions='';
  if(item.marked)actions=res('',true);
  else if(!item.resolved&&item.kind==='duplicate')actions=res(t('ws.not_same_person'),false);
  else if(!item.resolved&&(item.kind==='identical_sheets'||item.kind==='coloured_row'))actions=res(t('ws.acknowledge'),false);
  if(!item.resolved&&item.blocking&&item.kind!=='name_column')actions+=ignore;
  if(item.kind==='name_column'&&!item.resolved)actions=ignore+`<button type="button" class="btn small" data-work="raw-column" data-id="${fileId}" data-sheet="${esc(item.sheet)}" data-column="${item.column}" data-setting="anonymize" data-value="1">${t('ws.anonymize')}</button><button type="button" class="btn small" data-work="raw-column" data-id="${fileId}" data-sheet="${esc(item.sheet)}" data-column="${item.column}" data-setting="not_name" data-value="1">${t('ws.not_a_name')}</button>`;
  const times=item.kind==='duplicate'?`<span class="subtext">${item.rows.map(r=>`${t('ws.row_n',{n:r})}${item.timestamps[r]?` · ${esc(item.timestamps[r])}`:''}`).join(' / ')}</span>`:'';
  const swatch=item.color?`<span class="raw-swatch" style="background:${rawColor(item.color)||'transparent'}"></span>`:'';
  return `<li class="${item.resolved?'resolved':''}"><span class="badge ${item.ignored?'':item.resolved?'green':item.blocking?'amber':'outline'}">${item.ignored?t('ws.ignored'):item.resolved?t('ws.resolved'):item.blocking?t('ws.required'):t('ws.reminder')}</span><button type="button" class="cell-link" ${jump}>${swatch}${esc(item.sheet)} · ${esc(item.message)}</button>${times}<div class="actions">${actions}</div></li>`;
}
// collapsible: the workbook view shows the checklist as a one-line bar so the sheet keeps the only scroll area.
let rawChecklistOpen=false;
function checklistHtml(items,fileId,collapsible=false){
  if(!items.length)return '';
  const open=items.filter(i=>!i.resolved).length,title=t('ws.to_resolve',{n:open}),list=`<ul>${items.map(i=>checklistItem(i,fileId)).join('')}</ul>`;
  // One light per item in the same colour as its badge: amber = must handle, grey = reminder, green = handled.
  const lights=items.map(i=>{const state=i.ignored?'ignored':i.resolved?'done':i.blocking?'required':'reminder';return `<span class="status-light ${state}" title="${esc(i.message)}"></span>`;}).join('');
  const blocking=items.some(i=>!i.resolved&&i.blocking);
  return collapsible?`<details class="raw-checklist collapsible ${blocking?'has-open':'all-done'}" ${rawChecklistOpen?'open':''}><summary><span class="status-lights" aria-hidden="true">${lights}</span>${title}</summary>${list}</details>`:`<section class="raw-checklist"><h3>${title}</h3>${list}</section>`;
}
function renderRaw() {
  const sheet=rawFile.sheets.find(s=>s.name===rawSheet);
  if(!sheet){openModal(t('ws.workbook_view'),`<p class="muted">${t('ws.no_worksheets')}</p>`);return;}
  const target=rawTarget?.sheet===rawSheet?rawTarget:null;
  const sourceLocation=target?`${rawSheet}!${target.columns.length?target.columns.map(c=>excelColumnName(c)+target.row).join(', '):t('ws.row_lower',{n:target.row})}`:'';
  const byRow=new Map(sheet.rows.map(r=>[r.row_number,r])),maxRow=Math.max(sheet.max_row,1),cols=[...Array(sheet.max_column+1).keys()];
  const start=rawPage*rawPageSize+1,end=Math.min(maxRow,start+rawPageSize-1),numbers=[];for(let n=start;n<=end;n++)numbers.push(n);
  const anon=new Set(sheet.anonymized),notName=new Set(sheet.not_name),nameLike=new Set(sheet.name_like),ident=new Set(sheet.identity_columns);
  const head=cols.map(c=>`<th class="${rawFocus?.column===c?'raw-focus':''}" id="raw-col-${c}"><div>${rawLetter(c)}${ident.has(c)?` <span class="badge outline" title="${t('ws.identity_column')}">ID</span>`:''}</div><label class="raw-toggle"><input type="checkbox" data-raw-column="${c}" data-setting="anonymize" ${anon.has(c)?'checked':''}> ${t('ws.anonymize')}</label>${nameLike.has(c)?`<label class="raw-toggle"><input type="checkbox" data-raw-column="${c}" data-setting="not_name" ${notName.has(c)?'checked':''}> ${t('ws.not_a_name')}</label>`:''}</th>`).join('');
  const body=numbers.map(n=>{const r=byRow.get(n),values=r?(r.display_values||r.values):{},fill=sheet.fills[n]||{},d=sheet.decisions[n];
    return `<tr id="raw-row-${n}" data-raw-row="${n}" class="${target?.row===n?'raw-target-row':''} ${d?'raw-excluded':''} ${rawFocus?.row===n?'raw-focus':''}"><td><input type="checkbox" data-raw-select="${n}" aria-label="${t('ws.select_row',{n})}" ${rawSelected.has(n)?'checked':''}></td><th scope="row">${n}</th><td>${d?`<span class="badge amber">${t('ws.excluded_reason',{reason:esc(rawFile.reason_labels?.[d.reason]||d.reason)})}</span>${d.note?`<span class="subtext">${esc(d.note)}</span>`:''}<button type="button" class="btn small" data-work="raw-restore" data-value="${n}">${t('ws.restore')}</button>`:`<span class="muted">${t('ws.keep')}</span>`}${r?.mapped?`<span class="subtext">${t('ws.mapped')}</span>`:''}</td>${cols.map(c=>{const bg=rawColor(fill[c]||fill[-1]);const focusCls=rawFocus?.column===c?(rawFocus.row===n?'raw-focus-cell':rawFocus.row?'':'raw-focus-col'):'';return `<td data-source-column="${c}" data-raw-column="${c}" ${target?.row===n&&target.columns.includes(c)?'class="raw-target-cell" tabindex="-1"':focusCls?`class="${focusCls}"`:''}${bg?` style="background:${bg}"`:''}>${values[c]==null||values[c]===''?'':`<div class="raw-cell" title="${esc(String(values[c]))}">${esc(String(values[c]))}</div>`}</td>`;}).join('')}</tr>`;}).join('');
  openModal(t('ws.workbook_view'),`<div class="data-toolbar"><label for="raw-sheet">${t('ws.worksheet')}</label><select id="raw-sheet">${rawFile.sheets.map(s=>`<option value="${esc(s.name)}" ${s.name===rawSheet?'selected':''}>${esc(s.name)}</option>`).join('')}</select><label for="raw-goto">${t('ws.go_to_row')}</label><input id="raw-goto" type="number" min="1" max="${maxRow}" style="width:90px"><select id="raw-reason" aria-label="${t('ws.reason_for_excluding')}">${rawFile.reasons.map(r=>`<option value="${esc(r)}">${esc(rawFile.reason_labels?.[r]||r)}</option>`).join('')}</select><input id="raw-note" placeholder="${t('ws.note_optional')}" maxlength="500" style="width:160px"><button class="btn" data-work="raw-exclude" ${rawSelected.size?'':'disabled'}>${t('ws.exclude_selected')}</button><button class="btn primary" data-work="mapping" ${rawSelected.size?'':'disabled'}>${t('ws.map_selected_rows',{n:rawSelected.size})}</button></div>${target?`<p class="source-target" role="status">${t('ws.source_location',{location:`<strong>${esc(sourceLocation)}</strong>`})}${target.field&&!target.columns.length?` · ${t('ws.exact_column_unavailable')}`:""}</p>`:""}${checklistHtml(rawFile.checklist,rawFile.file_id,true)}<p class="helper">${t('ws.raw_helper')}</p><div class="table-scroll raw-scroll"><table class="dense-table raw-sheet-table"><thead><tr><th><input type="checkbox" id="raw-all" aria-label="${t('ws.select_visible_rows')}"></th><th>${t('ws.row')}</th><th>${t('ws.decision')}</th>${head}</tr></thead><tbody>${body}</tbody></table></div><div class="pagination"><span>${t('ws.raw_range',{start,end,total:maxRow,columns:sheet.max_column+1,excluded:Object.keys(sheet.decisions).length})}</span><div class="actions"><button class="btn small" data-work="raw-page" data-value="-1" ${rawPage?'':'disabled'}>${t('common.previous')}</button><button class="btn small" data-work="raw-page" data-value="1" ${end<maxRow?'':'disabled'}>${t('common.next')}</button></div></div>`);
  modal.classList.add('raw-dialog');
  modal.querySelectorAll('.raw-cell').forEach(cell=>cell.onclick=()=>cell.classList.toggle('expanded'));
  modal.querySelector('details.raw-checklist')?.addEventListener('toggle',e=>{rawChecklistOpen=e.target.open;});
  $('#raw-sheet').onchange=e=>{rawSheet=e.target.value;rawPage=0;rawFocus=null;rawSelected.clear();renderRaw();};
  $('#raw-goto').onchange=e=>{const n=Number(e.target.value);if(n>=1&&n<=maxRow){rawFocus={row:n};rawPage=rawPageOf(n);renderRaw();}};
  modal.querySelectorAll('[data-raw-select]').forEach(input=>input.onchange=()=>{input.checked?rawSelected.add(Number(input.dataset.rawSelect)):rawSelected.delete(Number(input.dataset.rawSelect));syncRaw();});
  $('#raw-all').onchange=e=>{for(const n of numbers)e.target.checked?rawSelected.add(n):rawSelected.delete(n);modal.querySelectorAll('[data-raw-select]').forEach(input=>input.checked=rawSelected.has(Number(input.dataset.rawSelect)));syncRaw();};
  modal.querySelectorAll('input[data-raw-column]').forEach(box=>box.onchange=async()=>{box.disabled=true;try{rawFile=await api(`/files/${rawFile.file_id}/columns`,'POST',{sheet_name:rawSheet,column:Number(box.dataset.rawColumn),setting:box.dataset.setting,value:box.checked});rawCache.set(rawFile.file_id,rawFile);renderRaw();}catch(e){toast(e.message);box.checked=!box.checked;box.disabled=false;}});
  function syncRaw(){const button=modal.querySelector('[data-work="mapping"]');button.disabled=!rawSelected.size;button.textContent=t('ws.map_selected_rows',{n:rawSelected.size});modal.querySelector('[data-work="raw-exclude"]').disabled=!rawSelected.size;}
  const highlighted=modal.querySelector('.raw-target-cell');
  if(highlighted){highlighted.scrollIntoView({block:'center',inline:'center'});highlighted.focus({preventScroll:true});return;}
  const focus=rawFocus?.row&&rawFocus?.column!=null?modal.querySelector('.raw-focus-cell'):rawFocus?.row?$(`#raw-row-${rawFocus.row}`):rawFocus?.column!=null?$(`#raw-col-${rawFocus.column}`):null;
  const box=modal.querySelector('.raw-scroll');
  if(focus&&box){const b=box.getBoundingClientRect(),f=focus.getBoundingClientRect();
    if(rawFocus.row)box.scrollTop+=f.top-b.top-(b.height-f.height)/2;
    if(rawFocus.column!=null)box.scrollLeft+=f.left-b.left-(b.width-f.width)/2;}
}
async function rawUpdate(path,body){rawFile=await api(`/files/${rawFile.file_id}/${path}`,'POST',body);rawCache.set(rawFile.file_id,rawFile);rawSelected.clear();renderRaw();}
function mappingForm(category='outputs') {
  const sheet=rawFile.sheets.find(s=>s.name===rawSheet),cols=[...new Set(sheet.rows.flatMap(r=>Object.keys(r.values)))].sort((a,b)=>Number(a)-Number(b));
  openModal(t('ws.map_rows_title'),`<form id="mapping-form"><label for="mapping-category">${t('ws.target_category')}</label><select id="mapping-category">${Object.keys(definitions).map(c=>`<option value="${c}" ${c===category?'selected':''}>${label(c)}</option>`).join('')}</select><p class="helper">${t('ws.mapping_helper',{n:rawSelected.size,sheet:esc(rawSheet)})}</p><div class="mapping-grid">${Object.keys(categoryFields(category)).map(key=>`<label>${esc(label(key))}<select name="${key}"><option value="">${t('ws.do_not_map')}</option>${cols.map(c=>`<option value="${c}">${t('ws.column_sample',{n:Number(c)+1,sample:esc(String(sheet.rows.find(r=>present(r.values[c]))?.values[c]??'').slice(0,60))})}</option>`).join('')}</select></label>`).join('')}</div>${actionsFooter(t('ws.import_mapped_rows'))}</form>`);
  $('#mapping-category').onchange=e=>mappingForm(e.target.value);
  $('#mapping-form').onsubmit=e=>{e.preventDefault();formSubmit(e.target,async fd=>{const mapping={};for(const [key,value] of fd)if(value!=='')mapping[key]=Number(value);activity=await api(`/files/${rawFile.file_id}/map`,'POST',{sheet_name:rawSheet,category,mapping,row_numbers:[...rawSelected]});rawCache.delete(rawFile.file_id);modal.close();renderWorkspace();toast(t('ws.mapped_imported'));});};
}

function renderProjects(list) {
  $('#breadcrumb').textContent=t('shell.projects');
  main.innerHTML=`<div class="page-heading"><div><span class="eyebrow">${t('ws.workspace')}</span><h1>${t('shell.projects')}</h1><p>${t('ws.projects_summary',{n:list.length})}</p></div><button class="btn primary" data-work="project-new">${icon('plus')} ${t('ws.new_project')}</button></div><section class="panel">${list.length?`<div class="table-scroll"><table class="dense-table"><thead><tr><th>${t('ws.project')}</th><th>${t('shell.activities')}</th><th>${t('ws.shared_fields')}</th><th>${t('ws.records')}</th><th>${t('label.review')}</th><th>${t('ws.last_activity')}</th></tr></thead><tbody>${list.map(p=>`<tr class="activity-row" data-project-id="${p.id}" tabindex="0" role="link" aria-label="${t('ws.open_name',{name:esc(p.name)})}"><td><strong>${esc(p.name)}</strong>${p.description?`<span class="subtext">${esc(p.description.slice(0,120))}</span>`:''}</td><td>${p.activity_count}</td><td>${p.field_count}</td><td>${p.record_count}</td><td>${p.pending_count?`<span class="badge amber">${t('ws.n_pending',{n:p.pending_count})}</span>`:p.record_count?`<span class="badge green">${t('common.reviewed')}</span>`:`<span class="badge outline">${t('common.draft')}</span>`}</td><td>${esc(fmtDate(p.last_activity_at))}</td></tr>`).join('')}</tbody></table></div>`:empty(t('ws.no_projects'),t('ws.no_projects_text'))}</section>`;
}
const projectFieldRow = (f={}) => `<tr data-field-row data-key="${esc(f.key||'')}"><td><select name="category" aria-label="${t('ws.category')}" ${f.key?'disabled':''}>${Object.keys(definitions).map(c=>`<option value="${c}" ${c===(f.category||'outputs')?'selected':''}>${label(c)}</option>`).join('')}</select></td><td><input name="label" value="${esc(f.label||'')}" aria-label="${t('ws.field_label')}" maxlength="160" required></td><td><select name="field_type" aria-label="${t('ws.field_type')}" ${f.key?'disabled':''}><option value="text">${t('ws.type_text')}</option><option value="number" ${f.field_type==='number'?'selected':''}>${t('ws.type_number')}</option></select></td><td><div class="actions"><button type="button" class="btn small" data-work="field-move" data-value="-1" aria-label="${t('ws.move_field_up')}">↑</button><button type="button" class="btn small" data-work="field-move" data-value="1" aria-label="${t('ws.move_field_down')}">↓</button><button type="button" class="btn small danger-text" data-work="field-remove" aria-label="${t('ws.remove_field')}">${icon('trash')}</button></div></td></tr>`;
function renderProject(p) {
  currentProject=p;
  const s=p.summary;
  $('#breadcrumb').textContent=`${t('shell.projects')} / ${p.name}`;
  main.innerHTML=`<a class="back-link" href="#projects">${icon('back')} ${t('shell.projects')}</a><div class="page-heading"><div><h1>${esc(p.name)}</h1><p>${esc(p.description||t('ws.no_description'))}</p></div><div class="actions"><button class="btn" data-work="project-edit">${icon('edit')} ${t('common.edit')}</button><a class="btn" href="${withLang(`/api/projects/${p.id}/export`)}">${icon('download')} JSON</a><button class="btn primary" data-work="project-new-activity">${icon('plus')} ${t('ws.new_activity')}</button></div></div>
    <div class="metrics">${metricCard(t('shell.activities'),s.activity_count,t('ws.project_records_note',{n:s.record_count||0,pending:s.pending_count||0}))}${metricCard(t('label.participant_count'),s.participant_attendances,t('ws.confirmed_records_only'))}${metricCard(t('ws.personnel_hours'),s.personnel_hours,t('ws.person_hours_confirmed'))}${metricCard(t('ws.organizations'),s.organization_count,t('ws.across_confirmed'))}</div>
    ${projectTrends(p)}
    <section class="panel overview-section"><div class="section-head"><h2>${t('ws.shared_fields')}</h2><span class="muted">${t('ws.shared_fields_note')}</span></div><form id="project-fields-form"><div class="table-scroll"><table class="dense-table"><thead><tr><th>${t('ws.category')}</th><th>${t('ws.label_excel_header')}</th><th>${t('ws.type')}</th><th><span class="sr-only">${t('common.actions')}</span></th></tr></thead><tbody id="project-field-rows">${p.fields.map(projectFieldRow).join('')}</tbody></table></div><p class="helper">${t('ws.shared_fields_helper')}</p><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button type="button" class="btn" data-work="field-add">${icon('plus')} ${t('ws.add_field')}</button><button type="submit" class="btn primary">${t('ws.save_fields')}</button></div></form></section>
    <section class="panel overview-section"><div class="section-head"><h2>${t('shell.activities')}</h2><span class="muted">${t('ws.project_activities_note',{n:p.activities.length})}</span></div>${p.activities.length?activityTable(p.activities):empty(t('ws.no_project_activities'),t('ws.no_project_activities_text'))}</section>`;
  $('#project-fields-form').onsubmit=e=>{e.preventDefault();formSubmit(e.target,async()=>{
    const fields=[...main.querySelectorAll('[data-field-row]')].map(row=>{const value=name=>row.querySelector(`[name=${name}]`).value;return row.dataset.key?{key:row.dataset.key,label:value('label')}:{label:value('label'),category:value('category'),field_type:value('field_type')};});
    renderProject(await api(`/projects/${p.id}`,'PATCH',{name:p.name,description:p.description,fields}));toast(t('ws.shared_fields_saved'));
  });};
}
function projectForm(p=null) {
  openModal(p?t('ws.project_details'):t('ws.new_project'),`<form id="project-form">${field('name',p?.name,'text',true)}${field('description',p?.description,'long')}${p&&!p.activities.length?`<p class="helper"><button type="button" class="btn small danger-text" data-work="project-delete">${icon('trash')} ${t('ws.delete_empty_project')}</button></p>`:''}${actionsFooter(p?t('common.save_changes'):t('ws.create_project'))}</form>`);
  $('#project-form').onsubmit=e=>{e.preventDefault();formSubmit(e.target,async fd=>{const result=await api(p?`/projects/${p.id}`:'/projects',p?'PATCH':'POST',Object.fromEntries(fd));modal.close();if(p)renderProject(result);else location.hash=`project/${result.id}`;toast(p?t('ws.project_saved'):t('ws.project_created'));});};
}

// Questionnaire setup: the user confirms each column type; rating order and positive options need explicit confirmation.
const surveySeparators=[[',','ws.sep_comma'],['、','ws.sep_enum_comma'],[';','ws.sep_semicolon'],['；','ws.sep_fullwidth_semicolon'],['/','ws.sep_slash'],['\n','ws.sep_line_break']];
function separatorEditor(c,i){return `<label class="survey-separator">${t('ws.answer_separator')} <select data-survey-separator="${i}" aria-label="${t('ws.answer_separator_for',{letter:esc(c.letter)})}">${surveySeparators.map(([v,key],n)=>`<option value="${n}" ${c.separator===v?'selected':''}>${t(key)}${c.detected_separator===v?` · ${t('ws.detected')}`:''}</option>`).join('')}</select></label><span class="subtext">${t('ws.separator_note')}</span>`;}
// [type value, catalog key]; render the second element with t().
const surveyTypes=[['rating','label.rating'],['single','label.single'],['multiple','label.multiple'],['text','label.text'],['metadata','label.metadata'],['excluded','label.excluded']];
let surveyFile=null,surveySheet='',surveyColumns=[];
async function surveySetup(fileId,sheetName='') {
  surveyFile=await api(`/files/${fileId}/survey`);
  if(!surveyFile.sheets.length){toast(t('ws.no_header_worksheet'));return;}
  const open=surveyFile.sheets.filter(s=>!s.imported);
  surveySheet=sheetName||(open.length?open:surveyFile.sheets).reduce((a,b)=>b.columns.length>a.columns.length?b:a).name;
  loadSurveySheet();renderSurvey();
}
function loadSurveySheet() {
  surveyReuseDone=false;
  const sheet=surveyFile.sheets.find(s=>s.name===surveySheet),saved=new Map((sheet.saved_config?.columns||[]).map(c=>[c.column,c]));
  surveyColumns=sheet.columns.map(c=>{const config=saved.get(c.column)||{};return {...c,...config,scale:[...(config.scale||c.scale)],positive:[...(config.positive||c.positive)],confirmed:config.confirmed===true,separator:config.separator||c.separator||',',detected_separator:c.separator||','};});
}
function ratingEditor(c,i) {
  return `<div class="rating-editor"><p class="helper">${t('ws.rating_helper')}</p><ol>${c.scale.map((v,j)=>`<li><span>${esc(v)}</span><label><input type="checkbox" data-survey-positive="${i}" value="${esc(v)}" ${c.positive.includes(v)?'checked':''}> ${t('ws.positive')}</label><button type="button" class="btn small" data-survey-move="${i}:${j}:-1" ${j?'':'disabled'} aria-label="${t('ws.move_up',{value:esc(v)})}">↑</button><button type="button" class="btn small" data-survey-move="${i}:${j}:1" ${j<c.scale.length-1?'':'disabled'} aria-label="${t('ws.move_down',{value:esc(v)})}">↓</button></li>`).join('')}</ol><label class="rating-confirm"><input type="checkbox" data-survey-confirm="${i}" ${c.confirmed?'checked':''}> ${t('ws.rating_confirm')}</label></div>`;
}
// Questionnaire setup: full window, column list on the left, the selected column on the right, import bar at the bottom.
let surveyIndex=0,surveyOffer=null,surveyReuseDone=false;
// Offer the settings of an earlier questionnaire with the same questions (matched on the server by header text).
function surveyReuseHtml(sheet){
  const e=sheet.earlier_config;
  if(!e||sheet.imported||surveyReuseDone)return '';
  return `<div class="upload-notice survey-reuse" role="status"><p><strong>${t('ws.survey_reuse_offer',{file:esc(e.file_name),activity:esc(e.activity_name),matched:e.matched,n:e.questions})}</strong></p><p class="helper">${t('ws.survey_reuse_note')}</p><div class="actions"><button type="button" class="btn primary small" id="survey-reuse-apply">${t('ws.survey_reuse_apply')}</button><button type="button" class="btn small" id="survey-reuse-skip">${t('ws.same_scale_skip')}</button></div></div>`;
}
function applySurveyReuse(sheet){
  let applied=0;
  for(const entry of sheet.earlier_config.columns){
    const c=surveyColumns.find(x=>x.column===entry.column);if(!c||(c.identity&&!['metadata','excluded'].includes(entry.type)))continue;
    c.type=entry.type;c.confirmed=false;
    if(entry.type==='rating'){if(entry.scale){c.scale=[...entry.scale];c.positive=[...entry.positive];c.confirmed=entry.confirmed===true;}else if(!c.scale.length){c.scale=c.options.map(o=>String(o.value)).slice(0,20);c.positive=[];}}
    if(entry.type==='multiple')c.separator=entry.separator;
    applied++;
  }
  return applied;
}
// Other unconfirmed rating questions offering exactly the same answers as column i (any order).
function surveySameScale(i){
  const key=[...surveyColumns[i].scale].sort().join('\u241f');
  return surveyColumns.map((c,j)=>j).filter(j=>j!==i&&surveyNeedsConfirm(surveyColumns[j])&&[...surveyColumns[j].scale].sort().join('\u241f')===key);
}
function surveyOfferHtml(){
  if(!surveyOffer)return '';
  const from=surveyColumns[surveyOffer.from],names=surveyOffer.targets.map(j=>surveyColumns[j]);
  return `<div class="upload-notice survey-offer" role="status"><p><strong>${t('ws.same_scale_offer',{n:names.length,scale:esc(from.scale.join('、'))})}</strong></p><ul>${names.slice(0,12).map(c=>`<li>${esc(c.letter)} · ${esc(c.header.slice(0,60))}</li>`).join('')}${names.length>12?`<li>…</li>`:''}</ul><div class="actions"><button type="button" class="btn primary small" id="survey-apply-same">${t('ws.same_scale_apply',{n:names.length})}</button><button type="button" class="btn small" id="survey-skip-same">${t('ws.same_scale_skip')}</button></div></div>`;
}
function surveyNeedsConfirm(c){return c.type==='rating'&&!c.confirmed;}
function surveyTypeLabel(c){return t((surveyTypes.find(([v])=>v===c.type)||[])[1]||'label.text');}
function surveyDetail(c,i){
  const types=surveyTypes.filter(([v])=>!c.identity||['metadata','excluded'].includes(v));
  const samples=c.identity?`<p class="helper">${t('ws.values_hidden')}</p>`:['metadata','excluded'].includes(c.type)||!c.options.length?'':`<div class="survey-samples"><h4>${t('ws.answers')}</h4><ul>${c.options.slice(0,8).map(o=>`<li><span>${esc(String(o.value).slice(0,80))}</span><span class="muted">${o.count}</span></li>`).join('')}</ul></div>`;
  return `<div class="survey-detail-head"><span class="muted small">${t('ws.column')} ${esc(c.letter)} · ${t('ws.answered_distinct',{answered:c.answered,distinct:c.distinct})}</span><h3>${esc(c.header)}</h3></div><div class="survey-field"><span class="survey-label">${t('ws.type')}</span><div class="seg" role="radiogroup" aria-label="${t('ws.question_type_for',{letter:esc(c.letter)})}">${types.map(([v,key])=>`<button type="button" role="radio" aria-checked="${c.type===v}" class="${c.type===v?'on':''}" data-survey-settype="${i}:${v}">${t(key)}</button>`).join('')}</div><p class="helper">${t('ws.suggested',{reason:esc(c.reason)})}</p></div>${c.type==='rating'?`<div class="survey-field">${ratingEditor(c,i)}</div>`:''}${c.type==='multiple'?`<div class="survey-field">${separatorEditor(c,i)}</div>`:''}${samples}`;
}
function renderSurvey() {
  const sheet=surveyFile.sheets.find(s=>s.name===surveySheet);
  surveyIndex=Math.min(surveyIndex,Math.max(0,surveyColumns.length-1));
  const pending=surveyColumns.filter(surveyNeedsConfirm).length,ready=surveyColumns.length-pending;
  const list=surveyColumns.map((c,i)=>`<li><button type="button" class="survey-col ${i===surveyIndex?'on':''}" data-survey-pick="${i}" aria-current="${i===surveyIndex}"><span class="survey-letter">${esc(c.letter)}</span><span class="survey-q">${esc(c.header)}</span><span class="badge ${surveyNeedsConfirm(c)?'amber':['metadata','excluded'].includes(c.type)?'':'green'}">${surveyTypeLabel(c)}${surveyNeedsConfirm(c)?` · ${t('ws.to_confirm')}`:''}</span></button></li>`).join('');
  openModal(t('ws.questionnaire_setup'),`<div class="data-toolbar survey-toolbar"><button type="button" class="btn desk-back" data-action="close-modal">${icon('back')} ${t('ws.back_to_evidence')}</button><label for="survey-sheet">${t('ws.worksheet')}</label><select id="survey-sheet">${surveyFile.sheets.map(s=>`<option value="${esc(s.name)}" ${s.name===surveySheet?'selected':''}>${esc(s.name)}${s.imported?t('ws.imported_suffix'):''}</option>`).join('')}</select><span class="muted">${t('ws.header_row_responses',{row:sheet.header_row,n:sheet.responses})}</span><button type="button" class="btn small" data-work="raw-jump" data-id="${surveyFile.file_id}" data-sheet="${esc(sheet.name)}">${t('ws.open_workbook_view')}</button></div>${sheet.imported?`<p class="upload-notice">${t('ws.sheet_already_imported')}</p>`:''}${surveyReuseHtml(sheet)}${checklistHtml(sheet.checklist,surveyFile.file_id,true)}${sheet.blocking?`<p class="form-error">${t('ws.blocking_items',{n:sheet.blocking})}</p>`:''}<form id="survey-form" class="survey-form"><div class="survey-md"><ul class="survey-cols">${list}</ul><section class="survey-detail">${surveyOfferHtml()}${surveyColumns.length?surveyDetail(surveyColumns[surveyIndex],surveyIndex):''}</section></div><div class="survey-foot"><span class="muted">${t('ws.columns_ready',{ready,n:surveyColumns.length})} · ${t('ws.rows_excluded_by_review',{n:sheet.excluded_rows})}</span><p class="form-error" id="form-error" role="alert"></p><button class="btn" type="button" data-action="close-modal">${t('ws.later')}</button><button class="btn primary" type="submit" ${sheet.blocking?'disabled':''}>${t(sheet.imported?'ws.update_questionnaire':'ws.import_questionnaire')}</button></div></form>`);
  modal.classList.add('raw-dialog','survey-dialog');
  modal.querySelector('details.raw-checklist')?.addEventListener('toggle',e=>{rawChecklistOpen=e.target.open;});
  $('#survey-sheet').onchange=e=>{surveySheet=e.target.value;surveyIndex=0;surveyOffer=null;loadSurveySheet();renderSurvey();};
  modal.querySelectorAll('[data-survey-pick]').forEach(b=>b.onclick=()=>{surveyIndex=Number(b.dataset.surveyPick);renderSurvey();modal.querySelector('.survey-col.on')?.focus();});
  modal.querySelectorAll('[data-survey-settype]').forEach(b=>b.onclick=()=>{const [i,v]=b.dataset.surveySettype.split(':'),c=surveyColumns[Number(i)];c.type=v;if(v==='rating'&&!c.scale.length){c.scale=c.options.map(o=>String(o.value)).slice(0,20);c.positive=[];}c.confirmed=false;renderSurvey();});
  modal.querySelectorAll('[data-survey-move]').forEach(btn=>btn.onclick=()=>{const [i,j,d]=btn.dataset.surveyMove.split(':').map(Number),s=surveyColumns[i].scale;[s[j],s[j+d]]=[s[j+d],s[j]];surveyColumns[i].confirmed=false;renderSurvey();});
  modal.querySelectorAll('[data-survey-positive]').forEach(box=>box.onchange=()=>{const c=surveyColumns[box.dataset.surveyPositive];c.positive=box.checked?[...c.positive,box.value]:c.positive.filter(v=>v!==box.value);c.confirmed=false;renderSurvey();});
  modal.querySelectorAll('[data-survey-separator]').forEach(select=>select.onchange=()=>{surveyColumns[select.dataset.surveySeparator].separator=surveySeparators[Number(select.value)][0];});
  modal.querySelectorAll('[data-survey-confirm]').forEach(box=>box.onchange=()=>{const i=Number(box.dataset.surveyConfirm);surveyColumns[i].confirmed=box.checked;
    // Confirming one rating question offers the same order and positive answers to the others with the same answers.
    const targets=box.checked?surveySameScale(i):[];surveyOffer=targets.length?{from:i,targets}:null;renderSurvey();});
  $('#survey-reuse-apply')?.addEventListener('click',()=>{const n=applySurveyReuse(sheet);surveyReuseDone=true;const first=surveyColumns.findIndex(surveyNeedsConfirm);if(first>=0)surveyIndex=first;renderSurvey();toast(t('ws.survey_reuse_applied',{n}));});
  $('#survey-reuse-skip')?.addEventListener('click',()=>{surveyReuseDone=true;renderSurvey();});
  $('#survey-apply-same')?.addEventListener('click',()=>{const from=surveyColumns[surveyOffer.from];
    for(const j of surveyOffer.targets){const c=surveyColumns[j];c.scale=[...from.scale];c.positive=[...from.positive];c.confirmed=true;}
    toast(t('ws.same_scale_applied',{n:surveyOffer.targets.length}));surveyOffer=null;renderSurvey();});
  $('#survey-skip-same')?.addEventListener('click',()=>{surveyOffer=null;renderSurvey();});
  $('#survey-form').onsubmit=e=>{e.preventDefault();
    // A rating question still to confirm: open it, rather than only showing an error at the bottom.
    const unconfirmed=surveyColumns.findIndex(c=>c.type==='rating'&&!c.confirmed);
    if(unconfirmed>=0){surveyIndex=unconfirmed;renderSurvey();const box=modal.querySelector(`[data-survey-confirm="${unconfirmed}"]`);box?.closest('.rating-editor')?.scrollIntoView({block:'center'});box?.focus();const err=modal.querySelector('#form-error');if(err)err.textContent=t('ws.survey_confirm_rating_first',{header:surveyColumns[unconfirmed].header||''});return;}
    formSubmit(e.target,async()=>{activity=await api(`/files/${surveyFile.file_id}/survey`,'POST',{sheet_name:surveySheet,update:!!sheet.imported,settings_version:sheet.settings_version,columns:surveyColumns.map(c=>({column:c.column,type:c.type,...(c.type==='rating'?{scale:c.scale,positive:c.positive,confirmed:c.confirmed}:{}),...(c.type==='multiple'?{separator:c.separator}:{})}))});rawCache.clear();modal.close();renderWorkspace();toast(t(sheet.imported?'ws.questionnaire_updated':'ws.questionnaire_imported'));});};
}

document.addEventListener('click',async event=>{
  if(event.target.closest('[data-action="close-modal"]')&&returnFromOriginal()){
    event.preventDefault();event.stopImmediatePropagation();return;
  }
  const row=event.target.closest('[data-detail-record]');
  if(row&&!event.target.closest('button,a,input,select,textarea,label,summary,[contenteditable="true"]')){
    if(window.getSelection()?.toString().trim())return;
    event.stopImmediatePropagation();
    detailDrawer(activity.records.find(record=>record.id===row.dataset.detailRecord));
    return;
  }
  const workbookRow=event.target.closest('[data-workbook]');
  if(workbookRow&&!event.target.closest('button,a,input,select,textarea,label,summary')){
    if(window.getSelection()?.toString().trim())return;
    event.stopImmediatePropagation();toggleWorkbook(workbookRow.dataset.workbook);return;
  }
  const fileRow=event.target.closest('[data-evidence-file]');
  if(fileRow&&!event.target.closest('button,a,input,select,textarea,label,summary,[contenteditable="true"]')){
    if(window.getSelection()?.toString().trim())return;
    event.stopImmediatePropagation();
    if(fileRow.dataset.sheetName)worksheetDetail(activity.files.find(file=>file.id===fileRow.dataset.evidenceFile),fileRow.dataset.sheetName);else evidenceDetail(activity.files.find(file=>file.id===fileRow.dataset.evidenceFile));
    return;
  }
  const button=event.target.closest('[data-work],[data-action="confirm-selected"],[data-action="reopen-selected"]');if(!button||button.disabled)return;
  event.stopImmediatePropagation();event.preventDefault();
  const action=button.dataset.work||button.dataset.action,value=button.dataset.value,id=button.dataset.id;
  try {
    if(action==='confirm-selected'||action==='reopen-selected') {
      const confirm=action==='confirm-selected';
      const records=categoryRecords().filter(r=>selectedRecordIds.has(r.id)&&(confirm?r.review_status==='pending_review':r.review_status!=='pending_review'));
      if(!records.length)return;
      setButtonBusy(button,true);
      activity=await api(`/activities/${activity.id}/${confirm?'confirm':'reopen'}`,'POST',{record_ids:records.map(r=>r.id)});
      if(!confirm)for(const r of records){const title=dataGroup==='organization'?r.fields.organization_name||t('ws.organization_not_provided'):dataGroup==='activity'?recordActivity(r):currentCategory==='all'?label(r.category):groupTitle(r);expandedGroupKeys.add([activity.id,currentCategory,title].join(':::'));}
      selectedRecordIds.clear();renderWorkspace();toast(confirm?t('ws.n_records_confirmed',{n:records.length}):t('ws.n_records_returned',{n:records.length}));
    }
    if(action==='survey-view'){openSurveyView(value);return;}
    if(action==='survey-report'){location.hash=`activity/${activity.id}/report`;return;}
    if(action==='survey-confirm'){const ids=activity.records.filter(r=>surveyKey(r)===value&&r.review_status==='pending_review'&&surveyPart(r)!=='derived').map(r=>r.id);if(!ids.length)return;setButtonBusy(button,true);activity=await api(`/activities/${activity.id}/confirm`,'POST',{record_ids:ids});ids.forEach(id=>selectedRecordIds.delete(id));rememberExpandedGroups();renderWorkspace();toast(t('ws.survey_confirmed',{n:ids.length}));return;}
    if(action==='category'||action==='category-link'){if(action==='category-link')dataFocus=null;currentCategory=value;dataPage=0;selectedRecordIds.clear();if(action==='category-link')location.hash=`activity/${activity.id}/data`;else renderWorkspace();}
    if(action==='related-records'&&button.dataset.file){openRelatedRecords(button.dataset.file,button.dataset.sheet||'',button.dataset.target||'');return;}
    if(action==='focus-clear'){dataFocus=null;dataPage=0;renderWorkspace();return;}
    if(action==='review-import'||action==='related-records'){modal.close();dataFocus=null;currentCategory='all';dataQuery='';dataStatus='active';dataPage=0;selectedRecordIds.clear();location.hash=`activity/${activity.id}/data`;renderWorkspace();}
    if(action==='view'){dataView=value;renderWorkspace();}
    if(action==='page'){dataPage+=Number(value);selectedRecordIds.clear();renderWorkspace();}
    if(action==='queue'){
      if(value==='imports'||reviewQueue==='imports'){
        history.replaceState(null,'','#activity/'+activity.id+'/review'+(value==='imports'?'/imports':''));
      }
      reviewQueue=value;currentCategory='all';dataPage=0;dataQuery='';selectedRecordIds.clear();renderWorkspace();}
    if(action==='detail')detailDrawer(activity.records.find(r=>r.id===id));
    if(action==='keep-separate'){setButtonBusy(button,true);activity=await api(`/records/${id}/keep-separate`,'POST',{});renderWorkspace();detailDrawer(activity.records.find(r=>r.id===id));toast(t('ws.marked_separate'));}
    if(action==='detail-status'){setButtonBusy(button,true);activity=await api(`/records/${id}/${value}`,'POST',{});modal.close();renderWorkspace();toast(value==='confirm'?t('ws.record_confirmed'):t('ws.record_returned'));}
    if(action==='inline')inlineEdit(activity.records.find(r=>r.id===id),button.dataset.field);
    if(action==='columns')columnPicker();
    if(action==='batch-edit')batchEdit();
    if(action==='find-replace')findReplace();
    if(action==='quick-note')quickNote();
    if(action==='exclude'){const ids=categoryRecords().filter(r=>selectedRecordIds.has(r.id)).map(r=>r.id);setButtonBusy(button,true);activity=await api(`/activities/${activity.id}/exclude`,'POST',{record_ids:ids});selectedRecordIds.clear();renderWorkspace();toast(t('ws.records_excluded'));}
    if(action==='new-category')recordForm(null,$('#new-category').value);
    if(action==='link-evidence')linkEvidence(activity.records.find(r=>r.id===id));
    if(action==='evidence-detail')evidenceDetail(activity.files.find(f=>f.id===id));
    if(action==='describe')describeFile(activity.files.find(f=>f.id===id));
    if(action==='raw'){
      const recordId=modal.dataset.recordId;
      const previous=recordId?{id:recordId,kind:modal.dataset.recordView,field:modal.dataset.recordField,sourceField:button.dataset.field,
        value:document.getElementById('f-'+modal.dataset.recordField)?.value,scroll:modal.scrollTop}:null;
      setButtonBusy(button,true);
      await rawPreview(id,button.dataset.sheet,button.dataset.row,button.dataset.sourceRecord,button.dataset.field);
      rawReturnView=previous;setButtonBusy(button,false);
    }
    if(action==='sheet-mapping'){setButtonBusy(button,true);try{await sheetMapping(id,button.dataset.sheet||'');}finally{setButtonBusy(button,false);}}
    if(action==='workbook-toggle')toggleWorkbook(id);
    if(action==='file-more')showFileMore(activity.files.find(f=>f.id===id),button.dataset.sheet||'',button);
    if(action==='file-edit'||action==='worksheet-edit')await editEvidenceFile(activity.files.find(f=>f.id===id),button.dataset.sheet||'');
    if(action==='worksheet-detail')worksheetDetail(activity.files.find(f=>f.id===id),button.dataset.sheet);
    if(action==='worksheet-open'){await rawPreview(id,button.dataset.sheet);}
    if(action==='worksheet-remove'){await removeWorksheet(activity.files.find(f=>f.id===id),button.dataset.sheet);}
    if(action==='survey'){setButtonBusy(button,true);await surveySetup(id,button.dataset.sheet||'');setButtonBusy(button,false);}
    if(action==='raw-page'){rawPage+=Number(value);rawFocus=null;rawSelected.clear();renderRaw();}
    if(action==='raw-jump'){rawTarget=null;rawReturnView=null;const sheet=button.dataset.sheet,row=button.dataset.row?Number(button.dataset.row):null,column=button.dataset.column!=null&&button.dataset.column!==''?Number(button.dataset.column):null;if(!rawFile||rawFile.file_id!==id||!modal.classList.contains('raw-dialog')||!$('#raw-sheet'))await rawPreview(id,sheet,row,null,null,true);rawSheet=sheet;rawSelected.clear();rawFocus={row,column};rawPage=row?rawPageOf(row):0;renderRaw();}
    if(action==='raw-exclude'){setButtonBusy(button,true);await rawUpdate('rows',{sheet_name:rawSheet,row_numbers:[...rawSelected],action:'exclude',reason:$('#raw-reason').value,note:$('#raw-note').value});toast(t('ws.rows_excluded'));}
    if(action==='raw-restore'){setButtonBusy(button,true);await rawUpdate('rows',{sheet_name:rawSheet,row_numbers:[Number(value)],action:'restore'});toast(t('ws.row_restored'));}
    if(action==='raw-resolve'){if(button.dataset.confirm&&!confirm(button.dataset.confirm))return;setButtonBusy(button,true);if(!rawFile||rawFile.file_id!==id)rawFile=await api(`/files/${id}/preview`);const target=button.dataset.sheet;rawFile=await api(`/files/${id}/resolutions`,'POST',{sheet_name:target,key:button.dataset.key,value:value==='1',...(button.dataset.resolution?{resolution:button.dataset.resolution}:{})});rawCache.set(id,rawFile);if($('#raw-sheet'))renderRaw();else await surveySetup(id,surveySheet);}
    if(action==='raw-column'){setButtonBusy(button,true);rawFile=await api(`/files/${id}/columns`,'POST',{sheet_name:button.dataset.sheet,column:Number(button.dataset.column),setting:button.dataset.setting,value:value==='1'});rawCache.set(id,rawFile);if($('#raw-sheet'))renderRaw();else await surveySetup(id,surveySheet);}
    if(action==='mapping')mappingForm();
    if(action==='project-new')projectForm();
    if(action==='project-edit')projectForm(currentProject);
    if(action==='project-delete'){setButtonBusy(button,true);await api(`/projects/${currentProject.id}/delete`,'POST',{});modal.close();location.hash='projects';toast(t('ws.project_deleted'));}
    if(action==='project-new-activity')await activityForm(false,currentProject.id);
    if(action==='field-add')$('#project-field-rows').insertAdjacentHTML('beforeend',projectFieldRow());
    if(action==='field-remove')button.closest('tr').remove();
    if(action==='field-move'){const row=button.closest('tr'),other=value==='-1'?row.previousElementSibling:row.nextElementSibling;if(other)value==='-1'?other.before(row):other.after(row);}
    if(action==='print'){if(!await reviewExport())return;const frame=$('.report-frame');frame.contentWindow.focus();frame.contentWindow.print();}
  }catch(error){toast(error.message);if(button.isConnected)setButtonBusy(button,false);}
},true);
document.addEventListener('keydown',event=>{
  if(event.target.matches('[data-detail-record]')&&['Enter',' '].includes(event.key)){
    event.preventDefault();
    detailDrawer(activity.records.find(record=>record.id===event.target.dataset.detailRecord));
  }
  if(event.target.matches('[data-evidence-file]')&&['Enter',' '].includes(event.key)){
    event.preventDefault();
    if(event.target.dataset.sheetName)worksheetDetail(activity.files.find(file=>file.id===event.target.dataset.evidenceFile),event.target.dataset.sheetName);else evidenceDetail(activity.files.find(file=>file.id===event.target.dataset.evidenceFile));
  }
});
// The Impact extension starts routing after installing its presentation hooks.

// Independent widths for navigation, the detail dialog and citation panel.
function panelGrip(name){
  return `<span class="panel-grip grip-${name}" data-grip="${name}" tabindex="0" role="separator" aria-orientation="vertical" aria-label="${esc(t('panel.resize'))}" title="${esc(t('panel.resize'))}"></span>`;
}
(()=>{
  $('#sidebar').insertAdjacentHTML('beforeend',panelGrip('nav'));
  modal.insertAdjacentHTML('afterbegin',panelGrip('drawer'));
  const panels={nav:'.sidebar',drawer:'#modal',evidence:'#impact-cited'};
  const storage=name=>'fieldnote-width-'+name;
  const root=document.documentElement;
  function set(name,width){
    const prop='--panel-'+name;
    if(width)root.style.setProperty(prop,width+'px');else root.style.removeProperty(prop);
    try{if(width)localStorage.setItem(storage(name),String(width));else localStorage.removeItem(storage(name));}catch{}
  }
  for(const name in panels){
    try{const saved=Number(localStorage.getItem(storage(name)));if(saved>0)set(name,saved);}catch{}
  }
  function resize(grip,value){
    const name=grip.dataset.grip;
    const [min,max]=name==='nav'?[172,Math.min(380,innerWidth*.33)]:name==='drawer'?[360,innerWidth-16]:[260,$('.impact-editor').clientWidth*.55];
    const width=Math.round(Math.max(min,Math.min(max,value)));
    set(name,width);
    for(const [key,n] of Object.entries({min,max,now:width}))grip.setAttribute('aria-value'+key,Math.round(n));
  }
  document.addEventListener('pointerdown',e=>{
    const grip=e.target.closest('[data-grip]');if(!grip||e.button!==0)return;
    const name=grip.dataset.grip,start=e.clientX,width=$(panels[name]).getBoundingClientRect().width;
    grip.setPointerCapture(e.pointerId);
    root.classList.add('panel-sizing');
    grip.onpointermove=ev=>resize(grip,width+(ev.clientX-start)*(name==='nav'?1:-1));
    grip.onlostpointercapture=()=>{root.classList.remove('panel-sizing');grip.onpointermove=null;};
  });
  document.addEventListener('keydown',e=>{
    const name=e.target.dataset.grip;if(!name||!['ArrowLeft','ArrowRight'].includes(e.key))return;
    e.preventDefault();
    resize(e.target,$(panels[name]).offsetWidth+((e.key==='ArrowRight')===(name==='nav')?16:-16));
  });
  document.addEventListener('dblclick',e=>{if(e.target.dataset.grip)set(e.target.dataset.grip,0);});
})();
