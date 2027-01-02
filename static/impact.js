'use strict';
// Evidence preparation and Impact authoring. AI drafting (impact_ai.py) runs only after a confirmed preview; no simulated AI responses.
// Maps hold catalog keys; text is looked up at render time because the language can change at runtime.
const purposeLabels={photo:'imp.purpose.photo',audio:'imp.purpose.audio',document:'imp.purpose.document',attendance:'imp.purpose.attendance',survey:'imp.purpose.survey',excel:'imp.purpose.excel',evidence:'imp.purpose.evidence'};
const purposeLabel=p=>purposeLabels[p]?t(purposeLabels[p]):p;
const purposeAccept={photo:'.png,.jpg,.jpeg,.webp,.heic,.heif',audio:'.mp3,.wav,.m4a',document:'.pdf,.txt,.docx,.pptx,.png,.jpg,.jpeg,.webp,.heic,.heif',attendance:'.pdf,.png,.jpg,.jpeg,.webp,.heic,.heif,.xlsx,.csv',survey:'.xlsx,.csv',excel:'.xlsx,.xls,.csv',evidence:'.png,.jpg,.jpeg,.webp,.heic,.heif,.mp3,.wav,.m4a,.mp4,.mov,.pdf,.txt,.docx,.pptx,.csv,.xlsx,.xls'};
const purposeOptions=selected=>Object.entries(purposeLabels).map(([key,text])=>`<option value="${key}" ${key===selected?'selected':''}>${t(text)}</option>`).join('');
const processingLabels={awaiting_integration:'imp.processing.awaiting_integration',manual_ready:'imp.processing.manual_ready',not_requested:'imp.processing.not_requested'};
const processingLabel=x=>processingLabels[x]?t(processingLabels[x]):x;
const impactEditors=new Map();
let preparationDirty=false;

function questionnaireFileState(file){
  if(filePurpose(file)!=='survey'||['error','no_records'].includes(file.status))return null;
  if(file.status==='needs_setup')return {state:'setup',issues:[]};
  const stats=file.survey_stats||[],imported=stats.length||activity.records.some(r=>r.source.file_id===file.id&&r.source.survey);
  if(!imported)return null; // CSV/manual preparations still have their own content review.
  const issues=[];
  for(const sheet of stats)for(const column of sheet.columns||[])if(Number(column.invalid)>0){
    issues.push({sheet:sheet.sheet_name,column:column.column,message:t('survey_status.invalid',{question:column.header,n:column.invalid})});
  }
  if(!issues.length)for(const warning of file.warning_items||[])if(warning.code==='survey.warn.invalid_ratings')issues.push({message:warning.message});
  return {state:issues.length?'issues':'imported',issues};
}
function questionnaireFileBadge(file,state){
  return state.state==='setup'?`<button type="button" class="badge amber" data-work="survey" data-id="${file.id}" data-sheet="${esc(file.sheet_name||'')}">${t('survey_status.setup')}</button>`:
    state.state==='issues'?`<button type="button" class="badge amber" data-survey-file-issues="${file.id}">${t('survey_status.issues',{n:state.issues.length})}</button>`:
    `<span class="badge green">${t('survey_status.imported')}</span>`;
}

function preparationStatus(file){
  if(file.worksheet_entry){
    const entry=file.worksheet_entry;
    if(entry.kind==='survey'){
      const state=questionnaireFileState({...file,preparation:null,status:entry.status});
      if(state)return questionnaireFileBadge(file,state);
    }
    return badge(entry.status);
  }
  const survey=questionnaireFileState(file);if(survey)return questionnaireFileBadge(file,survey);
  const p=file.preparation;
  return p?`${badge(p.review_status)}<span class="subtext">${esc(processingLabel(p.processing_status))}</span>`:badge(file.status);
}
function uploadedFileUsage(file){
  const sheetRecordIds=new Set(file.sheet_name?activity.records.filter(r=>r.source?.file_id===file.id&&r.source.sheet_name===file.sheet_name).map(r=>r.id):[]);
  const citedSheet=c=>c.file_id===file.id&&(c.sheet_name===file.sheet_name||c.group?.column==='sheet:'+file.sheet_name||c.group?.column?.startsWith(file.sheet_name+':')||[...sheetRecordIds].some(id=>c.key==='record:'+id));
  const records=activity.records.filter(r=>file.sheet_name?(sheetRecordIds.has(r.id)||(r.citations||[]).some(citedSheet)):r.source?.file_id===file.id||(r.evidence_ids||[]).includes(file.id)||(r.citations||[]).some(c=>c.file_id===file.id));
  const fields=Object.entries(activity.field_sources||{}).filter(([key,source])=>source.file_id===file.id&&(!file.sheet_name||source.sheet_name===file.sheet_name)&&activity[key]===source.value).map(([key])=>key);
  return {records,fields,impacts:records.filter(r=>r.category==='impact').length};
}
function uploadedFileUsageStatus(file){
  const usage=uploadedFileUsage(file),lines=[];
  if(usage.records.length)lines.push(t('upload_use.status_records',{n:usage.records.length})+(usage.impacts?` · ${t('upload_use.status_impacts',{n:usage.impacts})}`:''));
  if(usage.fields.length)lines.push(t('upload_use.status_fields',{n:usage.fields.length}));
  if(!lines.length)lines.push(t('upload_use.status_unused'));
  return `<span class="subtext file-usage-status">${lines.map(esc).join('<br>')}</span>`;
}
function evidenceListStatus(file){
  const entry=file.worksheet_entry,p=file.preparation,status=entry?.status||file.status;
  const scoped=entry?{...file,preparation:null,status}:file;
  const survey=questionnaireFileState(scoped);
  const usage=uploadedFileUsage(file),pending=usage.records.some(r=>r.review_status==='pending_review');
  let key='file_state.unprepared',tone='muted',action='';
  if(status==='error'){key='file_state.failed';tone='attention';action='detail';}
  else if((entry&&entry.mapping_status==='pending')||(!entry&&file.sheet_mapping?.pending)){
    key=entry?.kind==='attendance'?'file_state.attendance':'file_state.mapping';tone='attention';action='edit';
  }else if(survey?.state==='setup'||entry?.kind==='survey'&&status==='needs_setup'){
    key='file_state.questionnaire';tone='attention';action='edit';
  }else if(survey?.state==='issues'){
    key='file_state.questionnaire_review';tone='attention';action='edit';
  }else if(pending||p&&p.review_status==='pending_review'&&!['awaiting_integration','not_requested'].includes(p.processing_status)){
    key='file_state.review';tone='attention';action=pending?'detail':'edit';
  }else if(usage.records.length||usage.fields.length){key='file_state.used';tone='complete';}
  else if(p?.review_status==='confirmed'||survey?.state==='imported'||['imported','confirmed'].includes(status)){
    key='file_state.ready';tone='complete';
  }
  const text=`${tone==='attention'?'! ':tone==='complete'?'✓ ':''}${t(key)}${action?' →':''}`;
  const classes=`file-list-status ${tone}`;
  if(!action)return `<span class="${classes}">${esc(text)}</span>`;
  const work=entry?(action==='edit'?'worksheet-edit':'worksheet-detail'):(action==='edit'?'file-edit':'evidence-detail');
  return `<button type="button" class="${classes}" data-work="${work}" data-id="${file.id}"${entry?` data-sheet="${esc(file.sheet_name)}"`:''}>${esc(text)}</button>`;
}

const baseEvidencePanel=evidencePanel;
evidencePanel=function(){
  const html=baseEvidencePanel();
  const container=document.createElement('div');container.innerHTML=html;
  container.firstElementChild.classList.add('evidence-workspace');
  for(const row of container.querySelectorAll('[data-evidence-file]')){
    const original=activity.files.find(f=>f.id===row.dataset.evidenceFile),file=row.dataset.sheetName?worksheetFile(original,row.dataset.sheetName):original,purpose=file&&filePurpose(file);
    if(file)row.cells[1].innerHTML=evidenceListStatus(file);
    if(purpose){const meta=row.querySelector('.subtext');meta.textContent=file.sheet_name?((original.worksheets||[]).filter(s=>!s.deleted_at).length===1?file.sheet_name:file.name):`${purposeLabel(purpose)} · ${(file.size/1024).toFixed(1)} KB`;}
  }
  return container.innerHTML;
};

// Purpose of a file: its preparation, or the questionnaire flow for survey workbooks (which have no manual preparation).
function filePurpose(file){
  if(file.worksheet_entry)return ['survey','attendance'].includes(file.worksheet_entry.kind)?file.worksheet_entry.kind:'excel';
  if(file.preparation)return file.preparation.purpose;
  if(file.status==='needs_setup'||file.survey_stats?.length||activity.records.some(r=>r.source.file_id===file.id&&r.source.survey))return 'survey';
  return null;
}
function columnStatsHtml(c){
  if(c.identity)return `<span class="muted">${t('imp.stats.values_hidden')}</span>`;
  if(!c.answered)return `<span class="muted">${t('imp.stats.no_answers')}</span>`;
  if(c.distribution)return `${c.distribution.map(d=>`${esc(d.value)} ${d.count}`).join(' · ')}${c.invalid?` · ${t('imp.stats.invalid',{n:c.invalid})}`:''}<span class="subtext">${t('imp.stats.positive',{options:esc(c.positive.options.join(' + ')),share:(c.positive.share*100).toFixed(1)})}</span>`;
  if(c.options)return `${c.options.slice(0,8).map(o=>`${esc(String(o.value).slice(0,40))} ${o.count}`).join(' · ')}${c.separator?`<span class="subtext">${t('imp.stats.per_option',{separator:esc(c.separator_name)})}</span>`:''}`;
  if(c.average_length!=null)return `${t('imp.stats.average_length',{n:c.average_length})}${c.list_items?`<span class="subtext">${t('imp.stats.frequent_items',{items:c.list_items.items.map(i=>`${esc(String(i.value).slice(0,40))} ${i.count}`).join(' · ')})}</span>`:''}`;
  return `<span class="muted">${t('imp.stats.answered_only')}</span>`;
}
function statisticsSection(file){
  const sheets=file.survey_stats||[],sheet=/\.(xlsx|xls|csv)$/i.test(file.name);
  if(!sheets.length)return sheet||filePurpose(file)==='survey'?`<section class="drawer-section"><h3>${t('imp.stats.heading')}</h3><p class="muted">${t('imp.stats.not_computed')}</p></section>`:'';
  const typeName=type=>{const m=surveyTypes.find(([v])=>v===type);return m?t(m[1]):label(type);};
  return `<section class="drawer-section"><h3>${t('imp.stats.heading')}</h3><p class="helper">${t('imp.stats.helper')}</p>${sheets.map(sheet=>`<h4 class="stats-sheet">${esc(sheet.sheet_name)} <span class="muted">· ${t('imp.stats.responses',{n:sheet.columns[0]?.responses??0})}</span></h4><div class="table-scroll"><table class="dense-table stats-table"><thead><tr><th>${t('imp.stats.col_column')}</th><th>${t('imp.stats.col_question')}</th><th>${t('imp.stats.col_type')}</th><th>${t('imp.stats.col_answered')}</th><th>${t('imp.stats.col_statistics')}</th></tr></thead><tbody>${sheet.columns.map(c=>`<tr><td>${esc(c.letter)}</td><td>${esc(c.header)}</td><td>${esc(typeName(c.type))}</td><td>${c.answered}</td><td>${columnStatsHtml(c)}</td></tr>`).join('')}</tbody></table></div>`).join('')}</section>`;
}
evidenceDetail=function(file){
  if(!file)return;
  const p=file.preparation,purpose=filePurpose(file),ext=file.name.split('.').pop().toLowerCase(),url=`/api/files/${file.id}/content`;
  const records=activity.records.filter(r=>r.source.file_id===file.id||r.evidence_ids.includes(file.id));
  const imported=records.filter(r=>r.source.file_id===file.id);
  const byCategory=Object.keys(definitions).map(c=>[c,imported.filter(r=>r.category===c).length]).filter(([,n])=>n);
  const preview=['png','jpg','jpeg','webp','heic','heif'].includes(ext)?`<img class="evidence-preview" src="${url}" alt="${esc(file.name)}">`:['mp4','mov'].includes(ext)?`<video class="evidence-preview" src="${url}" controls></video>`:['mp3','wav','m4a'].includes(ext)?`<audio src="${url}" controls></audio>`:'';
  const info=[[t('imp.detail.file_type'),label(file.kind)],[t('imp.detail.purpose'),purpose?purposeLabel(purpose):t('imp.detail.purpose_unspecified')],[t('imp.detail.size'),`${(file.size/1024).toFixed(1)} KB`],[t('imp.detail.uploaded'),fmtDateTime(file.created_at)],[t('imp.detail.imported_records'),byCategory.length?byCategory.map(([c,n])=>`${label(c)} ${n}`).join(' · '):t('common.none')],...(records.length>imported.length?[[t('imp.detail.linked_records'),String(records.length-imported.length)]]:[])];
  openModal(file.name,`<div class="drawer-status">${preparationStatus(file)}<span>${esc(purpose?purposeLabel(purpose):label(file.kind))}</span></div>${sourceBar({file,name:file.name,meta:`${esc(purpose?purposeLabel(purpose):label(file.kind))} · ${(file.size/1024).toFixed(1)} KB`,workbook:true})}<div class="drawer-actions">${(file.worksheets||[]).filter(s=>!s.deleted_at).length>1?'':`<button class="btn small" data-impact="prepare" data-id="${file.id}">${p?t('imp.detail.edit_prepared'):t('imp.detail.add_prepared')}</button>`}<button class="btn small danger-text" data-impact="delete-file" data-id="${file.id}">${icon('trash')} ${t('common.delete')}</button></div>${preview?`<section class="drawer-section"><h3>${t('imp.detail.preview')}</h3>${preview}</section>`:''}<section class="drawer-section"><h3>${t((file.worksheets||[]).filter(s=>!s.deleted_at).length>1?'worksheet.source_details':'imp.detail.file_details')}</h3><dl class="info-grid">${info.map(([k,v])=>`<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl></section><section class="drawer-section"><h3>${t('imp.detail.preparation')}</h3>${p?`<dl class="info-grid"><div><dt>${t('imp.detail.review_status')}</dt><dd>${badge(p.review_status)}</dd></div><div><dt>${t('imp.detail.processing')}</dt><dd>${esc(processingLabel(p.processing_status))}</dd></div><div><dt>${t('imp.detail.revision')}</dt><dd>${p.revision}</dd></div><div><dt>${t('imp.detail.updated')}</dt><dd>${esc(fmtDateTime(p.updated_at))}</dd></div>${p.attendance_summary&&p.payload.attendance_rows.length?`<div><dt>${t('imp.detail.attendance_rows')}</dt><dd>${t('imp.detail.attendance_summary',{present:p.attendance_summary.present,absent:p.attendance_summary.absent,review:p.attendance_summary.needs_review})}</dd></div>`:''}</dl>`:`<p class="muted">${purpose==='survey'?t('imp.detail.survey_note'):t('imp.detail.no_prepared')}</p>`}<p class="helper" data-note="extraction">${t('imp.detail.extraction_note')}</p></section><section class="drawer-section"><h3>${t('imp.detail.processing_details')}</h3>${file.warning?`<p class="upload-notice">${esc(file.warning)}</p>`:`<p class="muted">${t('imp.detail.no_warnings')}</p>`}</section>${statisticsSection(file)}<section class="drawer-section">${relatedRecordsHeading(`<button class="btn small" data-work="describe" data-id="${file.id}">${t('imp.detail.add_description')}</button>`,file)}${records.map(r=>`<div class="evidence-record"><button class="cell-link" data-work="related-records" data-target="${r.id}" data-file="${file.id}">${esc(r.title)}</button>${badge(r.review_status)}<small>${esc(label(r.category))}${r.source.file_id===file.id?` · ${t('imp.detail.imported_here')}`:` · ${t('imp.detail.linked_evidence')}`}</small></div>`).join('')||`<p class="muted">${t('imp.detail.no_related')}</p>`}</section>`);
  const surveyState=questionnaireFileState(file);
  if(surveyState&&surveyState.state!=='setup'){
    const section=`<section class="drawer-section survey-file-issues"><h3>${t(surveyState.issues.length?'survey_status.check_heading':'survey_status.imported')}</h3><p class="helper">${t('survey_status.separate')}</p>${surveyState.issues.map(issue=>`<div class="evidence-record"><p>${esc(issue.message)}</p>${issue.sheet?`<button type="button" class="btn small" data-work="raw-jump" data-id="${file.id}" data-sheet="${esc(issue.sheet)}" data-column="${issue.column}">${t('survey_status.view',{sheet:esc(issue.sheet)})}</button>`:''}</div>`).join('')}</section>`;
    modal.querySelector('.drawer-actions').insertAdjacentHTML('afterend',section);
  }
  modal.classList.add('detail-drawer');
};
async function confirmFileDeletion(id){
  const d=await api(`/files/${id}/deletion`);
  const categories=Object.keys(definitions).filter(c=>d.records_by_category[c]).map(c=>`${label(c)} ${d.records_by_category[c]}`);
  openModal(t('imp.delete.title'),`<p>${t('imp.delete.intro',{name:`<strong>${esc(d.file_name)}</strong>`})}</p><ul class="deletion-list"><li><strong>${t('imp.delete.records',{n:d.records})}</strong>${categories.length?` (${esc(categories.join(' · '))})`:''}${t('imp.delete.records_effect')}</li><li><strong>${t('imp.delete.links',{n:d.evidence_links})}</strong>${t('imp.delete.links_effect')}${d.linked_records.length?` ${t('imp.delete.linked_return',{n:d.linked_records.length})}`:''}</li><li><strong>${t('imp.delete.workbook')}</strong> ${t('imp.delete.workbook_counts',{rows:d.row_decisions,columns:d.column_settings,resolutions:d.resolutions})}${d.survey_statistics?t('imp.delete.workbook_stats',{n:d.survey_statistics}):''}${t('imp.delete.deleted_suffix')}</li><li><strong>${t('imp.delete.preparation')}</strong> ${d.preparation?t('imp.delete.preparation_revision',{revision:d.preparation.revision,status:esc(label(d.preparation.review_status))}):t('imp.delete.preparation_none')}</li><li><strong>${t('imp.delete.drafts',{n:d.impact_drafts.length})}</strong>${d.impact_drafts.length?`${t('imp.delete.drafts_kept')}<ul>${d.impact_drafts.map(r=>`<li>${esc(r.title)}</li>`).join('')}</ul>`:t('imp.delete.drafts_none')}</li></ul><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button class="btn" type="button" data-action="close-modal">${t('common.cancel')}</button><button class="btn danger" type="button" data-impact="delete-file-confirm" data-id="${esc(id)}">${t('imp.delete.confirm')}</button></div>`);
}

function sourcePreview(file){
  const ext=file.name.split('.').pop().toLowerCase(),url=`/api/files/${file.id}/content`;
  if(['png','jpg','jpeg','webp','heic','heif'].includes(ext))return `<div class="preview-frame" data-loading="${esc(t('imp.prep.preview_loading'))}"><img class="evidence-preview" src="${url}" alt="${esc(file.name)}"></div>`;
  if(['mp3','wav','m4a'].includes(ext))return `<audio controls src="${url}" aria-label="${esc(file.name)}"></audio>`;
  return `<p class="helper">${t('imp.prep.open_original_hint')}</p>`;
}
function mountFilePurpose(file,purpose){
  const title=$('#modal-title');if(!title)return;
  const ext='.'+file.name.split('.').pop().toLowerCase();
  const choices=Object.keys(purposeLabels).filter(k=>purposeAccept[k].split(',').includes(ext));
  if(!choices.includes(purpose))choices.push(purpose);
  title.textContent=purposeLabel(purpose);title.classList.add('purpose-title-label');
  title.insertAdjacentHTML('afterend',`<select id="file-purpose-select" class="file-purpose-title" aria-label="${t('imp.prep.file_purpose')}">${choices.map(k=>`<option value="${k}" ${k===purpose?'selected':''}>${esc(purposeLabel(k))}</option>`).join('')}</select>`);
  const old=$('#prep-purpose');if(old){old.hidden=true;old.disabled=true;modal.querySelector('label[for="prep-purpose"]')?.setAttribute('hidden','');}
  $('#file-purpose-select').onchange=async e=>{
    const next=e.target.value;if(next===purpose)return;
    const busy=modal.querySelector('form[aria-busy="true"],#attendance-job:not([hidden]),button.is-loading');
    if(busy){e.target.value=purpose;toast(t('purpose.wait'));return;}
    if(!confirm(t(preparationDirty?'purpose.confirm_unsaved':'purpose.confirm'))){e.target.value=purpose;return;}
    const controls=[...modal.querySelectorAll('button,input,select,textarea')].map(el=>[el,el.disabled]);controls.forEach(([el])=>el.disabled=true);
    try{
      const updated=await api(`/files/${file.id}/preparation-purpose`,'POST',{purpose:next,revision:file.preparation?.revision||0,confirmed:true});
      activity=updated;preparationDirty=false;renderWorkspace();prepareFile(activity.files.find(f=>f.id===file.id));
    }catch(error){e.target.value=purpose;toast(error.message);}
    finally{controls.forEach(([el,disabled])=>el.disabled=disabled);}
  };
}

function attendanceRow(row={name:'',signature:'unclear',name_unclear:false}){
  return `<tr data-attendance-row><td><input data-attendance-name aria-label="${t('imp.prep.participant_name')}" maxlength="160" value="${esc(row.name)}"><label class="inline-check"><input type="checkbox" data-name-unclear ${row.name_unclear?'checked':''}> ${t('imp.prep.unclear_name')}</label></td><td><select data-signature aria-label="${t('imp.prep.signature_state')}">${[['present','imp.prep.sig_present'],['blank','imp.prep.sig_blank'],['unclear','imp.prep.sig_unclear']].map(([v,k])=>`<option value="${v}" ${row.signature===v?'selected':''}>${t(k)}</option>`).join('')}</select></td><td data-attendance-state></td><td><button class="btn small" type="button" data-prep-remove aria-label="${t('imp.prep.remove_attendance')}">${icon('trash')}</button></td></tr>`;
}
function surveyRow(row={question:'',answer:'',response_ref:''}){
  return `<div class="survey-row" data-survey-row><label>${t('imp.prep.question')}<textarea data-question maxlength="2000" required>${esc(row.question)}</textarea></label><label>${t('imp.prep.answer')}<textarea data-answer maxlength="10000">${esc(row.answer)}</textarea></label><label>${t('imp.prep.response_ref')}<input data-response-ref maxlength="160" value="${esc(row.response_ref)}"></label><button class="btn small" type="button" data-prep-remove>${t('imp.prep.remove_answer')}</button></div>`;
}
function collectAttendance(){return [...modal.querySelectorAll('[data-attendance-row]')].map(row=>({name:row.querySelector('[data-attendance-name]').value.trim(),signature:row.querySelector('[data-signature]').value,name_unclear:row.querySelector('[data-name-unclear]').checked}));}
function attendanceState(row){return row.name_unclear||row.signature==='unclear'?'needs_review':row.name?(row.signature==='present'?'present':'absent'):row.signature==='present'?'needs_review':'ignored';}
function updateAttendanceCounts(){
  const states={present:0,absent:0,needs_review:0,ignored:0},labels={present:'imp.prep.state_present',absent:'imp.prep.state_absent',needs_review:'imp.prep.state_review',ignored:'imp.prep.state_blank'};
  collectAttendance().forEach((row,i)=>{const state=attendanceState(row);states[state]++;modal.querySelectorAll('[data-attendance-state]')[i].innerHTML=`<span class="badge ${state==='needs_review'?'amber':state==='present'?'green':'outline'}">${t(labels[state])}</span>`;});
  const counts=modal.querySelector('#attendance-counts');if(counts)counts.textContent=t('imp.prep.counts',{present:states.present,absent:states.absent,review:states.needs_review,blank:states.ignored});
}
function prepareFile(file){
  const p=file.preparation,ext=file.name.split('.').pop().toLowerCase();
  const inferred=['png','jpg','jpeg','webp','heic','heif'].includes(ext)?'photo':['mp3','wav','m4a'].includes(ext)?'audio':['xlsx','xls'].includes(ext)?'excel':['mp4','mov'].includes(ext)?'evidence':'document';
  let purpose=p?.purpose||filePurpose(file)||inferred;
  const initial=p?.payload||{text:'',location:'',attendance_rows:[],survey_rows:[]};
  openModal(t('imp.prep.title'),`<div class="preparation-grid"><aside><h3>${esc(file.name)}</h3>${sourcePreview(file)}${ext==='xlsx'?'':originalFileAction(file)}<a class="btn" href="/api/files/${file.id}" target="_blank" rel="noopener">${t('common.download_original')}</a>${ext==='xlsx'?`<button class="btn" type="button" data-work="raw" data-id="${file.id}">${t('imp.prep.raw_mapping')}</button>`:''}<p class="helper">${t('imp.prep.human_note')}</p><button class="btn" type="button" data-impact="process" data-id="${file.id}">${t('imp.prep.check_processing')}</button><p id="process-message" class="helper" role="status"></p></aside><form id="preparation-form"><label for="prep-purpose">${t('imp.prep.file_purpose')}</label><select id="prep-purpose">${purposeOptions(purpose)}</select><div id="prepared-fields"></div><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button type="button" class="btn" data-impact="prep-close">${t('common.cancel')}</button><button type="submit" class="btn">${t('imp.prep.save_review')}</button><button type="submit" class="btn primary" data-prep-confirm>${t('imp.prep.save_confirm')}</button></div></form></div>`);
  modal.classList.add('preparation-dialog');
  const renderFields=data=>{
    $('#prepared-fields').innerHTML=`<label for="prep-text">${purpose==='audio'?t('imp.prep.transcript'):purpose==='photo'?t('imp.prep.description'):t('imp.prep.prepared_text')}</label><textarea id="prep-text" maxlength="50000" rows="7">${esc(data.text)}</textarea><label for="prep-location">${t('imp.prep.source_location')}</label><input id="prep-location" maxlength="300" value="${esc(data.location)}" placeholder="${t('imp.prep.location_placeholder')}">${purpose==='document'?`<p class="helper">${t('imp.prep.brief_note')}</p>`:''}${purpose==='attendance'?`<h3>${t('imp.detail.attendance_rows')}</h3><p class="helper">${t('imp.prep.attendance_help')}</p><p id="attendance-counts" class="attendance-counts" role="status"></p><div class="table-scroll"><table class="dense-table"><thead><tr><th>${t('imp.prep.col_name')}</th><th>${t('imp.prep.col_signature')}</th><th>${t('imp.prep.col_result')}</th><th>${t('imp.prep.col_action')}</th></tr></thead><tbody id="attendance-rows">${data.attendance_rows.map(attendanceRow).join('')}</tbody></table></div><button class="btn" type="button" id="add-attendance">${t('imp.prep.add_attendance')}</button>`:''}${purpose==='survey'?`<h3>${t('imp.prep.survey_heading')}</h3><p class="helper">${t('imp.prep.survey_help')}</p><div id="survey-rows">${data.survey_rows.map(surveyRow).join('')}</div><button class="btn" type="button" id="add-survey">${t('imp.prep.add_answer')}</button>`:''}`;
    $('#add-attendance')?.addEventListener('click',()=>{$('#attendance-rows').insertAdjacentHTML('beforeend',attendanceRow());preparationDirty=true;updateAttendanceCounts();});
    $('#add-survey')?.addEventListener('click',()=>{$('#survey-rows').insertAdjacentHTML('beforeend',surveyRow());preparationDirty=true;});
    updateAttendanceCounts();
  };
  renderFields(initial);preparationDirty=false;
  $('#prep-purpose').onchange=e=>{
    if(!confirm(t('imp.prep.confirm_purpose'))){e.target.value=purpose;return;}
    purpose=e.target.value;preparationDirty=true;renderFields({text:'',location:'',attendance_rows:[],survey_rows:[]});
  };
  $('#preparation-form').oninput=()=>{preparationDirty=true;updateAttendanceCounts();};
  $('#preparation-form').onclick=e=>{const remove=e.target.closest('[data-prep-remove]');if(remove){remove.closest('[data-attendance-row],[data-survey-row]').remove();preparationDirty=true;updateAttendanceCounts();}};
  $('#preparation-form').onsubmit=async e=>{
    e.preventDefault();const status=e.submitter?.hasAttribute('data-prep-confirm')?'confirmed':'pending_review';
    const payload={text:$('#prep-text').value,location:$('#prep-location').value,attendance_rows:collectAttendance(),survey_rows:[...modal.querySelectorAll('[data-survey-row]')].map(row=>({question:row.querySelector('[data-question]').value,answer:row.querySelector('[data-answer]').value,response_ref:row.querySelector('[data-response-ref]').value}))};
    await formSubmit(e.target,async()=>{activity=await api(`/files/${file.id}/preparation`,'PATCH',{purpose,payload,revision:p?.revision||0,review_status:status});preparationDirty=false;modal.close();renderWorkspace();toast(status==='confirmed'?t('imp.prep.toast_confirmed'):t('imp.prep.toast_saved'));if(status==='confirmed')extractClues(file.id,true);});
  };
  mountFilePurpose(file,purpose);
}

function activeImpactEditor(){return impactEditors.get(activity?.id);}
// Sticky writing-desk header: back control, draft title and save state stay visible while the form scrolls.
function impactSaveState(editor){
  if(editor.dirty)return {text:t('imp.desk.unsaved'),cls:'amber'};
  if(!editor.id)return {text:t('imp.desk.not_saved'),cls:'outline'};
  return activity.records.find(r=>r.id===editor.id)?.review_status==='confirmed'?{text:t('imp.desk.saved_confirmed'),cls:'green'}:{text:t('imp.desk.saved_pending'),cls:''};
}
function impactDeskBar(editor){
  const state=impactSaveState(editor);
  return `<div class="impact-desk-bar" role="region" aria-label="${t('imp.desk.region')}"><button class="btn desk-back" type="button" data-impact="back">${icon('back')} ${t('imp.desk.back')}</button><div class="desk-title"><span class="desk-eyebrow">${editor.id?t('imp.desk.edit'):t('imp.desk.new')}</span><strong id="impact-desk-title">${esc(editor.title.trim()||t('imp.desk.untitled'))}</strong></div><div class="desk-badges"><span id="impact-save-state" class="badge ${state.cls}" role="status">${state.text}</span></div><div class="desk-actions">${deskBarActions(editor)}</div></div>`;
}
// One primary action at a time: Save while there are changes, otherwise Confirm (or nothing once confirmed).
function deskBarActions(editor){
  // Drafting with AI starts from the Impact list and always makes new drafts; it never overwrites the open draft.
  const record=editor.id?activity.records.find(r=>r.id===editor.id):null,status=record?.review_status;
  if(status==='confirmed')return `<button class="btn" type="button" data-ai="example-from-record">${t('ai.add_to_library')}</button><button class="btn" type="button" data-impact="reopen">${t('common.return_to_review')}</button>`;
  return `<button class="btn ${editor.dirty||!editor.id?'primary':''}" type="submit" form="impact-form" id="desk-save">${t('imp.editor.save')}</button>${status==='integrated'?'':`<button class="btn ${editor.id&&!editor.dirty?'primary':''}" type="button" data-impact="confirm" ${!editor.id||editor.dirty?`disabled title="${t(editor.id?'imp.editor.confirm_save_first':'imp.editor.confirm_new_first')}"`:''}>${t('imp.editor.confirm')}</button>`}`;
}
function paintImpactSaveState(){
  const editor=activeImpactEditor(),el=$('#impact-save-state');if(!editor||!el)return;
  const state=impactSaveState(editor);el.textContent=state.text;el.className=`badge ${state.cls}`;
}
// Writing desk URLs: #activity/<id>/impact/draft/<record_id> or .../impact/new. Browser Back returns to the list.
function impactDeskHash(editor){return `#activity/${activity.id}/impact/${editor.id?'draft/'+editor.id:'new'}`;}
function impactListHash(){return `#activity/${activity.id}/impact`;}
function impactHashTarget(hash=location.hash){
  const p=hash.replace(/^#/,'').split('/');
  if(p[0]!=='activity'||p[2]!=='impact')return null;
  if(p[3]==='new')return {activityId:p[1],key:'new'};
  if(p[3]==='draft'&&p[4])return {activityId:p[1],key:decodeURIComponent(p[4])};
  return null;
}
const impactEditorKey=editor=>editor?(editor.id||'new'):null;
let impactPushNext=false,impactOpening=false;
function impactPanel(){const editor=activeImpactEditor();return editor?`<div class="panel impact-desk">${impactEditorPanel(editor)}</div>`:'';}
// Source tree: file › Data category › question/column › source. Impact records are never sources.
function sourceTree(visible){
  const categories=Object.keys(definitions).filter(c=>c!=='impact'),files=new Map();
  const fileOrder=[...activity.files.map(f=>f.id),'_none'];
  for(const s of visible){
    const g=s.group||{file_id:s.file_id,category:'observations',column:'other',column_label:t('imp.tree.other_sources')};
    const fileKey=g.file_id&&activity.files.some(f=>f.id===g.file_id)?g.file_id:'_none';
    if(!files.has(fileKey))files.set(fileKey,{id:'f:'+fileKey,label:fileKey==='_none'?t('imp.tree.no_file'):activity.files.find(f=>f.id===fileKey).name,depth:0,children:new Map()});
    const file=files.get(fileKey),category=categories.includes(g.category)?g.category:'observations';
    if(!file.children.has(category))file.children.set(category,{id:`${file.id}|c:${category}`,label:label(category),depth:1,order:categories.indexOf(category),children:new Map()});
    const node=file.children.get(category),column=g.column||'other';
    if(!node.children.has(column))node.children.set(column,{id:`${node.id}|q:${column}`,label:g.column_label||t('imp.tree.sources'),depth:2,sources:[]});
    node.children.get(column).sources.push(s);
  }
  return [...files.values()].sort((a,b)=>fileOrder.indexOf(a.id.slice(2))-fileOrder.indexOf(b.id.slice(2))).map(file=>({...file,children:[...file.children.values()].sort((a,b)=>a.order-b.order).map(c=>({...c,children:[...c.children.values()]}))}));
}
function nodeKeys(node){return node.sources?node.sources.map(s=>s.key):node.children.flatMap(nodeKeys);}
// ---- Writing desk: one editor. The text keeps [n] markers; in the editor they are clickable chips.
// editor.selected is the citation list in number order ([1] = first). Sources that are no longer referenced in the
// text stay listed under "not cited in the text" until removed, so nothing is dropped silently.
const DESK_SENTENCE=/[^\n]+?(?:[。！？!?]+[」』”"]*|\.(?=\s|\[|$)|(?=\n|$))(?:[ \t]*\[\d+\])*/g;
const deskKeys=editor=>[...editor.selected.keys()];
const deskNorm=text=>String(text||'').replace(/\s+/g,'');
function deskNumbers(text){const out=new Set();for(const n of String(text||'').replace(/(\d),(?=\d{3})/g,'$1').match(/\d+(?:\.\d+)?/g)||[])out.add(n.endsWith('.0')?n.slice(0,-2):n);return out;}
function deskQuotes(text){return [...String(text||'').matchAll(/「([^」]{2,})」|“([^”]{2,})”/g)].map(m=>m[1]||m[2]);}
function deskSourceText(editor,key){return (editor.selected.get(key)||editor.sources.find(s=>s.key===key)||{}).text||'';}
function deskReferenced(editor){
  const keys=deskKeys(editor),used=new Set();
  for(const m of (editor.fields.evaluation_notes||'').matchAll(/\[(\d+)\]/g)){const k=keys[Number(m[1])-1];if(k)used.add(k);}
  return used;
}
// Numbers follow first appearance in the text; unreferenced sources keep the numbers after them.
function deskRenumber(editor){
  const text=editor.fields.evaluation_notes||'',keys=deskKeys(editor),order=[];
  for(const m of text.matchAll(/\[(\d+)\]/g)){const k=keys[Number(m[1])-1];if(k&&!order.includes(k))order.push(k);}
  const all=[...order,...keys.filter(k=>!order.includes(k))];
  editor.fields.evaluation_notes=text.replace(/\[(\d+)\]/g,(m,n)=>keys[Number(n)-1]?`[${all.indexOf(keys[Number(n)-1])+1}]`:m);
  editor.selected=new Map(all.map(k=>[k,editor.selected.get(k)]));
}
function deskAiSentence(editor,plain){const ai=aiRecord(editor)?.ai_draft;return ai?.sentences?.find(s=>deskNorm(s.text)===deskNorm(plain))||null;}
// Program checks on the current text (they follow every edit): citation present, quotes verbatim in a cited source,
// numbers present in a cited source. Unchanged AI sentences also keep the AI-time checks (basis, rewrite size).
function deskCheck(editor){
  const text=editor.fields.evaluation_notes||'',keys=deskKeys(editor),out=[];
  for(const m of text.matchAll(DESK_SENTENCE)){
    const raw=m[0];if(!raw.trim())continue;
    const nums=[...raw.matchAll(/\[(\d+)\]/g)].map(x=>Number(x[1])),cited=[...new Set(nums.map(n=>keys[n-1]).filter(Boolean))];
    const plain=raw.replace(/\s*\[\d+\]/g,'').trim(),messages=[],fixes=[],ai=deskAiSentence(editor,plain);
    if(nums.some(n=>!keys[n-1]))messages.push(t('desk.check.unknown_number'));
    if(!cited.length&&deskNorm(plain).length>8)messages.push(t('desk.check.uncited'));
    if(cited.length){
      const joined=cited.map(k=>deskNorm(deskSourceText(editor,k))).join('\n');
      for(const q of deskQuotes(plain)){
        if(joined.includes(deskNorm(q)))continue;
        messages.push(t('desk.check.quote',{quote:q.slice(0,30)}));
        // Suggest the source that does contain the quote word for word (never changed without a click).
        const found=deskNorm(q).length>=4?editor.sources.find(s=>!cited.includes(s.key)&&deskNorm(s.text).includes(deskNorm(q))):null;
        if(found)fixes.push({quote:q,key:found.key,location:found.location||found.title});
      }
      const known=new Set(cited.flatMap(k=>[...deskNumbers(deskSourceText(editor,k))]));
      const missing=[...deskNumbers(plain)].filter(n=>!known.has(n));
      if(missing.length)messages.push(t('desk.check.numbers',{numbers:missing.join(', ')}));
    }
    // AI-time checks only still apply while the sentence cites exactly what the AI cited.
    const sameCites=ai&&ai.keys?.length===cited.length&&ai.keys.every(k=>cited.includes(k));
    if(sameCites)(ai.flags||[]).forEach((flag,i)=>{if(['basis_not_found','large_rewrite','example_cited','unknown_labels'].includes(flag)&&ai.messages?.[i])messages.push(ai.messages[i]);});
    out.push({start:m.index,end:m.index+raw.length,raw,plain,cited,messages,fixes,ai,error:ai?.severity==='error'});
  }
  return out;
}
function deskProseHtml(editor,checks){
  const text=editor.fields.evaluation_notes||'',keys=deskKeys(editor);let html='',pos=0;
  const chip=n=>keys[n-1]?`<span class="cite-chip" contenteditable="false" data-cite-n="${n}" role="button" tabindex="0" aria-label="${t('ai.view.citation',{n})}">${n}</span>`:`[${n}]`;
  const inline=s=>esc(s).replace(/\[(\d+)\]/g,(m,n)=>chip(Number(n))).replace(/\n/g,'<br>');
  checks.forEach((c,i)=>{html+=inline(text.slice(pos,c.start));const body=inline(c.raw);html+=c.messages.length?`<span class="desk-s ${c.error?'error':'warn'}" data-desk-s="${i}">${body}</span>`:body;pos=c.end;});
  return html+inline(text.slice(pos));
}
// Editor DOM → text with [n] markers (chips become markers, <br> and blocks become new lines).
function deskSerialize(root){
  let out='';
  const walk=node=>{for(const n of node.childNodes){
    if(n.nodeType===3){out+=n.textContent.replace(/ /g,' ');continue;}
    if(n.nodeType!==1)continue;
    if(n.dataset?.citeN){out+=`[${n.dataset.citeN}]`;continue;}
    if(n.tagName==='BR'){if(!(n.parentNode!==root&&n.parentNode.childNodes.length===1))out+='\n';continue;}
    if(/^(DIV|P)$/.test(n.tagName)&&out&&!out.endsWith('\n'))out+='\n';
    walk(n);
  }};
  walk(root);return out;
}
function deskCaretOffset(prose){
  const sel=getSelection();if(!sel.rangeCount||!prose.contains(sel.anchorNode))return null;
  const r=document.createRange();r.setStart(prose,0);const end=sel.getRangeAt(0);r.setEnd(end.endContainer,end.endOffset);
  const box=document.createElement('div');box.appendChild(r.cloneContents());return deskSerialize(box).length;
}
const DESK_KINDS=[[k=>k.startsWith('audio:'),'ai.pop.audio','錄音逐字稿'],[k=>k.startsWith('stats:'),'ai.pop.stats','問卷'],[k=>/^(response|survey):/.test(k),'ai.pop.answer','問卷'],[k=>k.startsWith('summary:activity:'),'ai.pop.summary','活動紀錄'],[k=>k.startsWith('summary:'),'ai.pop.summary','問卷'],[k=>k.startsWith('file:'),'ai.pop.document','文件資料'],[k=>k.startsWith('attendance:'),'ai.pop.attendance','出席紀錄']];
function deskKind(s){return DESK_KINDS.find(([test])=>test(s.key||''))||[null,'ai.pop.record','活動紀錄'];}
// The real evaluation method from the cited source kinds (report text, Traditional Chinese like the AI output).
function deskMethod(editor){return [...new Set(deskKeys(editor).map(k=>deskKind(editor.selected.get(k)||{key:k})[2]))].join('、');}
function reviewCitationLinks(source){
  const ids=new Set(source.review_ids||[]);
  const rows=activity.records.filter(r=>ids.has(r.id)&&r.review_status!=='confirmed');
  if(rows.length)return `<div class="citation-review"><small>${t(source.purpose==='summary'||source.purpose==='statistics'?'desk.pending_rows':'desk.pending_one')}</small>${rows.map(r=>`<button type="button" class="btn small" data-impact="review-row" data-id="${esc(r.id)}">${t('desk.review_row')} · ${esc(r.title)}</button>`).join('')}</div>`;
  return source.file_id?`<button type="button" class="btn small citation-review" data-impact="review-file" data-id="${esc(source.file_id)}">${t('desk.review_file')}</button>`:'';
}
async function syncReviewedSources(editor){
  if(editor!==activeImpactEditor())return;
  try{
    const result=await api(`/activities/${editor.activityId}/impact-sources`);
    if(editor!==activeImpactEditor())return;
    editor.sources=result.sources.map(shownUnit);
    let synced=false;
    for(const [key,old] of editor.selected){
      const now=editor.sources.find(s=>s.key===key);
      if(now?.review_status==='confirmed'&&old.review_status!=='confirmed'&&
        (now.raw_text??now.text)===(old.raw_text??old.text)&&now.title===old.title&&now.location===old.location){
        editor.selected.set(key,now);
        synced=true;
      }
    }
    if(synced){deskDirty(editor);toast(t('desk.synced'));}
    deskRefresh(editor);
  }catch(error){toast(error.message);}
}
function deskCitedHtml(editor){
  const used=deskReferenced(editor),keys=deskKeys(editor);
  const item=(k,i)=>{
    const s=editor.selected.get(k),current=editor.sources.find(x=>x.key===k),stale=!current||current.fingerprint!==s.fingerprint;
    return `<li class="cite-item"><button type="button" class="cite-item-main" data-cite-key="${esc(k)}"><span class="cite-chip">${i+1}</span><span><strong>${esc(t(deskKind(s)[1]))}</strong><small>${esc(s.location||s.title||'')}</small></span></button>${stale?`<p class="warning-text">${t('imp.cite.stale')} ${t('desk.refresh_help')}${current?` <button type="button" class="text-link" data-impact="refresh-citation" data-key="${esc(k)}">${t('imp.cite.use_current')}</button>`:''}</p>`:''}${current&&current.review_status!=='confirmed'?`<p class="warning-text">${t('imp.cite.unconfirmed')}</p>${reviewCitationLinks(current)}`:''}<div class="cite-item-actions">${used.has(k)?'':`<button type="button" class="btn small" data-impact="insert-source" data-key="${esc(k)}">${t('desk.insert')}</button>`}<button type="button" class="btn small" data-impact="remove-citation" data-key="${esc(k)}" aria-label="${t('desk.remove_source',{n:i+1})}">${t('common.remove')}</button></div></li>`;
  };
  const cited=keys.map((k,i)=>[k,i]).filter(([k])=>used.has(k)),unused=keys.map((k,i)=>[k,i]).filter(([k])=>!used.has(k));
  return `<h3>${t('desk.cited_title')} <span class="count">${cited.length}</span></h3>${cited.length?`<ul class="cite-list">${cited.map(([k,i])=>item(k,i)).join('')}</ul>`:`<p class="helper">${t('desk.cited_none')}</p>`}${unused.length?`<h4 class="cite-sub">${t('desk.not_in_text')}</h4><ul class="cite-list">${unused.map(([k,i])=>item(k,i)).join('')}</ul>`:''}<button type="button" class="btn add-source" data-impact="add-source">＋ ${t('desk.add_source')}</button><p class="helper">${t('desk.add_source_help')}</p>`;
}
function deskChecksHtml(checks){
  const flagged=checks.map((c,i)=>[c,i]).filter(([c])=>c.messages.length);
  return flagged.length?`<ul class="desk-checks">${flagged.map(([c,i])=>`<li><button type="button" class="text-link" data-desk-open="${i}">${t('desk.check_item',{n:i+1})}</button> ${esc(c.messages[0])}${c.fixes.length?` <span class="badge green">${t('desk.fix.available')}</span>`:''}</li>`).join('')}</ul>`:'';
}
// Contradictions the AI reported between pieces of evidence (it must not silently pick one side).
// Contradictions around this draft: (a) open data conflicts (program rules, conflicts.py) that touch a cited source —
// reliable, no AI needed; (b) contradictions the AI itself reported. The AI must not silently pick one side.
function deskOpenConflicts(editor){
  const cited=deskKeys(editor).map(k=>editor.selected.get(k)||editor.sources.find(s=>s.key===k)).filter(Boolean);
  const records=new Set(cited.filter(s=>s.key.startsWith('record:')).map(s=>s.key.slice(7))),files=new Set(cited.map(s=>s.file_id).filter(Boolean));
  // Program summaries (summary:<file|activity>:<category>) stand for every record of that category they add up.
  for(const s of cited){const m=/^summary:([^:]+):(\w+)$/.exec(s.key);if(m)activity.records.filter(r=>r.category===m[2]&&(m[1]==='activity'?!r.source?.file_id:r.source?.file_id===m[1])).forEach(r=>records.add(r.id));}
  return (activity.conflicts||[]).filter(c=>c.open&&c.items.some(i=>(i.ref.record_id&&records.has(i.ref.record_id))||(i.ref.clue_id&&i.file_id&&files.has(i.file_id))));
}
function deskAiConflictsHtml(editor){
  const reported=aiRecord(editor)?.ai_draft?.conflicts||[],open=deskOpenConflicts(editor),keys=deskKeys(editor);
  if(!reported.length&&!open.length)return '';
  const ref=k=>{const n=keys.indexOf(k)+1,s=editor.sources.find(x=>x.key===k)||editor.selected.get(k);return n?`<span class="cite-chip" data-cite-key="${esc(k)}" role="button" tabindex="0">${n}</span>`:`<button type="button" class="text-link" data-cite-key="${esc(k)}">${esc(s?.location||s?.title||k)}</button>`;};
  return `<div class="desk-ai-conflicts">${open.length?`<strong>${t('desk.open_conflicts',{n:open.length})}</strong><ul>${open.map(c=>`<li>${esc(c.message)}</li>`).join('')}</ul><a class="text-link" href="#activity/${activity.id}/review" data-desk-review>${t('slide.go_review')}</a>`:''}${reported.length?`<strong>${t('desk.ai_conflicts')}</strong><ul>${reported.map(c=>`<li>${esc(c.description)} ${c.keys.map(ref).join(' ')}</li>`).join('')}</ul>`:''}<p class="helper">${t('desk.ai_conflicts_help')}</p></div>`;
}
document.addEventListener('click',e=>{if(e.target.closest('[data-desk-review]'))reviewQueue='conflict';},true);
function deskPaintActions(editor){
  const save=$('#desk-save'),conf=$('.impact-desk-bar [data-impact="confirm"]');
  if(save)save.classList.toggle('primary',editor.dirty||!editor.id);
  if(conf){conf.disabled=!editor.id||editor.dirty;conf.classList.toggle('primary',!!editor.id&&!editor.dirty);}
}
// Sentence review is local until the user approves one masked comparison.
function sentenceReview(editor){
  const root=$('#sentence-review');
  if(!root)return;
  const tr=topicText,keys=deskKeys(editor),checks=editor.checks.filter(c=>c.plain);
  const state=editor.sentenceReview??={index:0,results:new Map()};
  const signature=JSON.stringify([editor.fields.evaluation_notes,editor.version,editor.dirty,keys.map(k=>[k,editor.selected.get(k).fingerprint])]);
  if(root.reviewSignature===signature)return;
  root.reviewSignature=signature;
  if(state.signature!==signature){
    state.signature=signature;
    state.results.clear();
  }
  root.hidden=!checks.length;
  if(!checks.length){root.innerHTML='';return;}
  const current=new Map(editor.sources.map(s=>[s.key,s]));
  const stale=k=>current.get(k)?.fingerprint!==editor.selected.get(k)?.fingerprint||!current.has(k);
  function hints(c){
    const notes=[...c.messages];
    if(!c.cited.length&&!notes.length)notes.push(tr('這句尚未標示來源。','No source cited for this sentence.'));
    if(c.cited.some(stale))notes.push(t('imp.cite.stale'));
    if(c.cited.some(k=>!stale(k)&&current.get(k).review_status!=='confirmed'))notes.push(t('imp.cite.unconfirmed'));
    if(c.cited.length===1&&/(普遍|大多數|大部分|所有人|全體|每一位|\b(?:all participants|most participants|everyone)\b)/i.test(c.plain)){
      notes.push(tr('這句描述整體情況。請確認來源涵蓋的人數與比例。','Check the sample size and proportion before generalizing.'));
    }
    return [...new Set(notes)];
  }
  const flags=checks.map(hints),n=flags.filter(f=>f.length).length;
  state.index=Math.min(state.index,checks.length-1);
  root.innerHTML=`<div class="sr-head"><h3>${tr('逐句查核','Sentence review')}</h3><small>${tr('共 '+checks.length+' 句 · '+n+' 句需留意',checks.length+' sentences · '+n+' to review')}</small></div>
    <div class="sr-tabs" role="group" aria-label="${tr('選擇句子','Select sentence')}">${checks.map((c,i)=>`<button type="button" data-sentence="${i}" aria-label="${tr('第 '+(i+1)+' 句','Sentence '+(i+1))}${flags[i].length?' · '+tr('需留意','Check'):''}">${i+1}${flags[i].length?' !':''}</button>`).join('')}</div>
    <div class="sr-body"></div>`;
  const body=root.querySelector('.sr-body');
  function show(index){
    state.index=index;
    root.querySelectorAll('[data-sentence]').forEach(b=>b.setAttribute('aria-pressed',String(+b.dataset.sentence===index)));
    const c=checks[index],warnings=flags[index];
    body.innerHTML=`<div class="sr-claim"><span>${esc(c.plain)}</span><button type="button" class="btn small" data-locate>${tr('回到這句','Locate')}</button></div>
      ${warnings.length?`<ul class="sr-warnings">${warnings.map(w=>`<li>${esc(w)}</li>`).join('')}</ul>`:''}
      ${c.cited.length?'':`<button type="button" class="btn small" data-impact="add-source">${t('desk.add_source')}</button>`}
      ${c.cited.map((k,j)=>{
        const s=editor.selected.get(k),text=s.raw_text??s.text??'';
        const blocked=stale(k)||s.review_status!=='confirmed'||current.get(k)?.review_status!=='confirmed';
        const reason=blocked?tr('請先更新或確認來源。','Refresh or confirm this source first.'):
          !editor.id||editor.dirty?tr('儲存草稿後可用 AI 比對。','Save this draft to compare with AI.'):
          activity.ai_mode==='offline'?tr('離線模式','Offline mode'):
          c.plain.length<4||c.plain.length>500||text.length<4?tr('句子或原文長度不適合 AI 比對。','Text length is outside the comparison limits.'):'';
        return `<section class="sr-pair"><div class="sr-source"><strong>${tr('來源','Source')} [${keys.indexOf(k)+1}]</strong> ${esc(s.location||s.title)}</div>
          <blockquote>${esc(s.text||text)}</blockquote>
          ${reason?`<small>${reason}</small>`:`${text.length>1800?`<label>${tr('選取連續原文，最多 1,800 字元','Choose a continuous passage up to 1,800 characters')}<textarea rows="3" data-excerpt>${esc(text.slice(0,1800))}</textarea></label>`:''}
          <button type="button" class="btn small" data-sr-preview="${j}">${tr('預覽 AI 比對內容','Preview AI comparison')}</button>`}
          <div class="sr-response" aria-live="polite">${state.results.get(index+':'+j)||''}</div></section>`;
      }).join('')}`;
  }
  show(state.index);
  root.onclick=async event=>{
    const b=event.target.closest('button');if(!b)return;
    if(b.hasAttribute('data-sentence')){show(Number(b.dataset.sentence));return;}
    const c=checks[state.index];
    if(b.hasAttribute('data-locate')){
      const prose=$('#impact-prose'),walker=document.createTreeWalker(prose,NodeFilter.SHOW_TEXT);
      let offset=c.start+c.raw.indexOf(c.plain[0]),node;
      while((node=walker.nextNode())){
        if(node.parentElement.closest('[data-cite-n]'))continue;
        const range=document.createRange();range.setStart(prose,0);range.setEnd(node,0);
        const box=document.createElement('div');box.append(range.cloneContents());
        const start=deskSerialize(box).length;
        if(start<=offset&&offset<start+node.length){
          prose.focus();getSelection().collapse(node,offset-start);editor.caretOffset=offset;
          prose.scrollIntoView({block:'center'});break;
        }
      }
      return;
    }
    if(!b.hasAttribute('data-sr-preview'))return;
    const indexOfSentence=state.index,j=Number(b.dataset.srPreview),k=c.cited[j],s=editor.selected.get(k);
    const section=b.closest('.sr-pair'),output=section.querySelector('.sr-response');
    const excerpt=section.querySelector('[data-excerpt]');
    const args={outcome:editor.id,key:k,fingerprint:s.fingerprint,claim:editor.fields.evaluation_notes.includes(c.plain)?c.plain:c.raw.trim(),
      passage:excerpt?excerpt.value.trim():(s.raw_text??s.text).trim()};
    const base='/activities/'+editor.activityId+'/claim-',resultKey=state.index+':'+j;
    const valid=()=>b.isConnected&&root.reviewSignature===signature&&!editor.dirty&&activeImpactEditor()===editor;
    b.disabled=true;
    try{
      const preview=await api(base+'preview','POST',args);
      if(!valid())return;
      output.innerHTML=`<div class="sr-preview"><strong>${tr('確認送至 OpenAI 的文字','Review text for OpenAI')}</strong><p>${esc(preview.claim)}</p><blockquote>${esc(preview.passage)}</blockquote>
        <div class="actions"><button type="button" class="btn small" data-no>${t('common.cancel')}</button><button type="button" class="btn small primary" data-yes>${tr('送出這一組','Send this pair')}</button></div></div>`;
      output.querySelector('[data-no]').onclick=()=>{output.innerHTML=state.results.get(resultKey)||'';b.disabled=false;};
      output.querySelector('[data-yes]').onclick=async()=>{
        if(!valid())return;
        output.textContent=tr('比對中…','Checking…');
        try{
          const r=await api(base+'review','POST',{...args,preview,consent:true});
          if(state.signature!==signature||editor.dirty)return;
          const labels={related:tr('這段原文有直接佐證','Direct support in this passage'),narrower:tr('敘述可能超出原文範圍','Claim may exceed this passage'),contrary:tr('敘述與原文可能矛盾','Possible contradiction'),abstain:tr('僅憑這段原文無法判定','Inconclusive from this passage')};
          const result=`<div class="sr-verdict ${r.finding==='related'?'sr-related':''}"><strong>AI · ${labels[r.finding]||labels.abstain}</strong>${r.quote?`<blockquote>${esc(r.quote)}</blockquote><p>${esc(r.question)}</p>`:''}</div>`;
          state.results.set(resultKey,result);
          if(valid())output.innerHTML=result;
          else if(root.isConnected&&state.index===indexOfSentence)show(state.index);
        }catch(e){if(valid())output.textContent=e.message;}
        finally{b.disabled=false;}
      };
    }catch(e){if(valid()){output.textContent=e.message;b.disabled=false;}}
  };
}

function deskRefresh(editor){
  const checks=editor.checks=deskCheck(editor);
  const prose=$('#impact-prose');if(prose)prose.innerHTML=deskProseHtml(editor,checks);
  const panel=$('#impact-cited');if(panel)panel.innerHTML=deskCitedHtml(editor);
  sentenceReview(editor);
  const list=$('#desk-checks');if(list)list.innerHTML=deskChecksHtml(checks);
  const found=$('#desk-ai-conflicts');if(found)found.innerHTML=deskAiConflictsHtml(editor);
  const count=$('#desk-check-count'),n=checks.filter(c=>c.messages.length).length;if(count){count.hidden=!n;count.textContent=t('ai.view.to_check',{n});}
  paintImpactSaveState();deskPaintActions(editor);
}
function deskDirty(editor){editor.dirty=true;paintImpactSaveState();deskPaintActions(editor);deskDraftSchedule(editor);}
// Writing-desk drafts: an edited Impact (or a new one) is kept in this browser until it is saved, so leaving the desk,
// reloading or closing the tab never loses it; opening the same Impact again offers it back.
const DESK_DRAFT='fieldnote-desk:';
let deskDraftTimer=null;
const deskDraftKey=(aid,id)=>`${DESK_DRAFT}${aid}:${id||'new'}`;
function deskDraftWrite(editor){
  clearTimeout(deskDraftTimer);deskDraftTimer=null;if(!editor?.dirty)return;
  try{localStorage.setItem(deskDraftKey(editor.activityId,editor.id),JSON.stringify({saved_at:new Date().toISOString(),version:editor.version,
    title:editor.title,fields:editor.fields,selected:[...editor.selected]}));}catch(_){}
}
function deskDraftSchedule(editor){clearTimeout(deskDraftTimer);deskDraftTimer=setTimeout(()=>deskDraftWrite(editor),500);}
function deskDraftRemove(aid,id){try{localStorage.removeItem(deskDraftKey(aid,id));}catch(_){}}
window.addEventListener('pagehide',()=>{if(deskDraftTimer)deskDraftWrite(activeImpactEditor());});
function deskInsertSource(editor,key){
  const source=editor.selected.get(key)||editor.sources.find(s=>s.key===key);if(!source)return;
  if(!editor.selected.has(key))editor.selected.set(key,source);
  const n=deskKeys(editor).indexOf(key)+1,text=editor.fields.evaluation_notes||'',at=Math.min(editor.caretOffset??text.length,text.length);
  editor.fields.evaluation_notes=text.slice(0,at)+`[${n}]`+text.slice(at);editor.caretOffset=at+String(n).length+2;
  deskRenumber(editor);deskDirty(editor);deskRefresh(editor);
}
function deskRemoveSource(editor,key){
  const n=deskKeys(editor).indexOf(key)+1;if(!n)return;
  editor.fields.evaluation_notes=(editor.fields.evaluation_notes||'').replace(/\s*\[(\d+)\]/g,(m,x)=>Number(x)===n?'':Number(x)>n?m.replace(x,String(Number(x)-1)):m);
  editor.selected.delete(key);deskRenumber(editor);deskDirty(editor);deskRefresh(editor);
}
// "Re-cite": keep the sentence's citations that contain one of its quotes, drop the others, add the suggested source.
function deskApplyFix(editor,i,j){
  const c=editor.checks?.[i],fix=c?.fixes[j];if(!fix)return;
  if(!editor.selected.has(fix.key))editor.selected.set(fix.key,editor.sources.find(s=>s.key===fix.key));
  const keys=deskKeys(editor),quotes=deskQuotes(c.plain).map(deskNorm);
  const keep=c.cited.filter(k=>quotes.some(q=>deskNorm(deskSourceText(editor,k)).includes(q)));
  const text=editor.fields.evaluation_notes||'',body=c.raw.replace(/\s*\[\d+\]/g,'');
  editor.fields.evaluation_notes=text.slice(0,c.start)+body+[...keep,fix.key].map(k=>`[${keys.indexOf(k)+1}]`).join('')+text.slice(c.end);
  deskRenumber(editor);deskDirty(editor);deskRefresh(editor);toast(t('desk.fix.done'));
}
function deskFlagPopover(editor,i){
  const c=editor.checks[i];
  return `<div class="ai-pop-head"><strong>${c.error?t('ai.pop.error'):t('ai.pop.check')}</strong><button class="close-btn" type="button" data-ai-close aria-label="${t('common.close')}">×</button></div><ul class="ai-pop-flags">${c.messages.map(m=>`<li>${esc(m)}</li>`).join('')}</ul>${c.fixes.map((f,j)=>`<div class="desk-fix"><p>${t('desk.fix.found',{quote:esc(f.quote.slice(0,30)),location:esc(f.location)})}</p><button type="button" class="btn small primary" data-desk-fix="${i}:${j}">${t('desk.fix.recite')}</button></div>`).join('')}${c.ai?.basis?`<div class="ai-pop-basis"><span>${t('ai.pop.basis')}</span><q>${esc(c.ai.basis)}</q></div>`:''}<p class="helper">${t('ai.pop.checks_help')}</p>`;
}
function deskSourceTreeHtml(editor,query){
  const q=query.trim().toLowerCase(),keys=deskKeys(editor);
  const visible=editor.sources.filter(s=>(editor.showPending||s.review_status==='confirmed')&&(!q||`${s.title} ${s.text} ${s.location} ${s.group?.column_label||''}`.toLowerCase().includes(q)));
  if(!visible.length)return `<p class="helper">${t('imp.tree.no_match')}</p>`;
  const leaf=s=>{const n=keys.indexOf(s.key)+1;return `<li class="desk-leaf"><div><strong>${esc(s.title)}</strong><small>${esc(s.location||'')}</small><p>${esc(s.text.slice(0,200))}${s.text.length>200?'…':''}</p></div>${n?`<span class="badge outline">${t('desk.already_cited',{n})}</span>`:`<button type="button" class="btn small" data-impact="insert-source" data-key="${esc(s.key)}">${t('desk.insert')}</button>`}</li>`;};
  const node=(n,depth)=>`<details class="desk-node depth-${depth}" ${q||depth===0?'open':''}><summary>${esc(n.label)} <span class="count">${nodeKeys(n).length}</span></summary><ul>${n.sources?n.sources.map(leaf).join(''):n.children.map(c=>node(c,depth+1)).join('')}</ul></details>`;
  return sourceTree(visible).map(n=>node(n,0)).join('');
}
function deskAddSourceDialog(editor){
  openModal(t('desk.add_source'),`<p class="helper">${t('desk.add_source_dialog_help')}</p><input id="desk-source-query" type="search" placeholder="${t('imp.editor.find')}" aria-label="${t('imp.editor.find')}"><label class="inline-check"><input type="checkbox" id="desk-source-pending" ${editor.showPending?'checked':''}> ${t('imp.editor.include_pending')}</label><div id="desk-source-tree" class="desk-source-tree"></div>`);
  modal.classList.add('ai-dialog','desk-source-dialog');
  const paint=()=>{$('#desk-source-tree').innerHTML=deskSourceTreeHtml(editor,$('#desk-source-query').value);};
  bindSearchInput($('#desk-source-query'),paint);$('#desk-source-pending').onchange=e=>{editor.showPending=e.target.checked;paint();};paint();$('#desk-source-query').focus();
}
function impactEditorPanel(editor){
  const record=aiRecord(editor),ai=record?.ai_draft;
  // Older AI drafts stored the model name here; show (and save) the real method instead. The model stays in ai_draft.
  if(/^AI (草稿|整合)（/.test(editor.fields.evaluation_method||''))editor.fields.evaluation_method=deskMethod(editor);
  const badges=[ai?`<span class="badge ${ai.kind==='final'?'green':'outline'}">${ai.kind==='final'?t('ai.kind_final'):t('ai.kind_topic')}</span>`:'',ai?.topic&&ai.kind!=='final'?`<span class="badge outline">${t('ai.view.topic',{topic:esc(ai.topic)})}</span>`:'',record?.review_status==='integrated'?`<span class="badge">${t('label.integrated')}</span>`:'',`<span class="badge amber" id="desk-check-count" hidden></span>`,record?.citations_stale?`<span class="badge amber">${t('imp.list.sources_changed')}</span>`:''].join('');
  const area=(id,key,rows)=>`<textarea id="${id}" rows="${rows}" maxlength="10000">${esc(editor.fields[key]||'')}</textarea>`;
  return `${impactDeskBar(editor)}<div class="impact-editor">${panelGrip("evidence")}<section class="impact-writing"><div class="desk-meta">${badges}</div><form id="impact-form"><label for="impact-title">${t('desk.title')}</label><input id="impact-title" maxlength="180" required value="${esc(editor.title)}"><label id="impact-prose-label" for="impact-prose">${t('desk.content')} <span class="helper inline">${t('desk.content_help')}</span></label><div id="impact-prose" class="desk-prose" contenteditable="true" role="textbox" aria-multiline="true" aria-labelledby="impact-prose-label" spellcheck="false"></div><div id="desk-checks"></div><section id="sentence-review" hidden></section><div id="desk-ai-conflicts"></div><label for="impact-results">${t('label.quantitative_results')}</label>${area('impact-results','quantitative_results',2)}<label for="impact-method">${t('label.evaluation_method')}</label><input id="impact-method" maxlength="500" placeholder="${t('desk.method_placeholder')}" value="${esc(editor.fields.evaluation_method||'')}"><label for="impact-limitations">${t('label.limitations')}</label>${area('impact-limitations','limitations',2)}<p id="impact-error" class="form-error" role="alert"></p></form>${ai?.dropped?.length?`<p class="helper">${t('ai.view.dropped',{n:ai.dropped.length})}</p>`:''}${(n=>n?`<p class="helper warning-text">${t('ai.view.uncited',{n})}</p>`:'')((ai?.uncited||[]).filter(k=>!editor.selected.has(k)).length)}</section><aside class="impact-evidence" id="impact-cited"></aside></div>`;
}
// Sources and citations are shown in the reader's language (server: show_*); the originals stay for parsing.
const shownUnit=u=>u.show_title==null?u:{...u,raw_location:u.location,raw_text:u.text,title:u.show_title,location:u.show_location,text:u.show_text};
async function openImpact(record=null,{push=true}={}){
  const existing=activeImpactEditor();
  if(existing?.dirty)deskDraftWrite(existing);
  const result=await api(`/activities/${activity.id}/impact-sources`);
  const editor={activityId:activity.id,id:record?.id||null,version:record?.draft_version||0,title:record?.title||'',fields:{...record?.fields},sources:result.sources.map(shownUnit),selected:new Map((record?.citations||[]).map(c=>[c.key,shownUnit(c)])),dirty:false,showPending:false,query:'',toggled:new Set(),treeKeys:new Map()};
  if(editor.id)markImpactSeen(editor.id);
  let draft=null;try{draft=JSON.parse(localStorage.getItem(deskDraftKey(activity.id,editor.id))||'null');}catch(_){}
  if(draft){
    // A draft made on an older version of a saved Impact is out of date: it is dropped rather than overwrite newer text.
    if(draft.version===editor.version&&confirm(t('desk.draft_restore',{time:new Date(draft.saved_at).toLocaleString()}))){
      editor.title=String(draft.title||'');editor.fields={...editor.fields,...draft.fields};editor.selected=new Map(draft.selected||[]);editor.dirty=true;
    }else deskDraftRemove(activity.id,editor.id);
  }
  impactEditors.set(activity.id,editor);impactPushNext=push;renderWorkspace();impactPushNext=false;$('#impact-title')?.focus();
}
function syncImpactSelection(){const editor=activeImpactEditor();if(editor)deskRefresh(editor);}
async function saveImpact(){
  const editor=activeImpactEditor(),button=$('#desk-save');
  if(editor.saving)return;editor.saving=true;
  setButtonBusy(button,true);$('#impact-error').textContent='';
  try{
    const result=await api(editor.id?`/records/${editor.id}/impact-draft`:`/activities/${activity.id}/impact-drafts`,editor.id?'PATCH':'POST',{title:editor.title,fields:editor.fields,version:editor.version,selected_sources:[...editor.selected.values()].map(s=>({key:s.key,fingerprint:s.fingerprint}))});
    activity=result.activity;const saved=activity.records.find(r=>r.id===result.record_id);deskDraftRemove(activity.id,editor.id);deskDraftRemove(activity.id,saved.id);editor.id=saved.id;editor.version=saved.draft_version;editor.fields={...saved.fields};editor.selected=new Map(saved.citations.map(c=>[c.key,shownUnit(c)]));editor.dirty=false;
    // A new draft now has an id: move the URL to it first, so routing keeps this desk instead of opening a blank "new" one.
    if(location.hash!==impactDeskHash(editor)){history.replaceState(null,'',impactDeskHash(editor));lastRoutedHash=location.hash;}
    renderWorkspace();toast(t('imp.toast_saved'));
  }catch(error){$('#impact-error').textContent=error.message;}finally{editor.saving=false;if(button.isConnected)setButtonBusy(button,false);}
}
let deskPointerDown=false;
document.addEventListener('pointerdown',()=>{deskPointerDown=true;},true);
document.addEventListener('pointerup',()=>{deskPointerDown=false;},true);
document.addEventListener('pointercancel',()=>{deskPointerDown=false;},true);
const originalRenderWorkspace=renderWorkspace;
// Going back from a draft to the list restores the list's scroll position and marks the draft just viewed;
// opening a draft starts at the top of the desk.
let impactView=null,impactListScroll=0,impactLastViewed=null;
renderWorkspace=function(){
  const before=impactView;
  if(before==='list')impactListScroll=window.scrollY;
  originalRenderWorkspace();
  if(aiFlow&&aiFlow.aid!==activity?.id)aiFlow=null;
  if(workspacePage!=='impact'){aiFlow=null;impactView=null;return;}
  if(!syncImpactRoute())return;
  const editor=activeImpactEditor();
  impactView=aiFlow?.topics?'flow':editor?'desk':'list';
  if(impactView==='desk'){impactLastViewed=editor.id;if(before!=='desk')window.scrollTo(0,Math.max(0,main.querySelector('.impact-page').getBoundingClientRect().top+window.scrollY-12));}
  if(impactView==='list'){
    const row=impactLastViewed&&main.querySelector(`[data-impact-row="${impactLastViewed}"]`);row?.classList.add('last-viewed');
    if(before==='desk'||before==='flow')window.scrollTo(0,impactListScroll);
  }
  if(aiFlow?.topics){aiFlowSummary();return;}
  if(!editor)return;
  const prose=$('#impact-prose');deskRefresh(editor);
  for(const [id,key] of Object.entries({'impact-title':'title','impact-method':'evaluation_method','impact-results':'quantitative_results','impact-limitations':'limitations'}))document.getElementById(id).oninput=e=>{key==='title'?editor.title=e.target.value:editor.fields[key]=e.target.value;deskDirty(editor);sentenceReview(editor);if(key==='title')$('#impact-desk-title').textContent=editor.title.trim()||t('imp.desk.untitled');};
  prose.oninput=()=>{const review=$('#sentence-review');review.hidden=true;review.replaceChildren();review.reviewSignature=null;editor.fields.evaluation_notes=deskSerialize(prose);editor.caretOffset=deskCaretOffset(prose);deskDirty(editor);};
  // Checks and chip numbers refresh when leaving the text, so typing is never interrupted.
  // A button press that takes focus from the text must not have its button rebuilt under the pointer, or the click is lost:
  // then the refresh waits until the press is over.
  prose.onblur=()=>{editor.fields.evaluation_notes=deskSerialize(prose);deskRenumber(editor);
    const run=()=>{if(activeImpactEditor()===editor&&$('#impact-prose'))deskRefresh(editor);};
    if(deskPointerDown)document.addEventListener('pointerup',()=>setTimeout(run),{once:true});else run();};
  prose.onkeyup=prose.onmouseup=()=>{const at=deskCaretOffset(prose);if(at!=null)editor.caretOffset=at;};
  prose.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();document.execCommand('insertLineBreak');}};
  prose.onpaste=e=>{e.preventDefault();document.execCommand('insertText',false,e.clipboardData.getData('text/plain'));};
  $('#impact-form').onsubmit=e=>{e.preventDefault();saveImpact();};
};
// Opens the draft named in the URL (reload, Back/Forward) or keeps the URL in step with the desk. Returns false while opening.
function syncImpactRoute(){
  const target=impactHashTarget(),editor=activeImpactEditor();
  if(target&&target.activityId===activity.id){
    if(impactEditorKey(editor)!==target.key){
      if(impactOpening)return false;
      const record=target.key==='new'?null:activity.records.find(r=>r.id===target.key&&r.category==='impact');
      if(target.key!=='new'&&!record){history.replaceState(null,'',impactListHash());toast(t('imp.draft_missing'));return true;}
      if(editor){if(editor.dirty)deskDraftWrite(editor);impactEditors.delete(activity.id);}
      impactOpening=true;
      openImpact(record,{push:false}).catch(error=>toast(error.message)).finally(()=>{impactOpening=false;});
      return false;
    }
  }
  const want=editor?impactDeskHash(editor):impactListHash();
  if(location.hash!==want){
    if(impactPushNext&&editor){history.pushState(null,'',want);editor.pushed=true;}
    else history.replaceState(null,'',want);
  }
  lastRoutedHash=location.hash;
  return true;
}
// Leaving the desk by any hash change (browser Back, tabs, links) asks the same unsaved-changes question.
window.removeEventListener('hashchange',route);
window.addEventListener('hashchange',()=>{
  const editor=activeImpactEditor();
  if(editor){
    const target=impactHashTarget(),same=target&&target.activityId===activity.id&&target.key===impactEditorKey(editor);
    if(!same){
      if(editor.dirty){deskDraftWrite(editor);toast(t('desk.draft_kept'));}
      impactEditors.delete(activity.id);
    }
  }
  route();
});
function openImpactRow(row){
  const record=activity.records.find(r=>r.id===row.dataset.impactRow);
  if(record)openImpact(record).catch(error=>toast(error.message));
}
document.addEventListener('keydown',e=>{
  if(e.target.matches?.('[data-impact-row]')&&['Enter',' '].includes(e.key)){e.preventDefault();openImpactRow(e.target);}
});
document.addEventListener('click',async e=>{
  const close=e.target.closest('[data-action="close-modal"],[data-impact="prep-close"]');
  if(close&&modal.classList.contains('preparation-dialog')){
    e.preventDefault();e.stopImmediatePropagation();if(preparationDirty&&!confirm(t('imp.prep.confirm_discard')))return;preparationDirty=false;modal.close();return;
  }
  const impactRow=e.target.closest('[data-impact-row]');
  if(impactRow&&!e.target.closest('button,a,input,select,textarea,label,summary')){
    if(window.getSelection()?.toString().trim())return;
    e.stopImmediatePropagation();openImpactRow(impactRow);return;
  }
  const button=e.target.closest('[data-impact]');if(!button||button.disabled)return;
  e.preventDefault();e.stopImmediatePropagation();
  const action=button.dataset.impact,id=button.dataset.id,key=button.dataset.key;
  try{
    if(action==='prepare')prepareFile(activity.files.find(f=>f.id===id));
    if(action==='delete-draft'){deleteRecord(activity.records.find(r=>r.id===id));return;}
    if(action==='delete-file'){setButtonBusy(button,true);await confirmFileDeletion(id);}
    if(action==='delete-file-confirm'){setButtonBusy(button,true);const name=activity.files.find(f=>f.id===id)?.name||t('imp.file_fallback');activity=await api(`/files/${id}`,'DELETE');rawCache.clear();modal.close();renderWorkspace();toast(t('imp.file_deleted',{name}));return;}
    if(action==='process'){setButtonBusy(button,true);const result=await api(`/files/${id}/process`,'POST',{});$('#process-message').textContent=result.message;setButtonBusy(button,false);}
    if(action==='new'||action==='open'||action==='review-next'){setButtonBusy(button,true);await openImpact(action!=='new'?activity.records.find(r=>r.id===id):null);if(button.isConnected)setButtonBusy(button,false);}
    const editor=activeImpactEditor();
    if(action==='review-row'||action==='review-file'){
      if(editor.dirty)deskDraftWrite(editor);
      if(action==='review-row')detailDrawer(activity.records.find(r=>r.id===id));
      else prepareFile(activity.files.find(f=>f.id===id));
      modal.addEventListener('close',()=>syncReviewedSources(editor),{once:true});
      return;
    }
    if(action==='refresh-sources'){
      setButtonBusy(button,true);const result=await api(`/activities/${activity.id}/impact-sources`);editor.sources=result.sources.map(shownUnit);renderWorkspace();toast(t('imp.toast_refreshed'));
    }
    if(action==='back'){
      if(editor.dirty&&!(await askConfirm(t('imp.confirm_discard'),{ok:t('imp.leave_keep_draft')})))return;
      editor.dirty=false;
      // Return to the list entry this desk was opened from, so Back/Forward stay intuitive.
      if(editor.pushed)history.back();else location.hash=impactListHash();
    }
    if(action==='remove-citation')deskRemoveSource(editor,key);
    if(action==='refresh-citation'){editor.selected.set(key,editor.sources.find(s=>s.key===key));deskDirty(editor);deskRefresh(editor);}
    if(action==='add-source')deskAddSourceDialog(editor);
    if(action==='insert-source'){if(modal.open&&modal.classList.contains('desk-source-dialog'))modal.close();deskInsertSource(editor,key);}
    if(action==='inspect'||action==='inspect-selected'){
      const source=action==='inspect-selected'?editor.selected.get(key):editor.sources.find(s=>s.key===key);
      const sourceFile=activity.files.find(f=>f.id===source.file_id);
      openModal(t('imp.source.title'),`${sourceFile?sourceBar({file:sourceFile,name:sourceFile.name,meta:esc(source.location||t('imp.tree.original_source')),workbook:true}):source.file_id?`<p class="warning-text">${t('imp.source.file_deleted')}</p>`:`<p class="helper">${t('imp.source.record')}</p>`}<h3>${esc(source.title)}</h3><p>${esc(source.location||t('imp.tree.original_source'))} · ${esc(source.purpose)}</p>${badge(source.review_status)}<pre class="source-quote">${esc(source.text)}</pre><p class="helper">${t('imp.source.provenance')}</p>`);
    }
    if(action==='confirm'||action==='reopen'){
      if(action==='confirm'&&deskKeys(editor).some(k=>{
        const live=editor.sources.find(s=>s.key===k);
        return live?.review_status!=='confirmed'||live.fingerprint!==editor.selected.get(k).fingerprint;
      })){
        $('#impact-error').textContent=t('desk.resolve');
        const first=$('#impact-cited .warning-text');
        first?.scrollIntoView({block:'center'});
        first?.closest('li')?.querySelector('.citation-review button,button.citation-review,.text-link,.cite-item-main')?.focus({preventScroll:true});
        toast(t('desk.resolve'));return;
      }
      if(action==='confirm'&&!(await askConfirm(t('imp.confirm_reviewed'),{ok:t('imp.editor.confirm')})))return;
      setButtonBusy(button,true);activity=await api(`/records/${editor.id}/${action==='confirm'?'confirm':'reopen'}`,'POST',{});renderWorkspace();toast(action==='confirm'?t('imp.toast_confirmed'):t('imp.toast_reopened'));
    }
  }catch(error){const message=$('#impact-error')||$('#form-error');if(message)message.textContent=error.message;else toast(error.message);if(button.isConnected)setButtonBusy(button,false);}
},true);
const baseOpenModalImpact=openModal;
openModal=function(title,content){modal.classList.remove('preparation-dialog');preparationDirty=false;baseOpenModalImpact(title,content);};
modal.addEventListener('cancel',e=>{if(modal.classList.contains('preparation-dialog')&&preparationDirty&&!confirm(t('imp.prep.confirm_discard')))e.preventDefault();else preparationDirty=false;});
window.addEventListener('beforeunload',e=>{if(preparationDirty){e.preventDefault();e.returnValue='';}});
// ---- AI-assisted drafting (step 4) and integration into final impacts (step 5). Server side: impact_ai.py.
// Nothing is sent before a preview is confirmed. The browser only learns activity.ai_enabled (a boolean).
let aiTopicsCache=null,aiPending=null,aiCancel=false,aiPopoverAnchor=null,aiPreviewResult=null;
const aiKindLabels={summary:'ai.kind.summary',statistics:'ai.kind.statistics',attendance:'ai.kind.attendance',answer:'ai.kind.answer',transcript:'ai.kind.transcript',document:'ai.kind.document',record:'ai.kind.record'};
const aiModeLabels={retrieved:'ai.mode.retrieved',whole:'ai.mode.whole',whole_over_budget:'ai.mode.whole_over_budget'};
const aiModeLabel=m=>aiModeLabels[m]?t(aiModeLabels[m]):m;
function aiDisabledReason(){return activity?.ai_enabled?'':t('ai.disabled');}
function aiRecord(editor){return editor?.id?activity.records.find(r=>r.id===editor.id):null;}
function mmss(s){s=Math.floor(Number(s)||0);return `${String(Math.floor(s/60)).padStart(2,'0')}:${String(s%60).padStart(2,'0')}`;}
function colIndex(letters){let n=0;for(const c of letters)n=n*26+c.charCodeAt(0)-64;return n-1;}
const baseImpactPanel=impactPanel;
// Impact tab: a 4-step progress bar with one primary action, then the drafts grouped by role.
// Created time of a record (its "created" history event; AI drafts also carry generated_at).
function impactCreated(r){return r.history?.find(h=>h.action==='created')?.created_at||r.ai_draft?.generated_at||r.updated_at||'';}
// "New" marks: per viewer, in this browser only. The first visit to an activity marks everything already there as seen.
const IMPACT_SEEN_KEY='activity-manager-impact-seen';
function impactSeen(){
  let all={};try{all=JSON.parse(localStorage.getItem(IMPACT_SEEN_KEY)||'{}')||{};}catch{}
  if(!all[activity.id]){all[activity.id]=activity.records.filter(r=>r.category==='impact').map(r=>r.id);try{localStorage.setItem(IMPACT_SEEN_KEY,JSON.stringify(all));}catch{}}
  return new Set(all[activity.id]);
}
function markImpactSeen(id){
  let all={};try{all=JSON.parse(localStorage.getItem(IMPACT_SEEN_KEY)||'{}')||{};}catch{}
  const ids=new Set(all[activity.id]||[]);ids.add(id);all[activity.id]=[...ids];try{localStorage.setItem(IMPACT_SEEN_KEY,JSON.stringify(all));}catch{}
}
function impactGroups(){
  const records=activity.records.filter(r=>r.category==='impact'&&r.review_status!=='excluded').sort((a,b)=>impactCreated(b).localeCompare(impactCreated(a)));
  const finals=records.filter(r=>r.ai_draft?.kind==='final');
  // Drafts are written on the desk (manual source) or by AI; anything else came in from an import (e.g. questionnaire ratings).
  const drafts=records.filter(r=>!finals.includes(r)&&(r.ai_draft||r.source?.kind==='manual'));
  return {finals,drafts,imported:records.filter(r=>!finals.includes(r)&&!drafts.includes(r))};
}
function impactStep({finals,drafts}){
  const live=drafts.filter(r=>r.review_status!=='integrated');
  const pending=live.filter(r=>r.review_status!=='confirmed');
  const integrable=live.filter(r=>r.review_status==='confirmed'&&!r.citations_stale);
  const finalsPending=finals.filter(r=>r.review_status!=='confirmed');
  const reason=aiDisabledReason();
  const confirmedAny=[...live,...finals].some(r=>r.review_status==='confirmed');
  const done=[drafts.length>0||finals.length>0,drafts.length>0&&!pending.length||finals.length>0,finals.length>0,confirmedAny&&!finalsPending.length];
  let now,primary;
  if(finals.length&&finalsPending.length){now=4;primary=`<button type="button" class="btn primary" data-impact="review-next" data-id="${finalsPending[0].id}">${t('imp.step.review_final',{n:finalsPending.length})}</button>`;}
  else if(finals.length&&!integrable.length){now=5;primary=`<a class="btn primary" href="#activity/${activity.id}/report">${t('imp.step.view_report')}</a>`;}
  // Integration is optional: confirmed drafts already go into the report, so the report stays the main action.
  else if(integrable.length&&!pending.length||integrable.length&&finals.length){now=3;primary=`<button type="button" class="btn" data-ai="integrate-pick" ${reason?'disabled':''} title="${esc(reason||t('imp.step.integrate_help'))}">${t('imp.step.integrate',{n:integrable.length})}</button><a class="btn primary" href="#activity/${activity.id}/report">${t('imp.step.view_report')}</a>`;}
  else if(pending.length){now=2;primary=`<button type="button" class="btn primary" data-impact="review-next" data-id="${pending[0].id}">${t('imp.step.review',{n:pending.length})}</button>`;}
  else {now=1;primary=reason?`<button type="button" class="btn primary" data-impact="new">${icon('plus')} ${t('imp.list.new')}</button>`:`<button type="button" class="btn primary" data-ai="start-new">${t('ai.draft_with_ai')}</button>`;}
  return {now,done,primary,integrable:integrable.length,reason};
}
function impactMenu(step){
  const items=[
    step.reason?`<button type="button" role="menuitem" data-ai="start-new">${topicText('管理 AI 主題','Manage AI topics')}</button>`:step.now!==1?`<button type="button" role="menuitem" data-ai="start-new">${t('ai.draft_with_ai')}</button>`:'',
    step.now!==3?`<button type="button" role="menuitem" data-ai="integrate-pick" ${step.reason||!step.integrable?'disabled':''} title="${esc(step.reason||(!step.integrable?t('ai.integrate_first'):''))}">${t('ai.integrate_button')}</button>`:'',
    `<button type="button" role="menuitem" data-ai="examples">${t('ai.library')}</button>`];
  return `<details class="more-menu"><summary class="btn" aria-label="${t('imp.step.more')}" title="${t('imp.step.more')}">⋯</summary><div class="more-menu-list" role="menu">${items.join('')}</div></details>`;
}
function impactStepper(step){
  const names=['imp.step.1','imp.step.2','imp.step.3','imp.step.4'];
  return `<div class="impact-stepper" aria-label="${t('imp.step.aria')}"><ol>${names.map((k,i)=>{const n=i+1,state=step.done[i]&&n!==step.now?'done':n===step.now?'now':'';return `<li class="${state}" ${n===step.now?'aria-current="step"':''}><span class="step-n" aria-hidden="true">${state==='done'?'✓':n}</span><span>${t(k)}${n===3?` <small class="step-optional">${t('imp.step.optional')}</small>`:''}</span></li>`;}).join('')}</ol><div class="impact-stepper-actions">${impactMenu(step)}${!(step.now===1&&step.reason)?`<button type="button" class="btn" data-impact="new">${icon('plus')} ${t('imp.list.new')}</button>`:''}${step.primary}</div></div>`;
}
function impactRow(r,seen){
  const ai=r.ai_draft,flagged=(ai?.sentences||[]).filter(s=>s.flags.length).length,created=impactCreated(r);
  const kind=ai?.kind==='final'?t('ai.kind_final'):ai?.kind==='topic'?t('ai.list.ai_draft',{topic:esc(ai.topic)}):r.citations?t('ai.list.manual'):'';
  const sub=[kind,flagged?`<span class="warning-text">${t('ai.list.to_check',{n:flagged})}</span>`:'',r.citations_stale?`<span class="warning-text">${t('imp.list.sources_changed')}</span>`:''].filter(Boolean).join(' · ');
  return `<div class="impact-row" data-impact-row="${r.id}" tabindex="0" role="link" aria-label="${t('imp.list.open_draft',{title:esc(r.title)})}"><div class="impact-row-main"><strong>${seen&&!seen.has(r.id)?`<span class="badge new-badge">${t('imp.list.new_badge')}</span> `:''}${esc(r.title)}</strong>${sub?`<span class="subtext">${sub}</span>`:''}${impactReportNote(r)}</div><time class="impact-row-time" datetime="${esc(created)}">${created?esc(fmtDateTime(created)):''}</time>${badge(r.review_status)}<span class="impact-row-count">${r.citations?t('imp.list.citations',{n:r.citations.length}):'—'}</span><button type="button" class="btn icon-btn small impact-row-delete" data-impact="delete-draft" data-id="${r.id}" ${r.review_status==='integrated'?`disabled title="${t('imp.list.delete_integrated')}"`:`title="${t('imp.list.delete',{title:esc(r.title)})}"`} aria-label="${t('imp.list.delete',{title:esc(r.title)})}">${icon('trash')}</button><span class="impact-row-chev" aria-hidden="true">›</span></div>`;
}
// Whether an Impact record goes into the report: confirmed and not merged into a final impact (slide_report.impact).
function impactReportNote(r){
  if(r.source?.survey)return `<span class="report-note out">${t('imp.list.not_adopted')}</span>`;
  if(r.review_status==='integrated'){
    const into=(r.ai_draft?.integrated_into||[]).map(id=>activity.records.find(x=>x.id===id)?.title).filter(Boolean);
    return `<span class="report-note out">${t('imp.list.not_in_report',{titles:into.map(x=>`「${esc(x)}」`).join('、')})}</span>`;
  }
  if(r.review_status==='confirmed')return `<span class="report-note in">${t('imp.list.in_report')}</span>`;
  return `<span class="report-note later">${t('imp.list.report_after_confirm')}</span>`;
}
// Groups on the list: waiting for review, what the report uses, and drafts already merged (material).
function impactListGroups({finals,drafts}){
  const own=[...finals,...drafts];
  return {pending:own.filter(r=>!['confirmed','integrated'].includes(r.review_status)),
    report:own.filter(r=>r.review_status==='confirmed'),material:own.filter(r=>r.review_status==='integrated')};
}
function impactGroup(key,records,{open=true,note='',empty:emptyText='',seen=null}={}){
  return `<details class="panel impact-group" data-impact-group="${key}" ${open?'open':''}><summary><span class="impact-group-title">${t({pending:'imp.group.pending',report:'imp.group.report',material:'imp.group.material',imported:'imp.group.imported'}[key])}</span>${note?`<span class="muted small">${note}</span>`:''}<span class="count">${records.length}</span></summary>${records.length?records.map(r=>impactRow(r,seen)).join(''):`<p class="impact-group-empty muted">${emptyText}</p>`}</details>`;
}
impactPanel=function(){
  if(activeImpactEditor())return baseImpactPanel();
  const groups=impactGroups(),step=impactStep(groups),seen=impactSeen();
  const list=impactListGroups(groups);
  const body=groups.drafts.length||groups.finals.length||groups.imported.length?`${list.pending.length?impactGroup('pending',list.pending,{note:t('imp.group.pending_note'),seen}):''}${impactGroup('report',list.report,{note:t('imp.group.report_note'),empty:t('imp.group.report_empty'),seen})}${list.material.length?impactGroup('material',list.material,{open:false,note:t('imp.group.material_note'),seen}):''}${groups.imported.length?impactGroup('imported',groups.imported,{open:false,note:t('imp.group.imported_note')}):''}`:empty(t('imp.list.empty_title'),step.reason?t('imp.list.empty_text'):t('imp.list.empty_text_ai'));
  return `${impactStepper(step)}<div class="impact-groups">${body}</div>${step.reason?`<p class="impact-note">${esc(step.reason)}</p>`:''}`;
};
document.addEventListener('click',e=>{
  // Close the "⋯" menu after choosing an item or clicking elsewhere.
  document.querySelectorAll('details.more-menu[open]').forEach(menu=>{if(!menu.contains(e.target)||e.target.closest('[role="menuitem"]'))menu.open=false;});
},true);

// ---- popovers (citation chips and flagged sentences)
function closeAiPopover(){document.getElementById('ai-popover')?.remove();aiPopoverAnchor=null;}
function showAiPopover(anchor,html,focus=true){
  const same=aiPopoverAnchor===anchor;closeAiPopover();if(same)return;
  const pop=document.createElement('div');pop.id='ai-popover';pop.className='ai-popover';pop.setAttribute('role','dialog');pop.innerHTML=html;document.body.appendChild(pop);aiPopoverAnchor=anchor;
  const r=anchor.getBoundingClientRect(),w=Math.min(440,window.innerWidth-32);pop.style.width=w+'px';
  pop.style.left=Math.min(Math.max(16,r.left),window.innerWidth-w-16)+window.scrollX+'px';
  // Open upward when there is not enough room below the anchor, so the popover stays on screen.
  const h=pop.offsetHeight,below=window.innerHeight-r.bottom-12,above=r.top-12;
  pop.style.top=(h>below&&above>below?Math.max(8,r.top-h-6):r.bottom+6)+window.scrollY+'px';
  if(focus)pop.querySelector('button')?.focus({preventScroll:true});
}
function citationPopover(editor,sentence,key,number){
  const c=editor.selected.get(key)||editor.sources.find(s=>s.key===key);
  if(!c)return `<p class="warning-text">${t('ai.pop.gone')}</p>`;
  const current=editor.sources.find(s=>s.key===key),stale=!current||current.fingerprint!==c.fingerprint;
  const fileExists=c.file_id&&activity.files.some(f=>f.id===c.file_id),parts=(c.raw_location||c.location||'').split(' › ');
  let kind=t('ai.pop.record'),body='',actions='';
  if(c.key.startsWith('audio:')||c.group?.column==='transcript'){
    kind=t('ai.pop.audio');const start=c.start??(Number((c.key.split(':').pop()||'').split('-')[0])||0);
    body=`<p class="ai-pop-loc">${esc(c.location)}</p><blockquote>${esc(c.text)}</blockquote>`;
    if(fileExists)actions=`<audio controls preload="none" src="/api/files/${c.file_id}/content" data-ai-audio></audio><button class="btn small" type="button" data-ai-play="${Number(start)}">${t('ai.pop.play_from',{time:mmss(start)})}</button>`;
  }else if(/^(response|stats|survey):/.test(c.key)){
    kind=c.key.startsWith('stats:')?t('ai.pop.stats'):t('ai.pop.answer');
    const raw=c.raw_text||c.text,qa=raw.startsWith('Question: ')&&raw.includes('\nAnswer: ')?raw.slice(10).split('\nAnswer: '):null;
    const cell=parts[2]||'',m=/^([A-Z]+)(\d+)$/.exec(cell),col=/column ([A-Z]+)/.exec(cell);
    body=`<p class="ai-pop-loc">${esc(c.location)}${c.respondent_id?` · ${esc(c.respondent_id)}`:''}</p>${qa?`<p class="ai-pop-q">${esc(qa[0])}</p><blockquote>${esc(qa[1])}</blockquote>`:`<pre class="ai-pop-values">${esc(c.text)}</pre>`}`;
    if(fileExists&&parts[1]&&/\.xlsx$/i.test(parts[0]))actions=`<button class="btn small" type="button" data-work="raw-jump" data-id="${c.file_id}" data-sheet="${esc(parts[1])}" ${m?`data-row="${m[2]}" data-column="${colIndex(m[1])}"`:col?`data-column="${colIndex(col[1])}"`:''}>${t('ai.pop.open_workbook')}</button>`;
  }else if(c.key.startsWith('file:')){
    kind=t('ai.pop.document');body=`<p class="ai-pop-loc">${esc(c.title)}${c.location?` › ${esc(c.location)}`:''}</p><blockquote>${esc(c.text.slice(0,700))}${c.text.length>700?'…':''}</blockquote>`;
  }else{
    kind=c.key.startsWith('summary:')?t('ai.pop.summary'):c.key.startsWith('attendance:')?t('ai.pop.attendance'):t('ai.pop.record');
    body=`<p class="ai-pop-loc"><strong>${esc(c.title)}</strong>${c.location?` · ${esc(c.location)}`:''}</p><pre class="ai-pop-values">${esc(c.text)}</pre>`;
  }
  const basis=sentence.basis?`<div class="ai-pop-basis"><span>${sentence.basis_key===key?t('ai.pop.basis_here'):sentence.basis_key?t('ai.pop.basis_other'):t('ai.pop.basis_missing')}</span><q>${esc(sentence.basis)}</q></div>`:'';
  return `<div class="ai-pop-head"><strong>[${number}] ${esc(kind)}</strong>${badge(c.review_status)}<button class="close-btn" type="button" data-ai-close aria-label="${t('common.close')}">×</button></div>${stale?`<p class="warning-text">${current?t('ai.pop.changed'):t('ai.pop.unavailable')}</p>`:''}<div class="actions ai-pop-actions">${actions}<button class="btn small" type="button" data-impact="inspect-selected" data-key="${esc(key)}">${t('ai.pop.full_source')}</button></div>${body}${basis}`;
}
document.addEventListener('click',e=>{
  const pop=e.target.closest('#ai-popover'),fix=e.target.closest('[data-desk-fix]'),editor=activeImpactEditor();
  if(fix&&editor){const [i,j]=fix.dataset.deskFix.split(':').map(Number);closeAiPopover();deskApplyFix(editor,i,j);return;}
  if(pop){
    if(e.target.closest('[data-ai-close]'))closeAiPopover();
    const play=e.target.closest('[data-ai-play]');if(play){const audio=pop.querySelector('[data-ai-audio]');audio.currentTime=Number(play.dataset.aiPlay);audio.play().catch(()=>{});}
    if(e.target.closest('[data-work]'))setTimeout(closeAiPopover);
    return;
  }
  const chip=e.target.closest('#impact-prose [data-cite-n],#impact-cited [data-cite-key],#desk-ai-conflicts [data-cite-key]'),sentenceEl=e.target.closest('#impact-prose [data-desk-s]'),open=e.target.closest('[data-desk-open]');
  if(chip&&editor){
    const keys=deskKeys(editor),key=chip.dataset.citeKey||keys[Number(chip.dataset.citeN)-1],host=chip.closest('[data-desk-s]');
    if(!editor.selected.get(key)&&!editor.sources.find(s=>s.key===key))return;
    const check=host?editor.checks[Number(host.dataset.deskS)]:editor.checks?.find(c=>c.cited.includes(key));
    showAiPopover(chip,citationPopover(editor,check?.ai||{},key,keys.indexOf(key)+1));return;
  }
  // A flagged sentence opens its reasons without taking the caret away from the text.
  if(sentenceEl&&editor){showAiPopover(sentenceEl,deskFlagPopover(editor,Number(sentenceEl.dataset.deskS)),false);return;}
  if(open&&editor){const el=document.querySelector(`#impact-prose [data-desk-s="${open.dataset.deskOpen}"]`);if(el){el.scrollIntoView({block:'center'});showAiPopover(el,deskFlagPopover(editor,Number(open.dataset.deskOpen)));}return;}
  closeAiPopover();
});
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&aiPopoverAnchor){const anchor=aiPopoverAnchor;closeAiPopover();anchor.focus?.();}
  if((e.key==='Enter'||e.key===' ')&&e.target.matches?.('#impact-prose [data-cite-n]')){e.preventDefault();e.target.click();}
});
const baseOpenModalAi=openModal;
openModal=function(title,content){closeAiPopover();modal.classList.remove('ai-dialog');baseOpenModalAi(title,content);};
const baseRenderWorkspaceAi=renderWorkspace;
renderWorkspace=function(){closeAiPopover();baseRenderWorkspaceAi();};

// ---- step 4: topics (dialog) → "What will be sent" page, where the person ticks files / columns → generation with progress.
// Restore the last explicit selections for this activity. Every run makes new drafts.
let aiFlow=null,aiFlowTimer=null,aiFlowSeq=0;
async function aiTopics(){if(!aiTopicsCache)aiTopicsCache=(await api('/impact-topics')).topics;return aiTopicsCache;}
// Files › columns (question / transcript / document…) that can be ticked; each column holds source keys.
function aiFlowFiles(){
  const visible=aiFlow.sources.filter(s=>aiFlow.include_unconfirmed||s.review_status==='confirmed');
  return sourceTree(visible).map(file=>({id:file.id,label:file.label,columns:file.children.flatMap(cat=>cat.children.map(col=>({id:col.id,label:col.label,category:cat.label,keys:nodeKeys(col)})))}));
}
// Each activity remembers its own checkboxes and source columns. Project topics share definitions only.
const topicWrites=new Map();
const topicText=(zh,en)=>uiLang==='en'?en:zh;
function topicLibrary(flow){
  return [...flow.builtin,...flow.local.custom,...flow.shared];
}
function topicStatus(flow){
  if(flow!==aiFlow)return;
  for(const el of document.querySelectorAll('[data-topic-status]')){
    el.textContent=flow.error|| (flow.saving?topicText('儲存中…','Saving…'):topicText('設定已儲存','Settings saved'));
    el.classList.toggle('form-error',!!flow.error);
  }
}
function saveTopicSettings(flow=aiFlow){
  const local={...flow.local,picked:[...flow.picked],include_unconfirmed:flow.include_unconfirmed};
  const payload=JSON.stringify({local,shared:flow.shared});
  const token=flow.writeToken=Symbol();
  flow.saving=true;flow.error='';topicStatus(flow);
  const job=(topicWrites.get(flow.aid)||Promise.resolve()).then(async()=>{
    if(flow.writeToken!==token)return; // Skip superseded keystrokes while a request is in flight.
    try{
      const result=await api('/activities/'+flow.aid+'/topic-settings','PATCH',{...JSON.parse(payload),revision:flow.revision});
      flow.revision=result.revision;
      flow.error='';
    }catch(e){flow.error=topicText('未儲存。','Not saved. ')+e.message;}
  }).finally(()=>{
    if(topicWrites.get(flow.aid)===job){
      topicWrites.delete(flow.aid);flow.saving=false;topicStatus(flow);
      if(flow.error&&(!modal.open||flow!==aiFlow))toast(flow.error);
    }
  });
  topicWrites.set(flow.aid,job);
  return job;
}
async function aiStart(){
  const aid=activity.id;
  await topicWrites.get(aid);
  const [sourceData,settings,topics]=await Promise.all([api('/activities/'+aid+'/impact-sources'),api('/activities/'+aid+'/topic-settings'),aiTopics()]);
  if(activity?.id!==aid||workspacePage!=='impact')return;
  const local={custom:[],selected:[],hidden:[],draft:{},...settings.local};
  const builtin=topics.map(tp=>({...tp,id:'builtin:'+tp.name}));
  aiFlow={aid,builtin,local,shared:settings.shared,revision:settings.revision,sources:sourceData.sources,
    picked:new Set(local.picked||[]),include_unconfirmed:!!local.include_unconfirmed,topics:null,preview:null};
  const valid=new Set(topicLibrary(aiFlow).map(tp=>tp.id));
  local.selected=local.selected.filter(id=>valid.has(id)&&!local.hidden.includes(id));
  if(!settings.revision[1])local.draft.share=false;
  if(local.draft.id&&!valid.has(local.draft.id))local.draft={...local.draft,id:'',share:false};
  const columns=new Set(aiFlowFiles().flatMap(f=>f.columns.map(c=>c.id)));
  for(const id of aiFlow.picked)if(!columns.has(id))aiFlow.picked.delete(id);
  aiTopicPicker();
}
function aiTopicPicker(){
  const flow=aiFlow,local=flow.local,txt=topicText;
  let managing=false;
  openModal(t('ai.topics.title'),`<div class="topic-picker" data-no-draft>
    <p class="helper">${t('ai.topics.help')}</p>
    <div class="topic-head"><h3>${t('ai.topics.builtin')}</h3><button type="button" class="text-link" id="topic-manage"></button></div>
    <div class="topic-builtins"></div>
    <div id="topic-libraries"></div>
    <details class="ai-custom"><summary>${t('ai.topics.custom')}</summary>
      <label for="ai-custom-name">${t('ai.topics.topic')}</label><input id="ai-custom-name" maxlength="40">
      <div class="topic-head"><label for="ai-custom-query">${t('ai.topics.words')}</label><button type="button" class="text-link" data-ai="expand" ${activity.ai_enabled&&activity.ai_mode!=='offline'?'':'disabled'}>${t('ai.topics.expand')}</button></div>
      <input id="ai-custom-query" maxlength="300" placeholder="${t('ai.topics.words_placeholder')}">
      <p id="ai-expand-status" class="helper" role="status"></p>
      <div class="topic-head"><label class="inline-check" ${flow.revision[1]?'':'hidden'}><input type="checkbox" id="topic-share">${txt('專案共用','Share with project')} ${esc(activity.project?.name||'')}</label>
      <div class="actions"><button type="button" class="btn small" id="topic-clear">${txt('清除','Clear')}</button><button type="button" class="btn small" id="topic-store"></button></div></div>
    </details>
    <p class="form-error" id="form-error" role="alert"></p>
    <div class="modal-actions"><small data-topic-status role="status"></small><button class="btn" type="button" data-action="close-modal">${txt('關閉','Close')}</button><button class="btn primary" type="button" data-ai="preview">${t('ai.topics.next')}</button></div></div>`);
  modal.classList.add('ai-dialog');
  const root=modal.querySelector('.topic-picker'),editor=root.querySelector('details');
  const name=$('#ai-custom-name'),query=$('#ai-custom-query'),share=$('#topic-share'),error=$('#form-error');
  const check=tp=>`<label class="inline-check"><input type="checkbox" data-ai-topic="${esc(tp.id)}" ${local.selected.includes(tp.id)?'checked':''}><span>${esc(tp.name)}</span></label>`;
  function draw(){
    $('#topic-manage').textContent=managing?txt('完成','Done'):txt('管理顯示','Manage visibility');
    root.querySelector('.topic-builtins').innerHTML=flow.builtin.map(tp=>{
      const hidden=local.hidden.includes(tp.id);
      if(!managing)return hidden?'':check(tp);
      return `<label class="inline-check"><input type="checkbox" data-visible="${esc(tp.id)}" ${hidden?'':'checked'}>${esc(tp.name)}</label>`;
    }).join('');
    if(managing)root.querySelector('.topic-builtins').insertAdjacentHTML('afterbegin',`<small>${txt('勾選要在此活動顯示的主題','Check topics to display in this activity')}</small>`);
    $('#topic-libraries').innerHTML=[[txt('此活動的主題','Activity topics'),local.custom],[txt('專案共用主題','Project topics'),flow.shared]].map(([title,list])=>list.length?`<h3>${title}</h3>${list.map(tp=>`<div class="topic-entry"><div>${check(tp)}<small>${esc(tp.query)}</small></div><button type="button" class="text-link" data-topic-edit="${tp.id}">${t('common.edit')}</button><button type="button" class="text-link" data-topic-remove="${tp.id}">${txt('刪除','Delete')}</button></div>`).join('')}`:'').join('');
    topicStatus(flow);
  }
  const loadEditor=d=>{
    local.draft=d;
    name.value=d.name||'';query.value=d.query||'';share.checked=!!d.share;
    share.disabled=!!d.id?.startsWith('project:');
    editor.open=!!(d.id||d.name||d.query||d.share);
    editor.querySelector('summary').textContent=d.id?txt('編輯主題','Edit topic'):t('ai.topics.custom');
    $('#topic-store').textContent=d.id?txt('儲存修改','Save changes'):txt('新增並勾選','Add and select');
    $('#ai-expand-status').textContent='';error.textContent='';
  };
  loadEditor(local.draft);draw();
  $('#topic-manage').onclick=()=>{managing=!managing;draw();};
  root.oninput=e=>{
    if(![name,query,share].includes(e.target))return;
    local.draft={id:local.draft.id||'',name:name.value,query:query.value,share:share.checked};
    saveTopicSettings(flow);
  };
  root.onchange=e=>{
    const el=e.target,id=el.dataset.aiTopic||el.dataset.visible;
    if(!id)return;
    if(el.dataset.visible){
      local.hidden=local.hidden.filter(k=>k!==id);
      if(!el.checked){local.hidden.push(id);local.selected=local.selected.filter(k=>k!==id);}
    }else{
      local.selected=local.selected.filter(k=>k!==id);
      if(el.checked)local.selected.push(id);
    }
    saveTopicSettings(flow);
  };
  $('#topic-clear').onclick=()=>{loadEditor({});saveTopicSettings(flow);};
  $('#topic-libraries').onclick=async e=>{
    const {topicEdit,topicRemove}=e.target.dataset;
    const tp=topicLibrary(flow).find(x=>x.id===(topicEdit||topicRemove));if(!tp)return;
    const shared=tp.id.startsWith('project:');
    if(topicEdit){
      if((local.draft.name||local.draft.query)&&!await askConfirm(txt('捨棄編輯中的內容？','Discard the current edits?')))return;
      loadEditor({...tp,share:shared});name.focus();
    }else{
      const prompt=shared?txt('從整個專案刪除這個共用主題？既有草稿會保留。','Delete this topic across the project? Existing drafts will be kept.'):txt('刪除此主題？既有草稿會保留。','Delete this topic? Existing drafts will be kept.');
      if(!await askConfirm(tp.name+' · '+prompt,{danger:true}))return;
      if(shared)flow.shared=flow.shared.filter(x=>x!==tp);else local.custom=local.custom.filter(x=>x!==tp);
      local.selected=local.selected.filter(k=>k!==tp.id);
      if(local.draft.id===tp.id)loadEditor({});
    }
    draw();saveTopicSettings(flow);
  };
  flow.commitTopic=async()=>{
    const value=name.value.trim(),id=local.draft.id;
    if(!value){error.textContent=t('ai.expand.enter');return false;}
    if(topicLibrary(flow).some(tp=>tp.id!==id&&tp.name.toLowerCase()===value.toLowerCase())){
      error.textContent=txt('已有同名主題，請改用其他名稱。','A topic with that name already exists.');return false;
    }
    if(id&&share.checked&&!await askConfirm(txt('將修改套用至整個專案的共用主題？','Apply these changes to this project’s shared topic?')))return false;
    const promote=id?.startsWith('activity:')&&share.checked;
    const list=share.checked?flow.shared:local.custom;
    const tp={name:value,query:query.value.trim(),id:(!promote&&id)||((share.checked?'project:':'activity:')+crypto.randomUUID())};
    if(promote){
      local.custom=local.custom.filter(x=>x.id!==id);
      local.selected=local.selected.map(k=>k===id?tp.id:k);
      list.push(tp);
    }else if(id)list[list.findIndex(x=>x.id===id)]=tp;
    else{list.push(tp);local.selected.push(tp.id);}
    loadEditor({});draw();await saveTopicSettings(flow);return !flow.error;
  };
  $('#topic-store').onclick=()=>flow.commitTopic();
}
async function aiFlowFromTopics(){
  const flow=aiFlow,d=flow.local.draft;
  const original=topicLibrary(flow).find(tp=>tp.id===d.id);
  const edited=original&&(original.name!==d.name||original.query!==d.query||d.share!==d.id.startsWith('project:'));
  if((edited||(!original&&(d.name||d.query)))&&!await flow.commitTopic())return;
  const topics=topicLibrary(flow).filter(tp=>flow.local.selected.includes(tp.id)).map(({name,query})=>({name,query}));
  if(!topics.length){$('#form-error').textContent=t('ai.topics.none');return;}
  if(topics.length>10){$('#form-error').textContent=topicText('一次最多選擇 10 個主題。','Choose up to 10 topics at a time.');return;}
  await saveTopicSettings(flow);
  if(flow!==aiFlow||flow.error||!modal.open)return;
  flow.topics=topics;flow.preview=null;modal.close();window.scrollTo(0,0);renderWorkspace();
}
function aiFlowKeys(){
  const keys=new Set();for(const file of aiFlowFiles())for(const col of file.columns)if(aiFlow.picked.has(col.id))col.keys.forEach(k=>keys.add(k));
  return [...keys];
}
function aiFlowPage(){
  const files=aiFlowFiles(),picked=aiFlow.picked,count=aiFlowKeys().length;
  const fileHtml=files.map(file=>{const on=file.columns.filter(c=>picked.has(c.id)).length;return `<div class="flow-file"><label class="flow-file-row"><input type="checkbox" data-flow-file="${esc(file.id)}" ${on&&on===file.columns.length?'checked':''} ${on&&on<file.columns.length?'data-indeterminate':''}><strong>${esc(file.label)}</strong><span class="count">${t('flow.columns_picked',{on,n:file.columns.length})}</span></label><ul>${file.columns.map(c=>`<li><label class="inline-check"><input type="checkbox" data-flow-col="${esc(c.id)}" ${picked.has(c.id)?'checked':''}><span>${esc(c.label)}<small>${esc(c.category)} · ${t('flow.n_items',{n:c.keys.length})}</small></span></label></li>`).join('')}</ul></div>`;}).join('')||`<p class="helper">${t('imp.tree.no_match')}</p>`;
  return `<div class="impact-flow"><div class="impact-desk-bar"><button class="btn desk-back" type="button" data-ai="topics">${icon('back')} ${t('flow.back')}</button><div class="desk-title"><span class="desk-eyebrow">${t('flow.eyebrow')}</span><strong>${t('flow.title')}</strong></div></div><p class="flow-topics">${t('flow.topics',{n:aiFlow.topics.length,topics:esc(aiFlow.topics.map(tp=>tp.name).join('、'))})}</p><div class="flow-grid"><section class="panel flow-sources"><div class="flow-head"><h3>${t('flow.choose')}</h3><span class="flow-head-actions"><button type="button" class="text-link" data-ai="pick-all">${t('flow.select_all')}</button><button type="button" class="text-link" data-ai="pick-none">${t('flow.clear')}</button></span></div><p class="helper">${files.length?t('flow.choose_help'):t('ai.no_sources')}</p>${fileHtml}<label class="inline-check flow-pending"><input type="checkbox" id="flow-pending" ${aiFlow.include_unconfirmed?'checked':''}> ${t('imp.editor.include_pending')}</label></section><section class="panel flow-summary" id="flow-summary" aria-live="polite">${count?`<p class="helper">${t('common.loading')}</p>`:`<p class="warning-text">${t('flow.none_selected')}</p>`}</section></div><p class="form-error" id="form-error" role="alert"></p><div class="flow-foot"><small data-topic-status role="status">${esc(aiFlow.error||(aiFlow.saving?topicText("儲存中…","Saving…"):topicText("設定已儲存","Settings saved")))}</small><button type="button" class="btn" data-ai="cancel-flow">${t('common.cancel')}</button><button type="button" class="btn primary" data-ai="send" ${count&&activity.ai_enabled?'':'disabled'}>${t('ai.preview.send',{n:aiFlow.topics.length})}</button></div></div>`;
}
// Summary of what would be sent for the ticked columns (read-only preview call; nothing leaves the server).
function aiFlowSummary(){
  clearTimeout(aiFlowTimer);document.querySelectorAll('.flow-sources [data-indeterminate]').forEach(i=>{i.indeterminate=true;});
  const keys=aiFlowKeys();if(!keys.length)return;
  const seq=++aiFlowSeq,flow=aiFlow;
  aiFlowTimer=setTimeout(async()=>{
    if(flow!==aiFlow||flow.aid!==activity?.id)return;
    try{
      const p=await api(`/activities/${activity.id}/impact-generate`,'POST',{action:'preview',topics:aiFlow.topics,include_unconfirmed:aiFlow.include_unconfirmed,source_keys:keys});
      if(seq!==aiFlowSeq||!$('#flow-summary'))return;aiFlow.preview=p;
      const groups=p.groups.filter(g=>Object.keys(g.sent).length).map(g=>`<li><strong>${esc(g.file)}${g.sheet?` › ${esc(g.sheet)}`:''}</strong><span>${Object.entries(g.sent).map(([k,n])=>`${esc(aiKindLabels[k]?t(aiKindLabels[k]):k)} ${n}`).join(t('common.list_sep'))}</span></li>`).join('');
      const masked=Object.entries(p.masked).map(([k,n])=>`${esc(k)} ${n}`).join(t('common.list_sep'));
      const mode=p.topics.some(tp=>tp.mode==='retrieved')?`${t('ai.preview.retrieved_title')} ${t('ai.preview.retrieved_text',{budget:fmtNumber(p.budget)})}`:`${t('ai.preview.whole_title')} ${t('ai.preview.whole_text',{budget:fmtNumber(p.budget),chars:fmtNumber(p.chars),units:p.units_sent})}`;
      $('#flow-summary').innerHTML=`<h3>${t('ai.preview.included')}</h3><ul class="flow-groups">${groups}</ul><p class="helper">${t('flow.stats_note')}</p><p>${masked?t('flow.masked',{masked}):t('ai.preview.nothing_masked')}</p>${p.warnings.map(w=>`<p class="warning-text">${esc(w)}</p>`).join('')}<details class="flow-details"><summary>${t('flow.details')}</summary><p>${mode}</p><p class="helper">${t('ai.preview.examples',{examples:esc(p.examples.join(' · ')||t('ai.preview.examples_none'))})}</p><p class="helper">${t('flow.model',{model:esc(p.model)})}</p></details>`;
    }catch(error){if($('#flow-summary'))$('#flow-summary').innerHTML=`<p class="form-error">${esc(error.message)}</p>`;}
  },250);
}
document.addEventListener('change',e=>{
  if(!aiFlow?.topics)return;
  const col=e.target.closest('[data-flow-col]'),file=e.target.closest('[data-flow-file]');
  if(col)col.checked?aiFlow.picked.add(col.dataset.flowCol):aiFlow.picked.delete(col.dataset.flowCol);
  else if(file){const f=aiFlowFiles().find(x=>x.id===file.dataset.flowFile);for(const c of f?.columns||[])file.checked?aiFlow.picked.add(c.id):aiFlow.picked.delete(c.id);}
  else if(e.target.id==='flow-pending')aiFlow.include_unconfirmed=e.target.checked;
  else return;
  saveTopicSettings();aiFlow.preview=null;renderWorkspace();
});
function aiProgress(title,steps){
  openModal(title,`<progress id="ai-progress" max="${steps.length-1}" value="0" aria-label="${t('ai.progress.aria')}"></progress><p id="ai-progress-label" class="helper" role="status">${esc(steps[0])}</p><ol class="ai-steps">${steps.map((s,i)=>`<li data-ai-step="${i}" class="pending"><span class="ai-step-dot" aria-hidden="true"></span><span><strong>${esc(s)}</strong><small data-ai-detail></small></span></li>`).join('')}</ol><div class="modal-actions" id="ai-progress-actions"><button class="btn" type="button" data-ai="cancel">${t('ai.progress.stop')}</button></div>`);
  modal.classList.add('ai-dialog');aiCancel=false;
}
function aiStep(i,state,detail=''){
  const li=modal.querySelector(`[data-ai-step="${i}"]`);if(!li)return;
  li.className=state;if(detail)li.querySelector('[data-ai-detail]').textContent=detail;
  const done=modal.querySelectorAll('.ai-steps .done,.ai-steps .error,.ai-steps .skipped').length;$('#ai-progress').value=done;
  if(state==='running')$('#ai-progress-label').textContent=li.querySelector('strong').textContent+'…';
}
function aiFinish(html){const actions=$('#ai-progress-actions');if(actions)actions.innerHTML=html;}
async function aiRun(){
  const flow=aiFlow;
  await topicWrites.get(flow.aid);
  if(flow!==aiFlow||flow.error)return;
  const keys=aiFlowKeys();
  if(!keys.length){$('#form-error').textContent=t('flow.none_selected');return;}
  const topics=flow.topics,steps=[t('ai.run.preparing'),...topics.map((tp,i)=>t('ai.run.topic',{i:i+1,total:topics.length,name:tp.name})),t('ai.run.verifying'),t('ai.run.done')];
  aiProgress(t('ai.run.title'),steps);
  const p=flow.preview;aiStep(0,'done',p?t('ai.run.prepared',{mode:p.topics.some(tp=>tp.mode==='retrieved')?t('ai.run.mode_retrieved'):t('ai.mode.whole'),units:p.units_sent,masked:p.masked_total}):'');
  const ids=[];
  for(const [i,topic] of topics.entries()){
    if(aiCancel){aiStep(i+1,'skipped',t('ai.run.stopped'));continue;}
    aiStep(i+1,'running');
    try{
      const r=await api(`/activities/${activity.id}/impact-generate`,'POST',{action:'draft',confirmed:true,topic,source_keys:keys,include_unconfirmed:flow.include_unconfirmed});
      if(r.activity)activity=r.activity;
      if(r.saved){ids.push(r.record_id);aiStep(i+1,'done',`“${r.heading}” · ${t('ai.view.to_check',{n:r.flags})} · ${r.elapsed_s}s`);}
      else aiStep(i+1,'skipped',r.message);
    }catch(error){aiStep(i+1,'error',error.message);}
  }
  const v=steps.length-2;aiStep(v,'running');
  try{const r=await api(`/activities/${activity.id}/impact-generate`,'POST',{action:'verify',record_ids:ids});aiStep(v,'done',t('ai.run.verified',{saved:r.records.length,flagged:r.records.reduce((n,x)=>n+x.flagged,0),stale:r.records.filter(x=>x.stale).length}));}catch(error){aiStep(v,'error',error.message);}
  aiStep(v+1,'done');$('#ai-progress-label').textContent=t('ai.run.done');
  // Closing this dialog in any way shows the list with the new drafts.
  aiFlow=null;history.replaceState(null,'',impactListHash());renderWorkspace();
  aiFinish(`<button class="btn" type="button" data-ai="to-list">${t('imp.desk.back')}</button>${ids.length?`<button class="btn primary" type="button" data-ai="open-draft" data-id="${ids[0]}">${t('ai.run.open_first')}</button>`:''}`);
}
const baseImpactPanelFlow=impactPanel;
impactPanel=function(){return aiFlow?.topics?aiFlowPage():baseImpactPanelFlow();};

// ---- step 5: integrate confirmed drafts into final impacts
function aiIntegratePicker(){
  const candidates=activity.records.filter(r=>r.category==='impact'&&r.citations&&r.ai_draft?.kind!=='final'&&r.review_status!=='integrated');
  openModal(t('ai.integrate_button'),`<p class="helper">${t('ai.int.help')}</p><div class="checkbox-list">${candidates.map(r=>{const ok=r.review_status==='confirmed'&&!r.citations_stale;return `<label><input type="checkbox" data-ai-integrate="${r.id}" ${ok?'checked':'disabled'}><span><strong>${esc(r.title)}</strong> ${badge(r.review_status)}<small class="subtext">${r.ai_draft?.topic?esc(r.ai_draft.topic)+' · ':''}${t('imp.list.citations',{n:r.citations.length})}${ok?'':` · ${t('ai.int.confirm_first')}`}</small></span></label>`;}).join('')||`<p class="muted">${t('ai.int.none')}</p>`}</div><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button class="btn" type="button" data-action="close-modal">${t('common.cancel')}</button><button class="btn primary" type="button" data-ai="integrate" ${activity.ai_enabled?'':'disabled'}>${t('ai.int.send')}</button></div>`);
  modal.classList.add('ai-dialog');
}
async function aiIntegrate(){
  const ids=[...modal.querySelectorAll('[data-ai-integrate]:checked')].map(i=>i.dataset.aiIntegrate);
  if(!ids.length){$('#form-error').textContent=t('ai.int.choose');return;}
  aiProgress(t('ai.int.title'),[t('ai.int.step_collect'),t('ai.int.step_write'),t('ai.int.step_verify'),t('ai.run.done')]);
  $('#ai-progress-actions').innerHTML='';
  aiStep(0,'done',t('ai.int.collected',{n:ids.length}));aiStep(1,'running');
  let saved=[];
  try{const r=await api(`/activities/${activity.id}/impact-generate`,'POST',{action:'integrate',confirmed:true,record_ids:ids});activity=r.activity;saved=r.saved;aiStep(1,'done',`${r.results.filter(x=>x.saved).map(x=>`“${x.heading}”`).join(' · ')||t('ai.int.nothing_saved')} · ${r.elapsed_s}s`);}
  catch(error){aiStep(1,'error',error.message);}
  aiStep(2,'running');
  try{const r=await api(`/activities/${activity.id}/impact-generate`,'POST',{action:'verify',record_ids:saved});aiStep(2,'done',t('ai.int.verified',{flagged:r.records.reduce((n,x)=>n+x.flagged,0),stale:r.records.filter(x=>x.stale).length}));}catch(error){aiStep(2,'error',error.message);}
  aiStep(3,'done');$('#ai-progress-label').textContent=t('ai.run.done');renderWorkspace();
  aiFinish(`<button class="btn" type="button" data-ai="to-list">${t('imp.desk.back')}</button>${saved.length?`<button class="btn primary" type="button" data-ai="open-draft" data-id="${saved[0]}">${t('ai.int.open_first')}</button>`:''}`);
}

// ---- style example library
const aiOriginLabels={seed:'ai.origin.seed',confirmed_impact:'ai.origin.confirmed_impact',manual:'ai.origin.manual'};
async function aiExamples(data){
  const r=data||await api('/impact-examples');
  openModal(t('ai.library'),`<p class="helper">${t('ai.ex.help')}</p><ul class="ai-example-list">${r.examples.map(x=>`<li><div><strong>${esc(x.heading)}</strong><p>${esc(x.explanation)}</p><small class="subtext">${esc(aiOriginLabels[x.origin]?t(aiOriginLabels[x.origin]):x.origin)}${x.tags.length?' · '+x.tags.map(esc).join('、'):''}</small></div><button class="btn small danger-text" type="button" data-ai="example-delete" data-id="${x.id}">${t('common.delete')}</button></li>`).join('')||`<li class="muted">${t('ai.ex.none')}</li>`}</ul><form id="ai-example-form" class="ai-example-form"><h3>${t('ai.ex.add_heading')}</h3><label for="ai-ex-heading">${t('ai.ex.heading')}</label><input id="ai-ex-heading" maxlength="80" required><label for="ai-ex-text">${t('ai.ex.explanation')}</label><textarea id="ai-ex-text" maxlength="600" rows="3" required></textarea><label for="ai-ex-tags">${t('ai.ex.tags')}</label><input id="ai-ex-tags" maxlength="300"><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button class="btn" type="button" data-action="close-modal">${t('common.close')}</button><button class="btn primary" type="submit">${t('ai.ex.add')}</button></div></form>`);
  modal.classList.add('ai-dialog');
  $('#ai-example-form').onsubmit=async e=>{e.preventDefault();try{await aiExamples(await api('/impact-examples','POST',{heading:$('#ai-ex-heading').value,explanation:$('#ai-ex-text').value,tags:$('#ai-ex-tags').value}));toast(t('ai.ex.added'));}catch(error){$('#form-error').textContent=error.message;}};
}

document.addEventListener('click',async e=>{
  const button=e.target.closest('[data-ai]');if(!button||button.disabled)return;
  e.preventDefault();
  const action=button.dataset.ai,id=button.dataset.id;
  try{
    if(action==='start-new'){setButtonBusy(button,true);await aiStart();if(button.isConnected)setButtonBusy(button,false);}
    if(action==='topics')await aiTopicPicker();
    if(action==='expand'){
      const name=$('#ai-custom-name').value.trim();if(!name){$('#ai-expand-status').textContent=t('ai.expand.enter');return;}
      setButtonBusy(button,true);$('#ai-expand-status').textContent=t('ai.expand.asking');
      const input=$('#ai-custom-query'),previous=input.value;
      const r=await api('/impact-topics/expand','POST',{name});
      if(!input.isConnected||name!==$('#ai-custom-name').value.trim()||previous!==input.value){setButtonBusy(button,false);return;}
      input.value=r.query;input.dispatchEvent(new Event('input',{bubbles:true}));$('#ai-expand-status').textContent=t('ai.expand.done');setButtonBusy(button,false);
    }
    if(action==='preview')await aiFlowFromTopics();
    if(action==='cancel-flow'){aiFlow=null;renderWorkspace();}
    if(action==='pick-all'||action==='pick-none'){for(const f of aiFlowFiles())for(const c of f.columns)action==='pick-all'?aiFlow.picked.add(c.id):aiFlow.picked.delete(c.id);saveTopicSettings();aiFlow.preview=null;renderWorkspace();}
    if(action==='send')await aiRun();
    if(action==='cancel'){aiCancel=true;button.disabled=true;button.textContent=t('ai.progress.stopping');}
    if(action==='to-list'){modal.close();const editor=activeImpactEditor();if(editor?.dirty)deskDraftWrite(editor);impactEditors.delete(activity.id);renderWorkspace();}
    if(action==='open-draft'){modal.close();const editor=activeImpactEditor();if(editor)editor.dirty=false;await openImpact(activity.records.find(r=>r.id===id));}
    if(action==='integrate-pick')aiIntegratePicker();
    if(action==='integrate')await aiIntegrate();
    if(action==='examples')await aiExamples();
    if(action==='example-delete'){if(!(await askConfirm(t('ai.ex.confirm_delete'),{ok:t('common.delete'),danger:true})))return;await aiExamples(await api(`/impact-examples/${id}`,'DELETE'));}
    if(action==='example-from-record'){setButtonBusy(button,true);await api('/impact-examples','POST',{record_id:activeImpactEditor().id});setButtonBusy(button,false);toast(t('ai.ex.added_library'));}
  }catch(error){const message=$('#form-error')||$('#impact-error');if(message)message.textContent=error.message;else toast(error.message);if(button.isConnected)setButtonBusy(button,false);}
});

// ---- Clues (server: clues.py): facts quoted from confirmed transcripts / documents, compared with the records.
const clueTypes={participant_count:'clue.type.participant_count',date:'clue.type.date',sessions:'clue.type.sessions',duration_hours:'clue.type.duration_hours',staff_count:'clue.type.staff_count',staff_hours:'clue.type.staff_hours',mode:'clue.type.mode',person:'clue.type.person',organization:'clue.type.organization'};
const clueMeasures={registration:'clue.measure.registration',attendance:'clue.measure.attendance',online:'clue.measure.online',responses:'clue.measure.responses'};
const clueUnits={participant_count:'clue.unit.people',sessions:'clue.unit.sessions',duration_hours:'clue.unit.hours',staff_count:'clue.unit.people',staff_hours:'clue.unit.hours'};
function clueValue(c){
  if(c.type==='mode')return c.value_text==='online'?t('clue.mode.online'):t('clue.mode.onsite');
  if(c.value==null&&clueUnits[c.type]&&/^\d+(?:\.\d+)?–\d+(?:\.\d+)?$/.test(c.value_text||''))return `${c.approx?t('clue.about'):''}${c.value_text} ${t(clueUnits[c.type])}`;
  if(c.value!=null)return `${c.approx?t('clue.about'):''}${fmtNumber(c.value)} ${t(clueUnits[c.type])}`;
  return c.value_text;
}
// Why a clue needs checking (clues.py check_reason): value / year / measure:<word> / role:<word> / mode:<word>.
function clueCheckNote(c){
  const [reason,word='']=String(c.check_reason||(c.type==='date'?'year':'value')).split(':');
  if(reason==='measure')return t('clue.check_measure',{word:esc(word),measure:esc(t(clueMeasures[c.measure]||clueTypes[c.type]))});
  if(reason==='role')return t('clue.check_role',{word:esc(word),type:esc(t(clueTypes[c.type]))});
  if(reason==='mode')return t('clue.check_mode',{word:esc(word)});
  return t(reason==='year'?'clue.unverified_date':'clue.unverified_help',{span:esc(c.span||c.quote)});
}
function canExtractClues(file){const p=file?.preparation;return !!(activity.ai_enabled&&p?.review_status==='confirmed'&&!p.payload?.proposal_items&&!p.payload?.report_items&&!['survey','attendance'].includes(filePurpose(file)));}
function clueSection(file){
  const list=(activity.clues||[]).filter(c=>c.file_id===file.id);
  if(!list.length&&!canExtractClues(file))return '';
  const item=c=>{const convertible=c.type==='participant_count'&&['attendance','online','registration'].includes(c.measure),made=c.adoption||(c.record_id&&activity.records.some(r=>r.id===c.record_id)?{kind:'record',id:c.record_id}:null);
    return `<li><div class="clue-head"><span class="badge outline">${t(clueTypes[c.type])}${clueMeasures[c.measure]?` · ${t(clueMeasures[c.measure])}`:''}</span><strong>${esc(clueValue(c))}</strong>${c.verified===0?`<span class="badge amber">${t('clue.unverified')}</span>`:''}</div>${c.verified===0?`<p class="helper">${clueCheckNote(c)}</p>`:''}<q>${esc(c.quote)}</q><small>${esc(c.location)}</small><div class="actions"><button type="button" class="btn small" data-clue="source" data-id="${c.id}">${t('clue.view_source')}</button>${made?`<span class="muted small">${t(made.kind==='record'?'clue.made_record':'clue.adopted_activity')}</span><button type="button" class="btn small" data-clue="destination" data-id="${c.id}">${t('clue.open_destination')}</button>`:`<button type="button" class="btn small primary" data-clue="adopt" data-id="${c.id}">${t(convertible?'clue.to_record':'clue.adopt')}</button>`}</div></li>`;};
  return `<section class="drawer-section clue-section"><div class="section-head"><h3>${t('clue.title')}</h3>${canExtractClues(file)?`<button type="button" class="btn small" data-clue="extract" data-id="${file.id}">${list.length?t('clue.re_extract'):t('clue.extract')}</button>`:''}</div><p class="helper">${t('clue.help')}</p>${list.length?`<ul class="clue-list">${list.map(item).join('')}</ul>`:`<p class="muted">${t('clue.none')}</p>`}</section>`;
}
async function extractClues(fileId,quiet=false){
  const file=activity.files.find(f=>f.id===fileId);if(!canExtractClues(file))return;
  try{
    const r=await api(`/files/${fileId}/clues`,'POST',{});activity=r.activity;renderWorkspace();
    if(modal.open&&modal.classList.contains('detail-drawer')&&$('#modal-title')?.textContent===file.name)evidenceDetail(activity.files.find(f=>f.id===fileId));
    toast(t('clue.extracted',{n:r.kept,open:activity.summary.open_conflicts||0}));
  }catch(error){if(!quiet)throw error;toast(t('clue.failed',{message:error.message}));}
}
const baseEvidenceDetailClues=evidenceDetail;
evidenceDetail=function(file){
  baseEvidenceDetailClues(file);if(!file)return;
  // The file's change history (uploads, transcript / content edits, workbook decisions, questionnaire import, clues).
  $('#modal-content').insertAdjacentHTML('beforeend',`<section class="drawer-section"><h3>${t('ws.review_history')}</h3>${historyList((activity.change_log||[]).filter(e=>e.record_id===file.id))}</section>`);
  const html=clueSection(file);if(!html)return;
  const anchor=modal.querySelector('.drawer-section');anchor?anchor.insertAdjacentHTML('beforebegin',html):$('#modal-content').insertAdjacentHTML('beforeend',html);
};
document.addEventListener('click',async e=>{
  const button=e.target.closest('[data-clue]');if(!button||button.disabled)return;
  e.preventDefault();setButtonBusy(button,true);
  try{
    const clue=(activity.clues||[]).find(c=>c.id===button.dataset.id);
    if(button.dataset.clue==='source'&&clue)showClueSource(clue);
    if(button.dataset.clue==='adopt'&&clue)adoptClueForm(clue);
    if(button.dataset.clue==='destination'&&clue){
      const record=activity.records.find(r=>r.id===(clue.adoption?.kind==='record'?clue.adoption.id:clue.record_id));
      if(record)detailDrawer(record);else{modal.close();location.hash=`#activity/${activity.id}/overview`;}
    }
    if(button.dataset.clue==='extract')await extractClues(button.dataset.id);
    if(button.dataset.clue==='record'){activity=await api(`/clues/${button.dataset.id}/record`,'POST',{});renderWorkspace();const c=activity.clues.find(x=>x.id===button.dataset.id);if(c)clueHome(c.file_id);toast(t('clue.record_made'));}
    if(button.isConnected)setButtonBusy(button,false);
  }catch(error){toast(error.message);if(button.isConnected)setButtonBusy(button,false);}
});

// Where a clue came from: an uploaded file's details, or the note it was found in (notes have record ids).
function clueHome(id){
  const note=String(id||'').startsWith('rec_')&&activity.records.find(r=>r.id===id),file=activity.files.find(f=>f.id===id);
  if(note)detailDrawer(note);else if(file)evidenceDetail(file);else modal.close();
}
function showClueSource(source){
  if(String(source.file_id||'').startsWith('rec_')){const note=activity.records.find(r=>r.id===source.file_id);if(note){detailDrawer(note);return;}}
  const file=activity.files.find(f=>f.id===source.file_id),stale=!file||file.preparation?.revision!==source.revision||file.preparation?.review_status!=='confirmed';
  const audio=file&&/\.(mp3|wav|m4a)$/i.test(file.name)?`<audio controls preload="metadata" src="/api/files/${file.id}/content${Number.isFinite(source.start)?`#t=${source.start}${Number.isFinite(source.end)?','+source.end:''}`:''}"></audio>`:'';
  openModal(t('clue.view_source'),`${sourceBar({file,name:file?.name||source.location,meta:esc(source.location||'')})}${audio}<blockquote class="source-quote">${esc(source.quote)}</blockquote>${stale?`<p class="audio-next-note">${t('proposal.source_changed')}</p>`:''}${file?`<button type="button" class="btn" id="clue-open-preparation">${t('clue.open_preparation')}</button>`:''}`);
  const button=$('#clue-open-preparation');if(button)button.onclick=()=>{
    prepareFile(file);
    const segment=[...modal.querySelectorAll('[data-segment]')].find(el=>Number(el.dataset.start)===source.start);
    if(segment){segment.scrollIntoView({block:'center'});segment.querySelector('textarea')?.focus();}
  };
}

function adoptClueForm(clue){
  const activityId=activity.id;
  const isActivity=['date','mode'].includes(clue.type);
  const category=['person','organization'].includes(clue.type)?'stakeholders':['staff_count','staff_hours'].includes(clue.type)?'inputs':clue.type==='sessions'||clue.type==='participant_count'&&!['attendance','online','registration'].includes(clue.measure)?'observations':'outputs';
  const records=activity.records.filter(r=>r.category===category&&r.review_status!=='excluded');
  openModal(t('document_report.use'),`<p class="helper">${t('document_report.step')}</p><blockquote class="source-quote">${esc(clue.quote)}</blockquote><p class="helper">${esc(clue.location)}</p><form id="clue-adopt-form" class="clue-adoption"><div class="form-field"><label for="clue-target">${t('clue.destination')}</label><select id="clue-target">${isActivity?`<option value="activity">${t('ws.activity_information')} / ${esc(label(clue.type==='date'?'activity_date':'notes'))}</option>`:`<option value="new">${t('clue.new_record')} / ${esc(label(category))}</option>${records.map(r=>`<option value="${r.id}">${esc(r.title)}</option>`).join('')}`}</select></div><div id="clue-update-field" hidden><label class="inline-check"><input type="checkbox" id="clue-update">${t('clue.update_fields')}</label><p class="helper">${t('clue.link_only_help')}</p></div>${['person','organization'].includes(clue.type)?`<div class="form-field" id="clue-role-field"><label for="clue-role">${t('clue.role')}</label><input id="clue-role" maxlength="160" required placeholder="${esc(t('clue.role_hint'))}"></div>`:''}${clue.type==='staff_hours'?`<div class="form-field"><label for="clue-hours">${t('clue.hours_scope')}</label><select id="clue-hours" required><option value="">${t('clue.choose_scope')}</option><option value="working_hours">${esc(label('working_hours'))}</option><option value="total_person_hours">${esc(label('total_person_hours'))}</option></select></div>`:''}<div id="clue-adopt-preview" aria-live="polite"></div><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button type="button" class="btn" id="clue-adopt-back">${t('common.cancel')}</button><button type="submit" class="btn primary" id="clue-adopt-preview-button" title="${t('clue.preview')}">${t('document_report.preview')}</button><button type="submit" class="btn primary" id="clue-adopt-confirm" title="${t('clue.confirm_adopt')}" hidden>${t('document_report.confirm')}</button></div></form>`);
  let preview=null;
  const form=$('#clue-adopt-form');
  const update=()=>{
    const existing=!['new','activity'].includes($('#clue-target').value),writing=!existing||$('#clue-update').checked;
    $('#clue-update-field').hidden=!existing;
    const role=$('#clue-role');if(role){$('#clue-role-field').hidden=!writing;role.required=writing;}
    const hours=$('#clue-hours');if(hours)hours.required=writing;
    preview=null;$('#clue-adopt-preview').innerHTML='';$('#clue-adopt-confirm').hidden=true;$('#clue-adopt-preview-button').hidden=false;
  };
  form.oninput=update;form.onchange=update;
  $('#clue-adopt-back').onclick=()=>clueHome(clue.file_id);
  form.onsubmit=async e=>{e.preventDefault();if(form.getAttribute('aria-busy')==='true')return;
    const confirming=e.submitter?.id==='clue-adopt-confirm';
    const target=$('#clue-target').value,existing=!['new','activity'].includes(target);
    const body={target:existing?($('#clue-update').checked?'update':'link'):target,record_id:existing?target:undefined,role:$('#clue-role')?.value||'',hours_field:$('#clue-hours')?.value};
    const controls=[...form.querySelectorAll('input,select,button')].map(el=>[el,el.disabled]);
    controls.forEach(([el])=>el.disabled=true);form.setAttribute('aria-busy','true');form.querySelector('#form-error').textContent='';
    try{
    if(confirming){
      if(!preview)return;
      const result=await api(`/clues/${clue.id}/adopt`,'POST',{...body,fingerprint:preview.fingerprint,confirmed:true});
      if(activity?.id===activityId){activity=result;renderWorkspace();if(modal.open&&form.isConnected)clueHome(clue.file_id);}toast(t('clue.adopted'));
    }else{
      preview=await api(`/clues/${clue.id}/preview`,'POST',body);
      if(!form.isConnected)return;
      $('#clue-adopt-preview').innerHTML=`<h3>${esc(preview.title)}</h3>${preview.changes.length?`<dl class="info-grid">${preview.changes.map(c=>`<div><dt>${esc(label(c.field))}</dt><dd>${esc(c.before??'—')} → <strong>${esc(c.after)}</strong></dd></div>`).join('')}</dl>`:`<p>${t('clue.link_only_help')}</p>`}${clue.value==null&&clueUnits[clue.type]?`<p class="audio-next-note">${t('clue.range_help')}</p>`:''}${clue.verified===0?`<p class="audio-next-note">${clueCheckNote(clue)}</p>`:''}<p class="helper">${t(preview.target==='activity'?'clue.activity_help':'clue.pending_help')}</p>`;
      $('#clue-adopt-confirm').hidden=false;$('#clue-adopt-preview-button').hidden=true;
    }
    }catch(error){if(form.isConnected)form.querySelector('#form-error').textContent=error.message;else toast(error.message);}
    finally{controls.forEach(([el,disabled])=>el.disabled=disabled);form.removeAttribute('aria-busy');}
  };
  update();
}

const baseDetailDrawerClues=detailDrawer;
detailDrawer=function(record){
  baseDetailDrawerClues(record);
  const sources=record.source?.clue_links||[];
  if(sources.length){
    const section=document.createElement('section');section.className='drawer-section';
    section.innerHTML=`<h3>${t('clue.adopted_sources')}</h3>${sources.map((s,i)=>`<blockquote class="source-quote">${esc(s.quote)}</blockquote><button type="button" class="btn small" data-clue-snapshot="${i}">${t('clue.view_source')} · ${esc(s.location)}</button>`).join('')}`;
    section.onclick=e=>{const button=e.target.closest('[data-clue-snapshot]');if(button)showClueSource(sources[Number(button.dataset.clueSnapshot)]);};
    $('#modal-content').appendChild(section);
  }
};
route();

document.addEventListener('click',event=>{
  const button=event.target.closest('[data-survey-file-issues]');if(!button)return;
  const file=activity.files.find(f=>f.id===button.dataset.surveyFileIssues);if(!file)return;
  evidenceDetail(file);modal.querySelector('.survey-file-issues')?.scrollIntoView({block:'center'});
});
