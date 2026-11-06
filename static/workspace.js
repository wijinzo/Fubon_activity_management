'use strict';
// Workspace presentation layer. Existing extraction and record APIs remain usable.
Object.assign(LABELS, {organization_name:'Organization / school', reporting_period:'Reporting period',
  content_description:'Description / transcript', excluded:'Excluded', no_records:'No records extracted', saved:'Saved',
  needs_setup:'Questionnaire setup needed', name:'Project name', description:'Description'});
const workspaceTabs = ['overview','data','evidence','review','report'];
let workspacePage = 'overview', workspaceActivityId = null;
let dataQuery = '', dataStatus = 'active', dataSort = 'source', dataView = 'table', dataGroup = 'default', dataPage = 0;
let reviewQueue = 'pending', evidenceQuery = '', listStatus = 'all', listProject = 'all', currentProject = null;
let overviewScope = 'all';
const pageSize = 50, customColumns = {}, rawCache = new Map();
const groupPendingState = new Map();
let rawFile = null, rawSheet = '', rawPage = 0;
let rawTarget = null;
let rawReturnView = null;
const lastViewedRecords = new Map();
const rawSelected = new Set();
const fmt = value => present(value) ? (typeof value==='number' ? value.toLocaleString('en-US',{maximumFractionDigits:2}) : esc(value)) : '<span class="null-value">null</span>';
const nativeOpenModal = openModal;
openModal = (title,content) => {
  modal.classList.remove('detail-drawer','raw-dialog');
  delete modal.dataset.recordId;delete modal.dataset.recordView;delete modal.dataset.recordField;
  nativeOpenModal(title,content);
  modal.scrollTop=0;
};
const nativeBadge = badge;
badge = status => ({excluded:'<span class="badge outline">Excluded</span>',saved:'<span class="badge green">Saved</span>',no_records:'<span class="badge amber">No records extracted</span>',needs_setup:'<span class="badge amber">Questionnaire setup needed</span>'}[status] || nativeBadge(status));

activityForm = async function(edit=false,projectId='') {
  const a=edit?activity:{project_id:projectId}, projectList=await api('/projects');
  // Legacy activities keep their free-text project label until assigned to a project.
  const legacy=edit&&!a.project_id?a.project_name:'';
  const projectSelect=`<div class="form-field"><label for="f-project_id">Project</label><select id="f-project_id" name="project_id"><option value="">No project</option>${projectList.map(p=>`<option value="${p.id}" ${p.id===a.project_id?'selected':''}>${esc(p.name)}</option>`).join('')}</select>${legacy?`<p class="helper">Previous project label: ${esc(legacy)}</p>`:''}<input type="hidden" name="project_name" value="${esc(legacy)}"></div>`;
  openModal(edit?'Activity details':'New activity',`<form id="activity-form">${field('activity_name',a.activity_name,'text',true)}<div class="form-grid">${projectSelect}${field('organization_name',a.organization_name)}${field('reporting_period',a.reporting_period)}${field('activity_date',a.activity_date,'date')}</div>${field('notes',a.notes,'long')}${actionsFooter(edit?'Save changes':'Create activity')}</form>`);
  $('#activity-form').onsubmit=e=>{e.preventDefault();formSubmit(e.target,async fd=>{activity=await api(edit?`/activities/${a.id}`:'/activities',edit?'PATCH':'POST',Object.fromEntries(fd));modal.close();if(edit)renderWorkspace();else location.hash=`activity/${activity.id}/overview`;toast('Activity saved.');});};
};

renderList = function() {
  $('#breadcrumb').textContent='Activities';
  const pending=activities.reduce((sum,a)=>sum+a.pending_count,0);
  main.innerHTML=`<div class="page-heading"><div><span class="eyebrow">Workspace</span><h1>Activities</h1><p>${activities.length} activities · ${pending} records pending review</p></div><button class="btn primary" data-action="new">${icon('plus')} New activity</button></div><section class="panel"><div class="data-toolbar"><div class="search">${icon('search')}<input id="activity-search" type="search" aria-label="Search activities" placeholder="Search activity, project or organization"></div><select id="list-status" aria-label="Filter activity status"><option value="all">All statuses</option><option value="draft">Draft</option><option value="review">In review</option><option value="ready">Reviewed</option></select><select id="list-project" aria-label="Filter by project"><option value="all">All projects</option><option value="">No project</option>${unique(activities.map(a=>a.project?.id)).map(id=>`<option value="${id}">${esc(activities.find(a=>a.project?.id===id).project.name)}</option>`).join('')}</select><button class="btn text" data-action="demo">Open sample</button></div><div id="activity-list"></div></section>`;
  $('#list-status').value=listStatus;
  $('#list-project').value=listProject;if($('#list-project').value!==listProject){listProject='all';$('#list-project').value='all';}
  $('#activity-search').oninput=e=>listRows(e.target.value);
  $('#list-status').onchange=e=>{listStatus=e.target.value;listRows($('#activity-search').value);};
  $('#list-project').onchange=e=>{listProject=e.target.value;listRows($('#activity-search').value);};
  listRows('');
};
listRows = function(query) {
  const rows=activities.filter(a=>[a.activity_name,a.project_name,a.organization_name,a.reporting_period].join(' ').toLowerCase().includes(query.toLowerCase())).filter(a=>listStatus==='all'||(listStatus==='draft'?!a.record_count:listStatus==='review'?a.pending_count>0:a.record_count>0&&!a.pending_count)).filter(a=>listProject==='all'||(a.project?.id||'')===listProject);
  $('#activity-list').innerHTML=rows.length?activityTable(rows):empty('No activities found','Create an activity or change your filters.');
};
function activityTable(rows) {
  return `<div class="table-scroll"><table class="dense-table"><thead><tr><th>Activity / project</th><th>Organization</th><th>Period</th><th>Files</th><th>Records</th><th>Review</th><th>Updated</th></tr></thead><tbody>${rows.map(a=>`<tr class="activity-row" data-activity-id="${a.id}" tabindex="0" role="link" aria-label="Open ${esc(a.activity_name)}"><td><strong>${esc(a.activity_name)}</strong>${a.is_demo?'<span class="badge outline">Sample</span>':''}<span class="subtext">${esc(a.project_name||'Not provided')}</span></td><td>${fmt(a.organization_name)}</td><td>${fmt(a.reporting_period||a.activity_date)}</td><td>${a.file_count}</td><td>${a.record_count}</td><td>${a.pending_count?`<span class="badge amber">${a.pending_count} pending</span>`:a.record_count?'<span class="badge green">Reviewed</span>':'<span class="badge outline">Draft</span>'}</td><td>${esc(new Date(a.updated_at).toLocaleDateString('en-GB'))}</td></tr>`).join('')}</tbody></table></div>`;
}
function empty(title,text='') { return `<div class="empty-state"><div class="empty-symbol">${icon('folder')}</div><h3>${esc(title)}</h3>${text?`<p>${esc(text)}</p>`:''}</div>`; }
function metricCard(name,value,note='') {return `<div class="metric-card"><span>${esc(name)}</span><strong>${fmt(value)}</strong>${note?`<small>${esc(note)}</small>`:''}</div>`;}
function scopeRecords() {return activity.records.filter(r=>r.review_status!=='excluded');}
function queueMatches(record) {
  if(record.review_status==='excluded')return false;
  if(reviewQueue==='pending')return record.review_status==='pending_review';
  if(reviewQueue==='all')return record.review_status==='pending_review'||record.issues?.length;
  return record.issues?.some(issue=>issue.kind===reviewQueue);
}
function filteredRecords() {
  let records=activity.records.filter(r=>workspacePage==='review'?queueMatches(r):(currentCategory==='all'||r.category===currentCategory));
  if(workspacePage!=='review')records=records.filter(r=>dataStatus==='all'||(dataStatus==='active'?r.review_status!=='excluded':r.review_status===dataStatus));
  records=records.filter(r=>[r.title,r.category,...Object.values(r.fields),...Object.values(r.source)].join(' ').toLowerCase().includes(dataQuery.toLowerCase()));
  if(dataSort==='title')records.sort((a,b)=>a.title.localeCompare(b.title));
  if(dataSort==='organization')records.sort((a,b)=>String(a.fields.organization_name||'').localeCompare(String(b.fields.organization_name||'')));
  if(dataSort==='updated')records.sort((a,b)=>b.updated_at.localeCompare(a.updated_at));
  return records;
}
categoryRecords = () => filteredRecords().slice(dataPage*pageSize,(dataPage+1)*pageSize);
function tableColumns() {
  if(customColumns[currentCategory])return customColumns[currentCategory];
  const shared=(activity.custom_fields||[]).filter(f=>f.category===currentCategory).map(f=>f.key);
  return [...(({stakeholders:['participant_group','organization_name','personnel_role'],inputs:['personnel_type','personnel_count','working_hours','total_person_hours','resource_item','resource_quantity'],outputs:['participant_group','organization_name','participant_count','activity_duration_hours'],impact:['evaluation_method','quantitative_results','evidence_reference'],observations:['content_description'],all:['organization_name','participant_group']})[currentCategory]||[]),...shared];
}
function recordRow(record,columns) {
  const problems=record.issues?.length||0;
  return `<tr data-detail-record="${record.id}" tabindex="0" aria-label="Open details for ${esc(record.title)}"><td class="select-cell"><input type="checkbox" data-select-record data-id="${record.id}" aria-label="Select ${esc(record.title)}" ${selectedRecordIds.has(record.id)?'checked':''}></td><td class="record-name"><button class="cell-link" data-work="detail" data-id="${record.id}">${esc(record.title)}</button><span class="subtext">${esc(record.source.activity_name||label(record.category))}${problems?` · <button class="issue-link" data-work="detail" data-id="${record.id}">${problems} review hint${problems===1?'':'s'}</button>`:''}</span></td>${columns.map(key=>`<td><button class="cell-edit" data-work="inline" data-id="${record.id}" data-field="${key}" aria-label="Edit ${esc(label(key))} for ${esc(record.title)}">${fmt(displayValue(key,record.fields[key]))}</button></td>`).join('')}<td>${badge(record.review_status)}</td><td class="source-cell"><button class="source-link" data-work="detail" data-id="${record.id}">${esc(record.source.label||'Manual entry')}</button><small>${record.evidence_ids.length} linked evidence</small></td><td><button class="btn icon-btn" data-work="detail" data-id="${record.id}" aria-label="Open ${esc(record.title)}">${icon('arrow')}</button></td></tr>`;
}
function recordsTable(records) {
  const columns=tableColumns();
  return `<div class="table-scroll"><table class="dense-table data-table"><thead><tr><th class="select-cell">Select</th><th>Record</th>${columns.map(key=>`<th>${esc(label(key))}</th>`).join('')}<th>Status</th><th>Source / evidence</th><th><span class="sr-only">Details</span></th></tr></thead><tbody>${records.map(r=>recordRow(r,columns)).join('')}</tbody></table></div>`;
}
function groupedRecords(records) {
  const groups=new Map();
  for(const r of records) {
    const key=dataGroup==='organization'?r.fields.organization_name||'Organization not provided':dataGroup==='activity'?recordActivity(r):currentCategory==='all'?label(r.category):groupTitle(r);
    if(!groups.has(key))groups.set(key,[]);groups.get(key).push(r);
  }
  return [...groups].map(([title,rows])=>{
    const key=[activity.id,currentCategory,title].join(':::');
    const pending=rows.filter(r=>r.review_status!=='confirmed').length;
    if(groupPendingState.get(key)>0&&!pending)expandedGroupKeys.delete(key);
    groupPendingState.set(key,pending);
    if(groupsToOpen.delete(key))expandedGroupKeys.add(key);
    return `<details class="record-group" data-group-key="${esc(key)}" ${expandedGroupKeys.has(key)?'open':''}><summary><span><strong>${esc(title)}</strong><small>${esc(groupDescription(rows[0].category,rows))}</small></span><span class="group-meta">${rows.length} records · ${pending?`${pending} pending`:'Confirmed'}</span></summary>${recordsTable(rows)}</details>`;
  }).join('');
}
function bulkToolbar() {
  return `<div class="batch-toolbar"><label class="select-all"><input type="checkbox" data-select-all aria-label="Select all visible records"> Select page</label><span class="selection-count" aria-live="polite">0 selected</span><button class="btn small soft" data-action="confirm-selected" disabled>${icon('check')} Confirm</button><button class="btn small" data-action="reopen-selected" disabled>${icon('review')} Return to review</button><button class="btn small" data-work="batch-edit" disabled>Edit selected</button><button class="btn small" data-work="exclude" disabled>Exclude</button><button class="btn small danger-text" data-action="delete-selected" disabled>${icon('trash')} Delete</button></div>`;
}
function dataBody() {
  const all=filteredRecords();
  dataPage=Math.min(dataPage,Math.max(0,Math.ceil(all.length/pageSize)-1));
  const page=categoryRecords();
  return `<div class="data-toolbar"><div class="search">${icon('search')}<input id="record-query" type="search" aria-label="Search records" placeholder="Search records, values or sources" value="${esc(dataQuery)}"></div>${workspacePage!=='review'?`<select id="data-status" aria-label="Review status">${[['active','Active records'],['all','All statuses'],['pending_review','Pending review'],['confirmed','Confirmed'],['excluded','Excluded']].map(([value,text])=>`<option value="${value}" ${dataStatus===value?'selected':''}>${text}</option>`).join('')}</select>`:''}<select id="data-sort" aria-label="Sort records">${[['source','Source order'],['title','Record name'],['organization','Organization'],['updated','Recently updated']].map(([value,text])=>`<option value="${value}" ${dataSort===value?'selected':''}>${text}</option>`).join('')}</select><button class="btn small" data-work="columns">Columns</button><div class="view-switch" aria-label="Data view"><button class="${dataView==='table'?'active':''}" data-work="view" data-value="table" aria-pressed="${dataView==='table'}">Table</button><button class="${dataView==='grouped'?'active':''}" data-work="view" data-value="grouped" aria-pressed="${dataView==='grouped'}">Grouped</button></div></div>${dataView==='grouped'?`<div class="group-controls"><label for="data-group">Group by</label><select id="data-group"><option value="default">Category default</option><option value="organization">Organization / school</option><option value="activity">Source activity</option></select></div>`:''}${bulkToolbar()}<div class="table-content">${page.length?(dataView==='table'?recordsTable(page):groupedRecords(page)):empty('No matching records',workspacePage==='review'?'Nothing in this review queue.':'Upload a file, add a record or change your filters.')}</div><div class="pagination"><span>${all.length?dataPage*pageSize+1:0}–${Math.min((dataPage+1)*pageSize,all.length)} of ${all.length} records</span><div class="actions"><button class="btn small" data-work="page" data-value="-1" ${dataPage?'':'disabled'}>Previous</button><span>Page ${dataPage+1} of ${Math.max(1,Math.ceil(all.length/pageSize))}</span><button class="btn small" data-work="page" data-value="1" ${(dataPage+1)*pageSize<all.length?'':'disabled'}>Next</button></div></div>`;
}
function overviewPanel() {
  const s=activity.summary, active=scopeRecords(), confirmed=active.filter(r=>r.review_status==='confirmed');
  const selected=overviewScope==='all'?active:confirmed;
  const categories=Object.entries(s.categories);
  const all=overviewScope==='all', scopeLabel=all?'All active records · includes pending review':'Confirmed records only';
  return `
    <div class="scope-toolbar"><span>${scopeLabel}</span><label for="overview-scope">Summary scope</label><select id="overview-scope"><option value="all" ${all?'selected':''}>All active records</option><option value="confirmed" ${all?'':'selected'}>Confirmed only</option></select></div>
    <div class="metrics">
      ${metricCard('Participant attendances',all?s.recorded_participant_attendances:s.participant_attendances,scopeLabel)}
      ${metricCard('Personnel hours',all?s.recorded_personnel_hours:s.personnel_hours,'Person-hours · '+(all?'all active':'confirmed only'))}
      ${metricCard('Organizations',all?s.recorded_organization_count:s.organization_count,all?'Across active records':'Across confirmed records')}
      ${metricCard('Supporting files',activity.files.length,'Original files retained')}
    </div>
    <div class="overview-grid">
      <section class="panel overview-section"><div class="section-head"><h2>Data by category</h2><a class="text-link" href="#activity/${activity.id}/data">Open data ${icon('arrow')}</a></div>
        <table class="dense-table"><thead><tr><th>Category</th><th>Total</th><th>Confirmed</th><th>Progress</th></tr></thead><tbody>${categories.map(([c,v])=>`<tr><td><button class="cell-link" data-work="category-link" data-value="${c}">${label(c)}</button></td><td>${v.total}</td><td>${v.confirmed}</td><td><progress value="${v.confirmed}" max="${v.total||1}" aria-label="${label(c)} confirmation"></progress></td></tr>`).join('')}</tbody></table>
        ${!s.categories.impact.confirmed?'<p class="section-note">No confirmed impact data provided.</p>':''}
      </section>
      <section class="panel overview-section"><div class="section-head"><h2>Review progress</h2><a class="text-link" href="#activity/${activity.id}/review">Review ${icon('arrow')}</a></div>
        <div class="progress-number">${active.length?Math.round(100*confirmed.length/active.length):0}<small>% confirmed</small></div><progress value="${confirmed.length}" max="${active.length||1}" aria-label="Review completion"></progress>
        <div class="review-stats"><span><strong>${s.pending_count}</strong> pending</span><span><strong>${s.attention_count}</strong> with review hints</span><span><strong>${s.excluded_count}</strong> excluded</span></div>
        <div class="coverage"><strong>${s.field_coverage===null?'Not available':s.field_coverage+'%'} field coverage</strong><p>Suggested fields populated. These are provisional review hints, not client-required completeness.</p></div>
      </section>
      <section class="panel overview-section"><h2>Participant attendances by organization</h2>${barChart(selected.filter(r=>r.category==='outputs'),'organization_name','participant_count')}</section>
      <section class="panel overview-section"><h2>Personnel hours by type</h2>${barChart(selected.filter(r=>r.category==='inputs'),'personnel_type','total_person_hours')}</section>
    </div>
    <section class="panel overview-section"><div class="section-head"><h2>Activity information</h2><button class="btn small" data-action="edit-activity">${icon('edit')} Edit</button></div><dl class="info-grid">${[['Project',activity.project_name],['Organization',activity.organization_name],['Reporting period',activity.reporting_period||activity.activity_date],['Description',activity.notes]].map(([key,value])=>`<div><dt>${key}</dt><dd>${fmt(value)}</dd></div>`).join('')}</dl></section>`;
}
function barChart(records,groupKey,valueKey) {
  const groups=new Map();
  for(const record of records) {
    const value=record.fields[valueKey];if(typeof value!=='number')continue;
    const key=displayValue(groupKey,record.fields[groupKey])||'Not provided';groups.set(key,(groups.get(key)||0)+value);
  }
  const sorted=[...groups].sort((a,b)=>b[1]-a[1]).slice(0,8), max=Math.max(...sorted.map(([,v])=>v),1);
  return sorted.length?`<div class="bar-chart">${sorted.map(([key,value])=>`<div class="bar-row"><span>${esc(key)}</span><div class="bar-track"><div style="width:${100*value/max}%"></div></div><strong>${fmt(value)}</strong></div>`).join('')}</div><p class="section-note">${overviewScope==='all'?'All active records':'Confirmed records only'} · ${label(valueKey)}${groups.size>8?' · Top 8 groups':''}</p>`:'<p class="chart-empty">No numeric data in the selected scope.</p>';
}
function reviewPanel() {
  const queues=[['pending','Pending review'],['missing','Missing fields'],['duplicate','Possible duplicates'],['conflict','Conflicting values'],['ai','Media extractions'],['inferred','Inferred values'],['suggestion','Suggestions'],['evidence','Missing evidence']];
  return `<div class="review-layout"><aside class="panel queue-list"><h2>Review queues</h2>${queues.map(([key,title])=>{const count=scopeRecords().filter(r=>key==='pending'?r.review_status==='pending_review':r.issues?.some(i=>i.kind===key)).length;return `<button class="queue ${reviewQueue===key?'active':''}" data-work="queue" data-value="${key}" aria-pressed="${reviewQueue===key}"><span>${title}</span><span>${count}</span></button>`;}).join('')}<div class="queue-divider"></div><a class="queue" href="#activity/${activity.id}/evidence"><span>Import / processing issues</span><span>${activity.files.filter(f=>['error','no_records','awaiting_adapter','needs_setup'].includes(f.status)||f.warning).length}</span></a></aside><section class="panel"><div class="section-head review-title"><h2>${queues.find(([key])=>key===reviewQueue)?.[1]||'Review'}</h2><span class="muted">Hints require human judgment</span></div>${dataBody()}</section></div>`;
}
function evidencePanel() {
  const files=activity.files.filter(f=>f.name.toLowerCase().includes(evidenceQuery.toLowerCase()));
  return `<section class="panel"><div class="data-toolbar"><div class="search">${icon('search')}<input id="evidence-query" type="search" placeholder="Search files" aria-label="Search evidence files" value="${esc(evidenceQuery)}"></div><button class="btn" data-action="upload-excel">${icon('file')} Upload Excel</button><button class="btn primary" data-action="upload-media">${icon('upload')} Upload evidence</button></div><div class="table-scroll"><table class="dense-table"><thead><tr><th>File</th><th>Status</th><th>Records</th><th>Uploaded</th><th>Actions</th></tr></thead><tbody>${files.map(f=>{const rows=activity.records.filter(r=>r.source.file_id===f.id||r.evidence_ids.includes(f.id));return `<tr data-evidence-file="${f.id}" tabindex="0" aria-label="Open details for ${esc(f.name)}"><td><div class="file-title">${icon(f.kind==='excel'?'file':f.kind==='media'?'image':'folder')}<div><strong>${esc(f.name)}</strong><span class="subtext">${esc(f.kind)} · ${(f.size/1024).toFixed(1)} KB</span></div></div>${f.warning?`<details class="file-details"><summary>Processing details</summary><p>${esc(f.warning)}</p></details>`:''}</td><td>${badge(f.status)}</td><td>${rows.length}</td><td>${esc(new Date(f.created_at).toLocaleDateString('en-GB'))}</td><td><div class="actions">${f.name.toLowerCase().endsWith('.xlsx')?`<button class="btn small ${f.status==='needs_setup'?'primary':''}" data-work="survey" data-id="${f.id}">Questionnaire setup</button><button class="btn small" data-work="raw" data-id="${f.id}">Raw data / mapping</button>`:''}<button class="btn small" data-work="evidence-detail" data-id="${f.id}">Open</button><a class="btn small" href="/api/files/${f.id}" aria-label="Download ${esc(f.name)}">${icon('download')}</a></div></td></tr>`;}).join('')}</tbody></table></div>${files.length?'':empty('No source files','Upload an Excel workbook or supporting evidence.')}</section>`;
}
function reportPanel() {
  return `<div class="report-tools"><span class="muted">${activity.summary.confirmed_count} confirmed report records · ${activity.summary.pending_count} pending</span><div class="actions"><a class="btn" href="/api/activities/${activity.id}/export">${icon('download')} JSON</a><button class="btn" data-work="print">Print / Save PDF</button><a class="btn primary" href="/api/activities/${activity.id}/report?download=1">${icon('download')} Download HTML</a></div></div><iframe class="report-frame" title="Confirmed activity report" src="/api/activities/${activity.id}/report" sandbox="allow-same-origin allow-modals"></iframe>`;
}
renderWorkspace = function() {
  rememberExpandedGroups();
  const scroll=window.scrollY;
  if(workspaceActivityId!==activity.id) {
    workspaceActivityId=activity.id;selectedRecordIds.clear();dataQuery='';dataStatus='active';dataPage=0;currentCategory='all';rawCache.clear();
  }
  const requested=location.hash.split('/')[2];
  workspacePage=workspaceTabs.includes(requested)?requested:'overview';
  const valid=new Set(activity.records.map(r=>r.id));for(const id of selectedRecordIds)if(!valid.has(id))selectedRecordIds.delete(id);
  const s=activity.summary;
  $('#breadcrumb').textContent=`Activities / ${activity.activity_name} / ${label(workspacePage)}`;
  main.innerHTML=`<a class="back-link" href="#activities">${icon('back')} Activities</a><div class="page-heading workspace-heading"><div><div class="title-line"><h1>${esc(activity.activity_name)}</h1>${activity.is_demo?'<span class="badge outline">Sample data</span>':''}<span class="badge ${s.pending_count?'amber':'green'}">${!s.record_count?'Draft':s.pending_count?'In review':'Reviewed'}</span></div><p>${activity.project?`<a class="text-link" href="#project/${activity.project.id}">${esc(activity.project.name)}</a>`:esc(activity.project_name||'Project not provided')} · ${esc(activity.reporting_period||activity.activity_date||'Period not provided')}</p></div><div class="actions"><button class="btn" data-action="edit-activity">${icon('edit')} Edit</button><button class="btn primary" data-action="upload-excel">${icon('upload')} Import Excel</button></div></div><nav class="workspace-nav" aria-label="Activity workspace">${workspaceTabs.map(tab=>`<a class="${workspacePage===tab?'selected':''}" href="#activity/${activity.id}/${tab}" ${workspacePage===tab?'aria-current="page"':''}>${label(tab)}${tab==='review'&&s.pending_count?`<span class="count">${s.pending_count}</span>`:''}</a>`).join('')}</nav><div id="workspace-content">${workspacePage==='overview'?overviewPanel():workspacePage==='evidence'?evidencePanel():workspacePage==='review'?reviewPanel():workspacePage==='report'?reportPanel():`<section class="panel"><div class="category-tabs" role="tablist" aria-label="Data categories">${['all','stakeholders','inputs','outputs','impact','observations'].map(c=>`<button id="tab-${c}" role="tab" aria-selected="${currentCategory===c}" class="${currentCategory===c?'selected':''}" data-work="category" data-value="${c}">${c==='all'?'All records':label(c)} <span class="count">${activity.records.filter(r=>(c==='all'||r.category===c)&&r.review_status!=='excluded').length}</span></button>`).join('')}<button class="btn small" data-action="add-record">${icon('plus')} Add record</button></div>${dataBody()}</section>`}</div>`;
  bindWorkspaceControls();syncSelectionControls();markViewedRecord();window.scrollTo(0,scroll);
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
  const focus=document.activeElement?.id, start=document.activeElement?.selectionStart;
  rememberExpandedGroups();renderWorkspace();
  const input=focus?document.getElementById(focus):null;if(input){input.focus();if(typeof start==='number')input.setSelectionRange?.(start,start);}
}
function bindWorkspaceControls() {
  if($('#overview-scope'))$('#overview-scope').onchange=e=>{overviewScope=e.target.value;renderWorkspace();};
  const query=$('#record-query');if(query)query.oninput=e=>{dataQuery=e.target.value;dataPage=0;selectedRecordIds.clear();refreshData();};
  for(const [id,setter] of [['data-status',v=>dataStatus=v],['data-sort',v=>dataSort=v],['data-group',v=>dataGroup=v]]) {
    const select=document.getElementById(id);if(select)select.onchange=e=>{setter(e.target.value);dataPage=0;selectedRecordIds.clear();refreshData();};
  }
  if($('#data-group'))$('#data-group').value=dataGroup;
  if($('#evidence-query'))$('#evidence-query').oninput=e=>{evidenceQuery=e.target.value;refreshData();};
  main.querySelectorAll('details.record-group').forEach(group=>group.addEventListener('toggle',()=>{group.open?expandedGroupKeys.add(group.dataset.groupKey):expandedGroupKeys.delete(group.dataset.groupKey);}));
  const tabs=main.querySelector('.category-tabs');if(tabs)tabs.onkeydown=event=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;const categories=['all',...Object.keys(definitions)];let index=categories.indexOf(currentCategory);index=event.key==='Home'?0:event.key==='End'?categories.length-1:(index+(event.key==='ArrowRight'?1:categories.length-1))%categories.length;event.preventDefault();currentCategory=categories[index];selectedRecordIds.clear();dataPage=0;renderWorkspace();$('#tab-'+currentCategory).focus();};
}

function detailDrawer(record) {
  lastViewedRecords.set(activity.id,record.id);
  markViewedRecord();
  const fields=[...new Set([...Object.keys(categoryFields(record.category)),...Object.keys(record.fields)])];
  const source=record.source, file=activity.files.find(f=>f.id===source.file_id), f=record.fields;
  const calculation=record.category==='inputs'&&typeof f.personnel_count==='number'&&typeof f.working_hours==='number'?`<section class="drawer-section"><h3>Calculation</h3><p class="calculation">${fmt(f.personnel_count)} people × ${fmt(f.working_hours)} hours = <strong>${fmt(f.personnel_count*f.working_hours)} person-hours</strong></p><p class="muted">Recorded total: ${fmt(f.total_person_hours)} person-hours</p></section>`:'';
  openModal(record.title,`<div class="drawer-status">${badge(record.review_status)}<span>${label(record.category)}</span></div><div class="drawer-actions"><button class="btn small" data-action="edit-record" data-id="${record.id}">${icon('edit')} Edit</button><button class="btn small ${record.review_status==='confirmed'?'':'soft'}" data-work="detail-status" data-id="${record.id}" data-value="${record.review_status==='confirmed'?'reopen':'confirm'}">${record.review_status==='confirmed'?'Return to review':'Confirm'}</button><button class="btn small danger-text" data-action="delete-record" data-id="${record.id}">${icon('trash')} Delete</button></div>${record.issues.length?`<section class="drawer-section"><h3>Review hints</h3><ul class="hint-list">${record.issues.map(i=>`<li>${esc(i.kind==='missing'?`Not provided: ${label(i.field)}`:i.message)}</li>`).join('')}</ul></section>`:''}<section class="drawer-section"><h3>Record details</h3><dl class="info-grid">${fields.map(key=>`<div><dt>${esc(label(key))}</dt><dd>${fmt(displayValue(key,record.fields[key]))}</dd></div>`).join('')}</dl></section>${calculation}<section class="drawer-section"><div class="section-head"><h3>Linked evidence</h3><button class="btn small" data-work="link-evidence" data-id="${record.id}">Link files</button></div>${record.evidence_ids.map(id=>`<p><a class="text-link" href="/api/files/${id}">${esc(activity.files.find(f=>f.id===id)?.name||id)}</a></p>`).join('')||'<p class="muted">No supporting evidence linked.</p>'}</section><section class="drawer-section"><h3>Source</h3><p>${esc(file?.name||source.label||'Manual entry')}</p><p class="muted">${esc(source.sheet_name||'')} ${source.row_number?`· Row ${source.row_number}`:''}${source.activity_date?` · ${esc(source.activity_date)}`:''}</p>${file?`<div class="actions"><a class="btn small" href="/api/files/${file.id}">Download original</a>${source.sheet_name?`<button class="btn small" data-work="raw" data-id="${file.id}" data-sheet="${esc(source.sheet_name)}" data-row="${source.row_number}">View original row</button>`:''}</div>`:''}<details><summary>Source metadata</summary><pre class="code">${esc(JSON.stringify(source,null,2))}</pre></details></section><section class="drawer-section"><h3>Review history</h3>${record.history.length?`<ol class="history">${record.history.map(event=>`<li><strong>${esc(label(event.action))}</strong><time>${esc(new Date(event.created_at).toLocaleString('en-GB'))}</time><span>Local workspace</span></li>`).join('')}</ol>`:'<p class="muted">No history recorded before this update.</p>'}</section>`);
  if(record.issues.some(issue=>issue.kind==='duplicate'))modal.querySelector('.hint-list').insertAdjacentHTML('afterend',`<button class="btn small" data-work="keep-separate" data-id="${record.id}">Keep as a separate record</button>`);
  const items=modal.querySelector('.info-grid')?.children;
  if(items)fields.forEach((key,index)=>{
    if(typeof record.fields[key]!=='number')return;
    const link=originalFieldButton(record,key,record.fields[key]);
    if(link)items[index].querySelector('dd').innerHTML=link;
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
  if(!record&&['all',undefined].includes(category)) {
    openModal('Add record',`<label for="new-category">Category</label><select id="new-category">${Object.keys(definitions).map(c=>`<option value="${c}">${label(c)}</option>`).join('')}</select><div class="modal-actions"><button class="btn primary" data-work="new-category">Continue</button></div>`);return;
  }
  // Show missing fields alongside imported values; preserve extension fields.
  if(record){const fields={...Object.fromEntries(Object.keys(categoryFields(record.category)).map(k=>[k,null])),...record.fields};if(Object.keys(fields).length<=40)record={...record,fields};}
  nativeRecordForm(record,category);
};
function inlineEdit(record,key) {
  const type=categoryFields(record.category)[key]||(typeof record.fields[key]==='number'?'number':'text');
  openModal(`Edit ${label(key)}`,`<form id="inline-form">${field(key,record.fields[key],type)}${actionsFooter('Save and return to review')}</form>`);
  const sourceLink=originalFieldButton(record,key);
  if(sourceLink)$('#inline-form .modal-actions').insertAdjacentHTML('beforebegin',sourceLink);
  modal.dataset.recordId=record.id;modal.dataset.recordView='edit';modal.dataset.recordField=key;
  $('#inline-form').onsubmit=e=>{e.preventDefault();formSubmit(e.target,async fd=>{const raw=fd.get(key).trim(),value=raw===''?null:['number','integer'].includes(type)?Number(raw):raw;activity=await api(`/records/${record.id}`,'PATCH',{fields:{...record.fields,[key]:value}});modal.close();renderWorkspace();toast('Value saved. Record returned to review.');});};
}
function columnPicker() {
  const keys=[...new Set(filteredRecords().flatMap(r=>Object.keys(r.fields)))];
  const selected=tableColumns();
  openModal('Visible columns',`<form id="columns-form"><div class="checkbox-list">${unique([...selected,...keys]).map(key=>`<label><input type="checkbox" name="columns" value="${esc(key)}" ${selected.includes(key)?'checked':''}> ${esc(label(key))}</label>`).join('')}</div>${actionsFooter('Apply')}</form>`);
  $('#columns-form').onsubmit=e=>{e.preventDefault();customColumns[currentCategory]=new FormData(e.target).getAll('columns');modal.close();renderWorkspace();};
}
function batchEdit() {
  const records=categoryRecords().filter(r=>selectedRecordIds.has(r.id));
  const keys=unique(records.flatMap(r=>Object.keys(r.fields)));
  openModal(`Edit ${records.length} selected records`,`<form id="batch-edit-form"><div class="form-field"><label for="batch-key">Field</label><select id="batch-key" name="key">${keys.map(key=>`<option value="${key}">${esc(label(key))}</option>`).join('')}</select></div><div class="form-field"><label for="batch-value">New value (empty = not provided)</label><input id="batch-value" name="value"></div><p class="helper">All selected records will return to pending review.</p>${actionsFooter('Update selected')}</form>`);
  $('#batch-edit-form').onsubmit=e=>{e.preventDefault();formSubmit(e.target,async fd=>{const key=fd.get('key'),raw=fd.get('value').trim(),numeric=['personnel_count','participant_count','working_hours','total_person_hours','resource_quantity','activity_duration_hours'].includes(key)||(activity.custom_fields||[]).some(f=>f.key===key&&f.field_type==='number');const value=raw===''?null:numeric?Number(raw):raw;if(numeric&&raw!==''&&!Number.isFinite(value))throw new Error('Enter a valid number.');activity=await api(`/activities/${activity.id}/batch-edit`,'POST',{record_ids:records.map(r=>r.id),fields:{[key]:value}});selectedRecordIds.clear();modal.close();renderWorkspace();toast('Selected records updated.');});};
}
function linkEvidence(record) {
  openModal('Link supporting evidence',`<form id="link-form"><div class="checkbox-list">${activity.files.map(file=>`<label><input type="checkbox" name="files" value="${file.id}" ${record.evidence_ids.includes(file.id)?'checked':''}> ${esc(file.name)}</label>`).join('')||'<p>No files uploaded. Upload evidence first.</p>'}</div>${actionsFooter('Save links')}</form>`);
  $('#link-form').onsubmit=e=>{e.preventDefault();formSubmit(e.target,async fd=>{activity=await api(`/records/${record.id}/evidence`,'POST',{file_ids:fd.getAll('files')});renderWorkspace();detailDrawer(activity.records.find(r=>r.id===record.id));toast('Evidence linked. Record returned to review.');});};
}
function evidenceDetail(file) {
  const records=activity.records.filter(r=>r.source.file_id===file.id||r.evidence_ids.includes(file.id));
  const ext=file.name.split('.').pop().toLowerCase(),url=`/api/files/${file.id}/content`;
  const preview=['png','jpg','jpeg','webp'].includes(ext)?`<img class="evidence-preview" src="${url}" alt="${esc(file.name)}">`:['mp4','mov'].includes(ext)?`<video class="evidence-preview" src="${url}" controls></video>`:['mp3','wav','m4a'].includes(ext)?`<audio src="${url}" controls></audio>`:'';
  openModal(file.name,`${badge(file.status)}${preview}${file.warning?`<p class="helper">${esc(file.warning)}</p>`:''}<section class="drawer-section"><h3>Descriptions and related records</h3>${records.map(r=>`<div class="evidence-record"><button class="cell-link" data-work="detail" data-id="${r.id}">${esc(r.title)}</button>${badge(r.review_status)}${r.fields.content_description?`<p>${esc(r.fields.content_description)}</p><small>${r.source.kind==='manual'?'Human-authored description':'Extracted description · requires human review'}</small>`:''}</div>`).join('')||'<p class="muted">No related records yet.</p>'}</section><div class="actions"><button class="btn" data-work="describe" data-id="${file.id}">Add description</button><a class="btn" href="/api/files/${file.id}">Download original</a></div>`);modal.classList.add('detail-drawer');
}
function describeFile(file) {
  openModal('Add evidence description',`<form id="description-form">${field('content_description','','long',true)}${actionsFooter('Save description')}</form>`);
  $('#description-form').onsubmit=e=>{e.preventDefault();formSubmit(e.target,async fd=>{activity=await api(`/activities/${activity.id}/records`,'POST',{category:'observations',title:`Description: ${file.name}`.slice(0,180),fields:{content_description:fd.get('content_description')},source:{kind:'manual',file_id:file.id,label:file.name}});modal.close();renderWorkspace();toast('Description saved for review.');});};
}
uploadForm = function(kind) {
  const accept=kind==='excel'?'.xlsx,.xls':'.png,.jpg,.jpeg,.webp,.mp3,.wav,.m4a,.mp4,.mov,.pdf,.txt,.docx,.csv';
  openModal(kind==='excel'?'Import Excel':'Upload evidence',`<form id="upload-form">${kind==='excel'?'':`<div class="form-field"><label for="upload-purpose">File purpose</label><select id="upload-purpose" required>${purposeOptions('photo')}</select></div>`}<div class="form-field"><label for="upload-file">Choose file</label><input id="upload-file" type="file" accept="${accept}" required aria-describedby="upload-help"><p class="helper" id="upload-help">Maximum 12 MB. ${kind==='excel'?'All supported rows will be imported. Other rows remain available in Raw data / mapping.':'Files are saved locally. Automatic extraction is not connected; prepared content can be entered manually.'}</p></div>${kind==='excel'?`<div class="form-field"><label for="upload-type">File type</label><select id="upload-type"><option value="auto">Activity workbook (detect automatically)</option><option value="questionnaire">Questionnaire responses</option></select></div>`:''}${actionsFooter('Upload')}</form>`);
  if(kind!=='excel'){
    const update=()=>{$('#upload-file').accept=purposeAccept[$('#upload-purpose').value];};
    $('#upload-purpose').onchange=update;update();
  }
  $('#upload-form').onsubmit=e=>{e.preventDefault();formSubmit(e.target,async()=>{
    const file=$('#upload-file').files[0];if(!file||file.size>12*1024*1024)throw new Error('Choose a file up to 12 MB.');
    const content=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=()=>reject(new Error('Cannot read file.'));reader.readAsDataURL(file);});
    const purpose=kind==='excel'?'excel':$('#upload-purpose').value;
    activity=await api(`/activities/${activity.id}/files`,'POST',{name:file.name,content,purpose,...(kind==='excel'?{file_type:$('#upload-type').value}:{})});rawCache.clear();modal.close();renderWorkspace();
    const uploaded=activity.files[0];
    if(uploaded.status==='needs_setup'){await surveySetup(uploaded.id);toast('Confirm the question types to import the questionnaire.');return;}
    toast(uploaded.status==='error'?'Processing failed. Original file retained.':'File saved. Review it in Evidence.');
    if(uploaded.kind==='excel'&&uploaded.warning)showImportWarnings(uploaded);
  });};
}

function showImportWarnings(file) {
  openModal('Check imported workbook',`<p><strong>${esc(file.name)}</strong></p><p class="helper">The workbook needs checking. Imported records are still pending review.</p><p class="upload-notice">${esc(file.warning)}</p><div class="modal-actions"><button class="btn" data-action="close-modal">Close</button>${file.name.toLowerCase().endsWith('.xlsx')?`<button class="btn" data-work="raw" data-id="${file.id}">View original / mapping</button>`:''}<button class="btn primary" data-work="review-import">Review imported records</button></div>`);
}

function originalFieldButton(record,key,value=null) {
  const source=record.source;
  const file=activity.files.find(f=>f.id===source.file_id);
  if(!file?.name.toLowerCase().endsWith('.xlsx')||!source.sheet_name||!source.row_number)return '';
  const numeric=typeof value==='number';
  return `<button type="button" class="${numeric?'source-value':'btn small'}" data-work="raw" data-id="${file.id}" data-sheet="${esc(source.sheet_name)}" data-row="${source.row_number}" data-source-record="${record.id}" data-field="${esc(key)}" title="View original cell" aria-label="View original cell for ${esc(label(key))}">${numeric?fmt(value):'View original cell'}</button>`;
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
// original file. Per-row keep/exclude decisions, per-column 匿名化 and the 待處理 checklist are stored on the server.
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
function rawLetter(i){let s='';i=Number(i)+1;while(i){const r=(i-1)%26;s=String.fromCharCode(65+r)+s;i=Math.floor((i-1)/26);}return s;}
function checklistItem(item,fileId) {
  const jump=`data-work="raw-jump" data-id="${fileId}" data-sheet="${esc(item.sheet)}" ${item.row?`data-row="${item.row}"`:''} ${item.column!=null?`data-column="${item.column}"`:''}`;
  const res=(text,on)=>`<button type="button" class="btn small" data-work="raw-resolve" data-id="${fileId}" data-sheet="${esc(item.kind==='identical_sheets'?'':item.sheet)}" data-key="${esc(item.key)}" data-value="${on?'0':'1'}">${on?'Undo':text}</button>`;
  let actions='';
  if(item.marked)actions=res('',true);
  else if(!item.resolved&&item.kind==='duplicate')actions=res('Not the same person',false);
  else if(!item.resolved&&(item.kind==='identical_sheets'||item.kind==='coloured_row'))actions=res('Acknowledge',false);
  if(item.kind==='name_column'&&!item.resolved)actions=`<button type="button" class="btn small" data-work="raw-column" data-id="${fileId}" data-sheet="${esc(item.sheet)}" data-column="${item.column}" data-setting="anonymize" data-value="1">匿名化</button><button type="button" class="btn small" data-work="raw-column" data-id="${fileId}" data-sheet="${esc(item.sheet)}" data-column="${item.column}" data-setting="not_name" data-value="1">Not a name</button>`;
  const times=item.kind==='duplicate'?`<span class="subtext">${item.rows.map(r=>`Row ${r}${item.timestamps[r]?` · ${esc(item.timestamps[r])}`:''}`).join(' / ')}</span>`:'';
  const swatch=item.color?`<span class="raw-swatch" style="background:${rawColor(item.color)||'transparent'}"></span>`:'';
  return `<li class="${item.resolved?'resolved':''}"><span class="badge ${item.resolved?'green':item.blocking?'amber':'outline'}">${item.resolved?'Resolved':item.blocking?'Required':'Reminder'}</span><button type="button" class="cell-link" ${jump}>${swatch}${esc(item.sheet)} · ${esc(item.message)}</button>${times}<div class="actions">${actions}</div></li>`;
}
function checklistHtml(items,fileId){return items.length?`<section class="raw-checklist"><h3>待處理 · To resolve (${items.filter(i=>!i.resolved).length} open)</h3><ul>${items.map(i=>checklistItem(i,fileId)).join('')}</ul></section>`:'';}
function renderRaw() {
  const sheet=rawFile.sheets.find(s=>s.name===rawSheet);
  if(!sheet){openModal('Workbook view','<p class="muted">This workbook has no worksheets.</p>');return;}
  const target=rawTarget?.sheet===rawSheet?rawTarget:null;
  const sourceLocation=target?`${rawSheet}!${target.columns.length?target.columns.map(c=>excelColumnName(c)+target.row).join(', '):'row '+target.row}`:'';
  const byRow=new Map(sheet.rows.map(r=>[r.row_number,r])),maxRow=Math.max(sheet.max_row,1),cols=[...Array(sheet.max_column+1).keys()];
  const start=rawPage*rawPageSize+1,end=Math.min(maxRow,start+rawPageSize-1),numbers=[];for(let n=start;n<=end;n++)numbers.push(n);
  const anon=new Set(sheet.anonymized),notName=new Set(sheet.not_name),nameLike=new Set(sheet.name_like),ident=new Set(sheet.identity_columns);
  const head=cols.map(c=>`<th class="${rawFocus?.column===c?'raw-focus':''}" id="raw-col-${c}"><div>${rawLetter(c)}${ident.has(c)?' <span class="badge outline" title="Identity column">ID</span>':''}</div><label class="raw-toggle"><input type="checkbox" data-raw-column="${c}" data-setting="anonymize" ${anon.has(c)?'checked':''}> 匿名化</label>${nameLike.has(c)?`<label class="raw-toggle"><input type="checkbox" data-raw-column="${c}" data-setting="not_name" ${notName.has(c)?'checked':''}> Not a name</label>`:''}</th>`).join('');
  const body=numbers.map(n=>{const r=byRow.get(n),values=r?(r.display_values||r.values):{},fill=sheet.fills[n]||{},d=sheet.decisions[n];
    return `<tr id="raw-row-${n}" data-raw-row="${n}" class="${target?.row===n?'raw-target-row':''} ${d?'raw-excluded':''} ${rawFocus?.row===n?'raw-focus':''}"><td><input type="checkbox" data-raw-select="${n}" aria-label="Select row ${n}" ${rawSelected.has(n)?'checked':''}></td><th scope="row">${n}</th><td>${d?`<span class="badge amber">Excluded · ${esc(d.reason)}</span>${d.note?`<span class="subtext">${esc(d.note)}</span>`:''}<button type="button" class="btn small" data-work="raw-restore" data-value="${n}">Restore</button>`:'<span class="muted">Keep</span>'}${r?.mapped?'<span class="subtext">Mapped</span>':''}</td>${cols.map(c=>{const bg=rawColor(fill[c]||fill[-1]);return `<td data-source-column="${c}" data-raw-column="${c}" ${target?.row===n&&target.columns.includes(c)?'class="raw-target-cell" tabindex="-1"':''}${bg?` style="background:${bg}"`:''}>${values[c]==null||values[c]===''?'':esc(String(values[c]))}</td>`;}).join('')}</tr>`;}).join('');
  openModal('Workbook view',`<div class="data-toolbar"><label for="raw-sheet">Worksheet</label><select id="raw-sheet">${rawFile.sheets.map(s=>`<option value="${esc(s.name)}" ${s.name===rawSheet?'selected':''}>${esc(s.name)}</option>`).join('')}</select><label for="raw-goto">Go to row</label><input id="raw-goto" type="number" min="1" max="${maxRow}" style="width:90px"><select id="raw-reason" aria-label="Reason for excluding">${rawFile.reasons.map(r=>`<option>${esc(r)}</option>`).join('')}</select><input id="raw-note" placeholder="Note (optional)" maxlength="500" style="width:160px"><button class="btn" data-work="raw-exclude" ${rawSelected.size?'':'disabled'}>Exclude selected</button><button class="btn primary" data-work="mapping" ${rawSelected.size?'':'disabled'}>Map ${rawSelected.size} selected rows</button></div>${target?`<p class="source-target" role="status">Source: <strong>${esc(sourceLocation)}</strong>${target.field&&!target.columns.length?" · Exact source column unavailable; row highlighted.":""}</p>`:""}${checklistHtml(rawFile.checklist,rawFile.file_id)}<p class="helper">Every row and column of the original worksheet, with its cell colours. Values are read from the original file and not stored; 匿名化 shows a column as row{N} everywhere and keeps it out of imported answers. Excluded rows are left out of the questionnaire import; the original file is not changed.</p><div class="table-scroll raw-scroll"><table class="dense-table raw-sheet-table"><thead><tr><th><input type="checkbox" id="raw-all" aria-label="Select visible rows"></th><th>Row</th><th>Decision</th>${head}</tr></thead><tbody>${body}</tbody></table></div><div class="pagination"><span>Rows ${start}–${end} of ${maxRow} · ${sheet.max_column+1} columns · ${Object.keys(sheet.decisions).length} excluded</span><div class="actions"><button class="btn small" data-work="raw-page" data-value="-1" ${rawPage?'':'disabled'}>Previous</button><button class="btn small" data-work="raw-page" data-value="1" ${end<maxRow?'':'disabled'}>Next</button></div></div>`);
  modal.classList.add('raw-dialog');
  $('#raw-sheet').onchange=e=>{rawSheet=e.target.value;rawPage=0;rawFocus=null;rawSelected.clear();renderRaw();};
  $('#raw-goto').onchange=e=>{const n=Number(e.target.value);if(n>=1&&n<=maxRow){rawFocus={row:n};rawPage=rawPageOf(n);renderRaw();}};
  modal.querySelectorAll('[data-raw-select]').forEach(input=>input.onchange=()=>{input.checked?rawSelected.add(Number(input.dataset.rawSelect)):rawSelected.delete(Number(input.dataset.rawSelect));syncRaw();});
  $('#raw-all').onchange=e=>{for(const n of numbers)e.target.checked?rawSelected.add(n):rawSelected.delete(n);modal.querySelectorAll('[data-raw-select]').forEach(input=>input.checked=rawSelected.has(Number(input.dataset.rawSelect)));syncRaw();};
  modal.querySelectorAll('input[data-raw-column]').forEach(box=>box.onchange=async()=>{box.disabled=true;try{rawFile=await api(`/files/${rawFile.file_id}/columns`,'POST',{sheet_name:rawSheet,column:Number(box.dataset.rawColumn),setting:box.dataset.setting,value:box.checked});rawCache.set(rawFile.file_id,rawFile);renderRaw();}catch(e){toast(e.message);box.checked=!box.checked;box.disabled=false;}});
  function syncRaw(){const button=modal.querySelector('[data-work="mapping"]');button.disabled=!rawSelected.size;button.textContent=`Map ${rawSelected.size} selected rows`;modal.querySelector('[data-work="raw-exclude"]').disabled=!rawSelected.size;}
  const highlighted=modal.querySelector('.raw-target-cell');
  if(highlighted){highlighted.scrollIntoView({block:'center',inline:'center'});highlighted.focus({preventScroll:true});return;}
  const focus=rawFocus?.row?$(`#raw-row-${rawFocus.row}`):rawFocus?.column!=null?$(`#raw-col-${rawFocus.column}`):null;if(focus)focus.scrollIntoView({block:'center',inline:'center'});
}
async function rawUpdate(path,body){rawFile=await api(`/files/${rawFile.file_id}/${path}`,'POST',body);rawCache.set(rawFile.file_id,rawFile);rawSelected.clear();renderRaw();}
function mappingForm(category='outputs') {
  const sheet=rawFile.sheets.find(s=>s.name===rawSheet),cols=[...new Set(sheet.rows.flatMap(r=>Object.keys(r.values)))].sort((a,b)=>Number(a)-Number(b));
  openModal('Map selected source rows',`<form id="mapping-form"><label for="mapping-category">Target category</label><select id="mapping-category">${Object.keys(definitions).map(c=>`<option value="${c}" ${c===category?'selected':''}>${label(c)}</option>`).join('')}</select><p class="helper">${rawSelected.size} rows in ${esc(rawSheet)}. Blank fields remain unmapped. Existing rows in this category cannot be imported twice.</p><div class="mapping-grid">${Object.keys(categoryFields(category)).map(key=>`<label>${esc(label(key))}<select name="${key}"><option value="">Do not map</option>${cols.map(c=>`<option value="${c}">Column ${Number(c)+1}: ${esc(String(sheet.rows.find(r=>present(r.values[c]))?.values[c]??'').slice(0,60))}</option>`).join('')}</select></label>`).join('')}</div>${actionsFooter('Import mapped rows')}</form>`);
  $('#mapping-category').onchange=e=>mappingForm(e.target.value);
  $('#mapping-form').onsubmit=e=>{e.preventDefault();formSubmit(e.target,async fd=>{const mapping={};for(const [key,value] of fd)if(value!=='')mapping[key]=Number(value);activity=await api(`/files/${rawFile.file_id}/map`,'POST',{sheet_name:rawSheet,category,mapping,row_numbers:[...rawSelected]});rawCache.delete(rawFile.file_id);modal.close();renderWorkspace();toast('Mapped rows imported for review.');});};
}

function renderProjects(list) {
  $('#breadcrumb').textContent='Projects';
  main.innerHTML=`<div class="page-heading"><div><span class="eyebrow">Workspace</span><h1>Projects</h1><p>${list.length} projects · Shared fields for groups of activities</p></div><button class="btn primary" data-work="project-new">${icon('plus')} New project</button></div><section class="panel">${list.length?`<div class="table-scroll"><table class="dense-table"><thead><tr><th>Project</th><th>Activities</th><th>Shared fields</th><th>Records</th><th>Review</th><th>Last activity</th></tr></thead><tbody>${list.map(p=>`<tr class="activity-row" data-project-id="${p.id}" tabindex="0" role="link" aria-label="Open ${esc(p.name)}"><td><strong>${esc(p.name)}</strong>${p.description?`<span class="subtext">${esc(p.description.slice(0,120))}</span>`:''}</td><td>${p.activity_count}</td><td>${p.field_count}</td><td>${p.record_count}</td><td>${p.pending_count?`<span class="badge amber">${p.pending_count} pending</span>`:p.record_count?'<span class="badge green">Reviewed</span>':'<span class="badge outline">Draft</span>'}</td><td>${esc(new Date(p.last_activity_at).toLocaleDateString('en-GB'))}</td></tr>`).join('')}</tbody></table></div>`:empty('No projects yet','Create a project to share fields across its activities.')}</section>`;
}
const projectFieldRow = (f={}) => `<tr data-field-row data-key="${esc(f.key||'')}"><td><select name="category" aria-label="Category" ${f.key?'disabled':''}>${Object.keys(definitions).map(c=>`<option value="${c}" ${c===(f.category||'outputs')?'selected':''}>${label(c)}</option>`).join('')}</select></td><td><input name="label" value="${esc(f.label||'')}" aria-label="Field label" maxlength="160" required></td><td><select name="field_type" aria-label="Field type" ${f.key?'disabled':''}><option value="text">Text</option><option value="number" ${f.field_type==='number'?'selected':''}>Number</option></select></td><td><div class="actions"><button type="button" class="btn small" data-work="field-move" data-value="-1" aria-label="Move field up">↑</button><button type="button" class="btn small" data-work="field-move" data-value="1" aria-label="Move field down">↓</button><button type="button" class="btn small danger-text" data-work="field-remove" aria-label="Remove field">${icon('trash')}</button></div></td></tr>`;
function renderProject(p) {
  currentProject=p;
  const s=p.summary;
  $('#breadcrumb').textContent=`Projects / ${p.name}`;
  main.innerHTML=`<a class="back-link" href="#projects">${icon('back')} Projects</a><div class="page-heading"><div><h1>${esc(p.name)}</h1><p>${esc(p.description||'No description')}</p></div><div class="actions"><button class="btn" data-work="project-edit">${icon('edit')} Edit</button><a class="btn" href="/api/projects/${p.id}/export">${icon('download')} JSON</a><button class="btn primary" data-work="project-new-activity">${icon('plus')} New activity</button></div></div>
    <div class="metrics">${metricCard('Activities',s.activity_count,`${s.record_count||0} records · ${s.pending_count||0} pending review`)}${metricCard('Participant attendances',s.participant_attendances,'Confirmed records only')}${metricCard('Personnel hours',s.personnel_hours,'Person-hours · confirmed only')}${metricCard('Organizations',s.organization_count,'Across confirmed records')}</div>
    <section class="panel overview-section"><div class="section-head"><h2>Shared fields</h2><span class="muted">Added to every activity in this project. Use the exact Excel column header as the label.</span></div><form id="project-fields-form"><div class="table-scroll"><table class="dense-table"><thead><tr><th>Category</th><th>Label (Excel header)</th><th>Type</th><th><span class="sr-only">Actions</span></th></tr></thead><tbody id="project-field-rows">${p.fields.map(projectFieldRow).join('')}</tbody></table></div><p class="helper">Category and type cannot change after saving. Removing a field keeps values already saved in records.</p><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button type="button" class="btn" data-work="field-add">${icon('plus')} Add field</button><button type="submit" class="btn primary">Save fields</button></div></form></section>
    <section class="panel overview-section"><div class="section-head"><h2>Activities</h2><span class="muted">${p.activities.length} activities · most recent first</span></div>${p.activities.length?activityTable(p.activities):empty('No activities in this project','Create an activity here or assign an existing one from its Edit dialog.')}</section>`;
  $('#project-fields-form').onsubmit=e=>{e.preventDefault();formSubmit(e.target,async()=>{
    const fields=[...main.querySelectorAll('[data-field-row]')].map(row=>{const value=name=>row.querySelector(`[name=${name}]`).value;return row.dataset.key?{key:row.dataset.key,label:value('label')}:{label:value('label'),category:value('category'),field_type:value('field_type')};});
    renderProject(await api(`/projects/${p.id}`,'PATCH',{name:p.name,description:p.description,fields}));toast('Shared fields saved.');
  });};
}
function projectForm(p=null) {
  openModal(p?'Project details':'New project',`<form id="project-form">${field('name',p?.name,'text',true)}${field('description',p?.description,'long')}${p&&!p.activities.length?'<p class="helper"><button type="button" class="btn small danger-text" data-work="project-delete">'+icon('trash')+' Delete empty project</button></p>':''}${actionsFooter(p?'Save changes':'Create project')}</form>`);
  $('#project-form').onsubmit=e=>{e.preventDefault();formSubmit(e.target,async fd=>{const result=await api(p?`/projects/${p.id}`:'/projects',p?'PATCH':'POST',Object.fromEntries(fd));modal.close();if(p)renderProject(result);else location.hash=`project/${result.id}`;toast(p?'Project saved.':'Project created.');});};
}

// Questionnaire setup: the user confirms each column type; rating order and positive options need explicit confirmation.
const surveySeparators=[[',','Comma (,)'],['、','Enumeration comma (、)'],[';','Semicolon (;)'],['；','Full-width semicolon (；)'],['/','Slash (/)'],['\n','Line break']];
function separatorEditor(c,i){return `<label class="survey-separator">Answer separator <select data-survey-separator="${i}" aria-label="Answer separator for column ${esc(c.letter)}">${surveySeparators.map(([v,t],n)=>`<option value="${n}" ${c.separator===v?'selected':''}>${t}${c.detected_separator===v?' · detected':''}</option>`).join('')}</select></label><span class="subtext">Never splits inside parentheses. Option counts above use the detected separator.</span>`;}
const surveyTypes=[['rating','Rating'],['single','Single choice'],['multiple','Multiple choice'],['text','Text (open-ended)'],['metadata','Metadata'],['excluded','Excluded']];
let surveyFile=null,surveySheet='',surveyColumns=[];
async function surveySetup(fileId,sheetName='') {
  surveyFile=await api(`/files/${fileId}/survey`);
  if(!surveyFile.sheets.length){toast('No worksheet with a header row was found.');return;}
  const open=surveyFile.sheets.filter(s=>!s.imported);
  surveySheet=sheetName||(open.length?open:surveyFile.sheets).reduce((a,b)=>b.columns.length>a.columns.length?b:a).name;
  loadSurveySheet();renderSurvey();
}
function loadSurveySheet() {
  surveyColumns=surveyFile.sheets.find(s=>s.name===surveySheet).columns.map(c=>({...c,scale:[...c.scale],positive:[...c.positive],confirmed:false,separator:c.separator||',',detected_separator:c.separator||','}));
}
function ratingEditor(c,i) {
  return `<div class="rating-editor"><p class="helper">Best option first. Tick the options that count as positive.</p><ol>${c.scale.map((v,j)=>`<li><span>${esc(v)}</span><label><input type="checkbox" data-survey-positive="${i}" value="${esc(v)}" ${c.positive.includes(v)?'checked':''}> Positive</label><button type="button" class="btn small" data-survey-move="${i}:${j}:-1" ${j?'':'disabled'} aria-label="Move ${esc(v)} up">↑</button><button type="button" class="btn small" data-survey-move="${i}:${j}:1" ${j<c.scale.length-1?'':'disabled'} aria-label="Move ${esc(v)} down">↓</button></li>`).join('')}</ol><label class="rating-confirm"><input type="checkbox" data-survey-confirm="${i}" ${c.confirmed?'checked':''}> I confirm this order and the positive options</label></div>`;
}
function renderSurvey() {
  const sheet=surveyFile.sheets.find(s=>s.name===surveySheet);
  openModal('Questionnaire setup',`<div class="data-toolbar"><label for="survey-sheet">Worksheet</label><select id="survey-sheet">${surveyFile.sheets.map(s=>`<option value="${esc(s.name)}" ${s.name===surveySheet?'selected':''}>${esc(s.name)}${s.imported?' (imported)':''}</option>`).join('')}</select><span class="muted">Header row ${sheet.header_row} · ${sheet.responses} responses</span></div>${sheet.imported?'<p class="form-error">Records from this worksheet already exist. Delete them before importing it again.</p>':''}${checklistHtml(sheet.checklist,surveyFile.file_id)}<div class="actions">${sheet.blocking?`<p class="form-error">${sheet.blocking} required item${sheet.blocking===1?'':'s'} must be resolved before this worksheet can be imported.</p>`:''}<button type="button" class="btn small" data-work="raw-jump" data-id="${surveyFile.file_id}" data-sheet="${esc(sheet.name)}">Open workbook view</button><span class="muted">${sheet.excluded_rows} rows excluded by review</span></div><p class="helper">The suggested types are guesses; check each one. Metadata columns (timestamps, names, accounts, anonymized columns) are used only for duplicate hints and are never stored. Repeated responses are not removed automatically; exclude them in the workbook view. Open-ended answers are kept with an anonymous respondent ID and their cell. The original file is not changed.</p><form id="survey-form"><div class="table-scroll raw-scroll"><table class="dense-table"><thead><tr><th>Column</th><th>Question</th><th>Answers</th><th>Type</th></tr></thead><tbody>${surveyColumns.map((c,i)=>`<tr><td>${esc(c.letter)}</td><td><strong>${esc(c.header)}</strong><span class="subtext">Suggested: ${esc(c.reason)}</span>${c.identity?'':`<span class="subtext">Detected separator: ${esc(c.separator_name||'comma (,)')}</span>`}</td><td>${c.answered} answered · ${c.distinct} distinct${c.identity?'<span class="subtext">Values hidden (identifies respondents)</span>':c.options.length?`<span class="subtext">${c.options.slice(0,3).map(o=>`${esc(String(o.value).slice(0,40))} (${o.count})`).join(' · ')}</span>`:''}</td><td><select data-survey-type="${i}" aria-label="Question type for column ${esc(c.letter)}">${surveyTypes.filter(([v])=>!c.identity||['metadata','excluded'].includes(v)).map(([v,t])=>`<option value="${v}" ${c.type===v?'selected':''}>${t}</option>`).join('')}</select>${c.type==='rating'?ratingEditor(c,i):''}${c.type==='multiple'?separatorEditor(c,i):''}</td></tr>`).join('')}</tbody></table></div>${actionsFooter('Import questionnaire')}</form>`);
  modal.classList.add('raw-dialog');
  $('#survey-sheet').onchange=e=>{surveySheet=e.target.value;loadSurveySheet();renderSurvey();};
  modal.querySelectorAll('[data-survey-type]').forEach(select=>select.onchange=()=>{const c=surveyColumns[select.dataset.surveyType];c.type=select.value;if(c.type==='rating'&&!c.scale.length){c.scale=c.options.map(o=>String(o.value)).slice(0,20);c.positive=[];}c.confirmed=false;renderSurvey();});
  modal.querySelectorAll('[data-survey-move]').forEach(btn=>btn.onclick=()=>{const [i,j,d]=btn.dataset.surveyMove.split(':').map(Number),s=surveyColumns[i].scale;[s[j],s[j+d]]=[s[j+d],s[j]];surveyColumns[i].confirmed=false;renderSurvey();});
  modal.querySelectorAll('[data-survey-positive]').forEach(box=>box.onchange=()=>{const c=surveyColumns[box.dataset.surveyPositive];c.positive=box.checked?[...c.positive,box.value]:c.positive.filter(v=>v!==box.value);c.confirmed=false;const confirm=modal.querySelector(`[data-survey-confirm="${box.dataset.surveyPositive}"]`);if(confirm)confirm.checked=false;});
  modal.querySelectorAll('[data-survey-separator]').forEach(select=>select.onchange=()=>{surveyColumns[select.dataset.surveySeparator].separator=surveySeparators[Number(select.value)][0];});
  modal.querySelectorAll('[data-survey-confirm]').forEach(box=>box.onchange=()=>{surveyColumns[box.dataset.surveyConfirm].confirmed=box.checked;});
  $('#survey-form').onsubmit=e=>{e.preventDefault();formSubmit(e.target,async()=>{activity=await api(`/files/${surveyFile.file_id}/survey`,'POST',{sheet_name:surveySheet,columns:surveyColumns.map(c=>({column:c.column,type:c.type,...(c.type==='rating'?{scale:c.scale,positive:c.positive,confirmed:c.confirmed}:{}),...(c.type==='multiple'?{separator:c.separator}:{})}))});rawCache.clear();modal.close();renderWorkspace();toast('Questionnaire imported for review.');});};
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
  const fileRow=event.target.closest('[data-evidence-file]');
  if(fileRow&&!event.target.closest('button,a,input,select,textarea,label,summary,[contenteditable="true"]')){
    if(window.getSelection()?.toString().trim())return;
    event.stopImmediatePropagation();
    evidenceDetail(activity.files.find(file=>file.id===fileRow.dataset.evidenceFile));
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
      if(!confirm)for(const r of records){const title=dataGroup==='organization'?r.fields.organization_name||'Organization not provided':dataGroup==='activity'?recordActivity(r):currentCategory==='all'?label(r.category):groupTitle(r);expandedGroupKeys.add([activity.id,currentCategory,title].join(':::'));}
      selectedRecordIds.clear();renderWorkspace();toast(`${records.length} records ${confirm?'confirmed':'returned to review'}.`);
    }
    if(action==='category'||action==='category-link'){currentCategory=value;dataPage=0;selectedRecordIds.clear();if(action==='category-link')location.hash=`activity/${activity.id}/data`;else renderWorkspace();}
    if(action==='review-import'){modal.close();currentCategory='all';dataQuery='';dataStatus='active';dataPage=0;selectedRecordIds.clear();location.hash=`activity/${activity.id}/data`;renderWorkspace();}
    if(action==='view'){dataView=value;renderWorkspace();}
    if(action==='page'){dataPage+=Number(value);selectedRecordIds.clear();renderWorkspace();}
    if(action==='queue'){reviewQueue=value;currentCategory='all';dataPage=0;dataQuery='';selectedRecordIds.clear();renderWorkspace();}
    if(action==='detail')detailDrawer(activity.records.find(r=>r.id===id));
    if(action==='keep-separate'){setButtonBusy(button,true);activity=await api(`/records/${id}/keep-separate`,'POST',{});renderWorkspace();detailDrawer(activity.records.find(r=>r.id===id));toast('Marked as a separate record.');}
    if(action==='detail-status'){setButtonBusy(button,true);activity=await api(`/records/${id}/${value}`,'POST',{});modal.close();renderWorkspace();toast(value==='confirm'?'Record confirmed.':'Record returned to review.');}
    if(action==='inline')inlineEdit(activity.records.find(r=>r.id===id),button.dataset.field);
    if(action==='columns')columnPicker();
    if(action==='batch-edit')batchEdit();
    if(action==='exclude'){const ids=categoryRecords().filter(r=>selectedRecordIds.has(r.id)).map(r=>r.id);setButtonBusy(button,true);activity=await api(`/activities/${activity.id}/exclude`,'POST',{record_ids:ids});selectedRecordIds.clear();renderWorkspace();toast('Records excluded. Use the Excluded filter to restore them.');}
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
    if(action==='survey'){setButtonBusy(button,true);await surveySetup(id);setButtonBusy(button,false);}
    if(action==='raw-page'){rawPage+=Number(value);rawFocus=null;rawSelected.clear();renderRaw();}
    if(action==='raw-jump'){rawTarget=null;rawReturnView=null;const sheet=button.dataset.sheet,row=button.dataset.row?Number(button.dataset.row):null,column=button.dataset.column!=null&&button.dataset.column!==''?Number(button.dataset.column):null;if(!rawFile||rawFile.file_id!==id||!modal.classList.contains('raw-dialog')||!$('#raw-sheet'))await rawPreview(id,sheet,row,null,null,true);rawSheet=sheet;rawSelected.clear();rawFocus={row,column};rawPage=row?rawPageOf(row):0;renderRaw();}
    if(action==='raw-exclude'){setButtonBusy(button,true);await rawUpdate('rows',{sheet_name:rawSheet,row_numbers:[...rawSelected],action:'exclude',reason:$('#raw-reason').value,note:$('#raw-note').value});toast('Rows excluded from the import. Restore them at any time.');}
    if(action==='raw-restore'){setButtonBusy(button,true);await rawUpdate('rows',{sheet_name:rawSheet,row_numbers:[Number(value)],action:'restore'});toast('Row restored.');}
    if(action==='raw-resolve'){setButtonBusy(button,true);if(!rawFile||rawFile.file_id!==id)rawFile=await api(`/files/${id}/preview`);const target=button.dataset.sheet;rawFile=await api(`/files/${id}/resolutions`,'POST',{sheet_name:target,key:button.dataset.key,value:value==='1'});rawCache.set(id,rawFile);if($('#raw-sheet'))renderRaw();else await surveySetup(id,surveySheet);}
    if(action==='raw-column'){setButtonBusy(button,true);rawFile=await api(`/files/${id}/columns`,'POST',{sheet_name:button.dataset.sheet,column:Number(button.dataset.column),setting:button.dataset.setting,value:value==='1'});rawCache.set(id,rawFile);if($('#raw-sheet'))renderRaw();else await surveySetup(id,surveySheet);}
    if(action==='mapping')mappingForm();
    if(action==='project-new')projectForm();
    if(action==='project-edit')projectForm(currentProject);
    if(action==='project-delete'){setButtonBusy(button,true);await api(`/projects/${currentProject.id}/delete`,'POST',{});modal.close();location.hash='projects';toast('Project deleted.');}
    if(action==='project-new-activity')await activityForm(false,currentProject.id);
    if(action==='field-add')$('#project-field-rows').insertAdjacentHTML('beforeend',projectFieldRow());
    if(action==='field-remove')button.closest('tr').remove();
    if(action==='field-move'){const row=button.closest('tr'),other=value==='-1'?row.previousElementSibling:row.nextElementSibling;if(other)value==='-1'?other.before(row):other.after(row);}
    if(action==='print'){const frame=$('.report-frame');frame.contentWindow.focus();frame.contentWindow.print();}
  }catch(error){toast(error.message);if(button.isConnected)setButtonBusy(button,false);}
},true);
document.addEventListener('keydown',event=>{
  if(event.target.matches('[data-detail-record]')&&['Enter',' '].includes(event.key)){
    event.preventDefault();
    detailDrawer(activity.records.find(record=>record.id===event.target.dataset.detailRecord));
  }
  if(event.target.matches('[data-evidence-file]')&&['Enter',' '].includes(event.key)){
    event.preventDefault();
    evidenceDetail(activity.files.find(file=>file.id===event.target.dataset.evidenceFile));
  }
});
// The Impact extension starts routing after installing its presentation hooks.
