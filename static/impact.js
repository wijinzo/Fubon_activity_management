'use strict';
// Evidence preparation and Impact authoring. AI drafting (impact_ai.py) runs only after a confirmed preview; no simulated AI responses.
// Maps hold catalog keys; text is looked up at render time because the language can change at runtime.
const purposeLabels={photo:'imp.purpose.photo',audio:'imp.purpose.audio',document:'imp.purpose.document',attendance:'imp.purpose.attendance',survey:'imp.purpose.survey',excel:'imp.purpose.excel',evidence:'imp.purpose.evidence'};
const purposeLabel=p=>purposeLabels[p]?t(purposeLabels[p]):p;
const purposeAccept={photo:'.png,.jpg,.jpeg,.webp',audio:'.mp3,.wav,.m4a',document:'.pdf,.txt,.docx,.png,.jpg,.jpeg,.webp',attendance:'.pdf,.png,.jpg,.jpeg,.webp,.xlsx,.csv',survey:'.xlsx,.csv',excel:'.xlsx,.xls',evidence:'.png,.jpg,.jpeg,.webp,.mp3,.wav,.m4a,.mp4,.mov,.pdf,.txt,.docx,.csv,.xlsx,.xls'};
const purposeOptions=selected=>Object.entries(purposeLabels).map(([key,text])=>`<option value="${key}" ${key===selected?'selected':''}>${t(text)}</option>`).join('');
const processingLabels={awaiting_integration:'imp.processing.awaiting_integration',manual_ready:'imp.processing.manual_ready',not_requested:'imp.processing.not_requested'};
const processingLabel=x=>processingLabels[x]?t(processingLabels[x]):x;
const impactEditors=new Map();
let preparationDirty=false;

function preparationStatus(file){
  const p=file.preparation;
  return p?`${badge(p.review_status)}<span class="subtext">${esc(processingLabel(p.processing_status))}</span>`:badge(file.status);
}
const baseEvidencePanel=evidencePanel;
evidencePanel=function(){
  const html=baseEvidencePanel();
  const container=document.createElement('div');container.innerHTML=html;
  container.firstElementChild.classList.add('evidence-workspace');
  for(const button of container.querySelectorAll('[data-work="evidence-detail"]')){
    const file=activity.files.find(f=>f.id===button.dataset.id), row=button.closest('tr'), purpose=file&&filePurpose(file);
    if(file?.preparation)row.cells[1].innerHTML=preparationStatus(file);
    if(purpose){const meta=row.querySelector('.subtext');meta.textContent=`${purposeLabel(purpose)} · ${(file.size/1024).toFixed(1)} KB`;}
    button.textContent=t('common.details');
  }
  return container.innerHTML;
};

// Purpose of a file: its preparation, or the questionnaire flow for survey workbooks (which have no manual preparation).
function filePurpose(file){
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
  const preview=['png','jpg','jpeg','webp'].includes(ext)?`<img class="evidence-preview" src="${url}" alt="${esc(file.name)}">`:['mp4','mov'].includes(ext)?`<video class="evidence-preview" src="${url}" controls></video>`:['mp3','wav','m4a'].includes(ext)?`<audio src="${url}" controls></audio>`:'';
  const info=[[t('imp.detail.file_type'),label(file.kind)],[t('imp.detail.purpose'),purpose?purposeLabel(purpose):t('imp.detail.purpose_unspecified')],[t('imp.detail.size'),`${(file.size/1024).toFixed(1)} KB`],[t('imp.detail.uploaded'),fmtDateTime(file.created_at)],[t('imp.detail.imported_records'),byCategory.length?byCategory.map(([c,n])=>`${label(c)} ${n}`).join(' · '):t('common.none')],[t('imp.detail.linked_records'),String(records.length-imported.length)]];
  openModal(file.name,`<div class="drawer-status">${badge(file.status)}${p?badge(p.review_status):''}<span>${esc(purpose?purposeLabel(purpose):label(file.kind))}</span></div>${sourceBar({file,name:file.name,meta:`${esc(purpose?purposeLabel(purpose):label(file.kind))} · ${(file.size/1024).toFixed(1)} KB`,workbook:true})}<div class="drawer-actions">${ext==='xlsx'?`<button class="btn small ${file.status==='needs_setup'?'primary':''}" data-work="survey" data-id="${file.id}">${t('imp.detail.questionnaire_setup')}</button>`:''}<button class="btn small" data-impact="prepare" data-id="${file.id}">${p?t('imp.detail.edit_prepared'):t('imp.detail.add_prepared')}</button><button class="btn small danger-text" data-impact="delete-file" data-id="${file.id}">${icon('trash')} ${t('common.delete')}</button></div>${preview?`<section class="drawer-section"><h3>${t('imp.detail.preview')}</h3>${preview}</section>`:''}<section class="drawer-section"><h3>${t('imp.detail.file_details')}</h3><dl class="info-grid">${info.map(([k,v])=>`<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl></section><section class="drawer-section"><h3>${t('imp.detail.preparation')}</h3>${p?`<dl class="info-grid"><div><dt>${t('imp.detail.review_status')}</dt><dd>${badge(p.review_status)}</dd></div><div><dt>${t('imp.detail.processing')}</dt><dd>${esc(processingLabel(p.processing_status))}</dd></div><div><dt>${t('imp.detail.revision')}</dt><dd>${p.revision}</dd></div><div><dt>${t('imp.detail.updated')}</dt><dd>${esc(fmtDateTime(p.updated_at))}</dd></div>${p.attendance_summary&&p.payload.attendance_rows.length?`<div><dt>${t('imp.detail.attendance_rows')}</dt><dd>${t('imp.detail.attendance_summary',{present:p.attendance_summary.present,absent:p.attendance_summary.absent,review:p.attendance_summary.needs_review})}</dd></div>`:''}</dl>`:`<p class="muted">${purpose==='survey'?t('imp.detail.survey_note'):t('imp.detail.no_prepared')}</p>`}<p class="helper" data-note="extraction">${t('imp.detail.extraction_note')}</p></section><section class="drawer-section"><h3>${t('imp.detail.processing_details')}</h3>${file.warning?`<p class="upload-notice">${esc(file.warning)}</p>`:`<p class="muted">${t('imp.detail.no_warnings')}</p>`}</section>${statisticsSection(file)}<section class="drawer-section"><div class="section-head"><h3>${t('imp.detail.related_records')}</h3><button class="btn small" data-work="describe" data-id="${file.id}">${t('imp.detail.add_description')}</button></div>${records.map(r=>`<div class="evidence-record"><button class="cell-link" data-work="detail" data-id="${r.id}">${esc(r.title)}</button>${badge(r.review_status)}<small>${esc(label(r.category))}${r.source.file_id===file.id?` · ${t('imp.detail.imported_here')}`:` · ${t('imp.detail.linked_evidence')}`}</small></div>`).join('')||`<p class="muted">${t('imp.detail.no_related')}</p>`}</section>`);
  modal.classList.add('detail-drawer');
};
async function confirmFileDeletion(id){
  const d=await api(`/files/${id}/deletion`);
  const categories=Object.keys(definitions).filter(c=>d.records_by_category[c]).map(c=>`${label(c)} ${d.records_by_category[c]}`);
  openModal(t('imp.delete.title'),`<p>${t('imp.delete.intro',{name:`<strong>${esc(d.file_name)}</strong>`})}</p><ul class="deletion-list"><li><strong>${t('imp.delete.records',{n:d.records})}</strong>${categories.length?` (${esc(categories.join(' · '))})`:''}${t('imp.delete.records_effect')}</li><li><strong>${t('imp.delete.links',{n:d.evidence_links})}</strong>${t('imp.delete.links_effect')}${d.linked_records.length?` ${t('imp.delete.linked_return',{n:d.linked_records.length})}`:''}</li><li><strong>${t('imp.delete.workbook')}</strong> ${t('imp.delete.workbook_counts',{rows:d.row_decisions,columns:d.column_settings,resolutions:d.resolutions})}${d.survey_statistics?t('imp.delete.workbook_stats',{n:d.survey_statistics}):''}${t('imp.delete.deleted_suffix')}</li><li><strong>${t('imp.delete.preparation')}</strong> ${d.preparation?t('imp.delete.preparation_revision',{revision:d.preparation.revision,status:esc(label(d.preparation.review_status))}):t('imp.delete.preparation_none')}</li><li><strong>${t('imp.delete.drafts',{n:d.impact_drafts.length})}</strong>${d.impact_drafts.length?`${t('imp.delete.drafts_kept')}<ul>${d.impact_drafts.map(r=>`<li>${esc(r.title)}</li>`).join('')}</ul>`:t('imp.delete.drafts_none')}</li></ul><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button class="btn" type="button" data-action="close-modal">${t('common.cancel')}</button><button class="btn danger" type="button" data-impact="delete-file-confirm" data-id="${esc(id)}">${t('imp.delete.confirm')}</button></div>`);
}

function sourcePreview(file){
  const ext=file.name.split('.').pop().toLowerCase(),url=`/api/files/${file.id}/content`;
  if(['png','jpg','jpeg','webp'].includes(ext))return `<img class="evidence-preview" src="${url}" alt="${esc(file.name)}">`;
  if(['mp3','wav','m4a'].includes(ext))return `<audio controls src="${url}" aria-label="${esc(file.name)}"></audio>`;
  return `<p class="helper">${t('imp.prep.open_original_hint')}</p>`;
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
  const inferred=['png','jpg','jpeg','webp'].includes(ext)?'photo':['mp3','wav','m4a'].includes(ext)?'audio':['xlsx','xls'].includes(ext)?'excel':['mp4','mov'].includes(ext)?'evidence':'document';
  let purpose=p?.purpose||filePurpose(file)||inferred;
  const initial=p?.payload||{text:'',location:'',attendance_rows:[],survey_rows:[]};
  openModal(t('imp.prep.title'),`<div class="preparation-grid"><aside><h3>${esc(file.name)}</h3>${sourcePreview(file)}<a class="btn" href="/api/files/${file.id}" target="_blank" rel="noopener">${t('common.download_original')}</a>${ext==='xlsx'?`<button class="btn" type="button" data-work="raw" data-id="${file.id}">${t('imp.prep.raw_mapping')}</button>`:''}<p class="helper">${t('imp.prep.human_note')}</p><button class="btn" type="button" data-impact="process" data-id="${file.id}">${t('imp.prep.check_processing')}</button><p id="process-message" class="helper" role="status"></p></aside><form id="preparation-form"><label for="prep-purpose">${t('imp.prep.file_purpose')}</label><select id="prep-purpose">${purposeOptions(purpose)}</select><div id="prepared-fields"></div><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button type="button" class="btn" data-impact="prep-close">${t('common.cancel')}</button><button type="submit" class="btn">${t('imp.prep.save_review')}</button><button type="submit" class="btn primary" data-prep-confirm>${t('imp.prep.save_confirm')}</button></div></form></div>`);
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
    await formSubmit(e.target,async()=>{activity=await api(`/files/${file.id}/preparation`,'PATCH',{purpose,payload,revision:p?.revision||0,review_status:status});preparationDirty=false;modal.close();renderWorkspace();toast(status==='confirmed'?t('imp.prep.toast_confirmed'):t('imp.prep.toast_saved'));});
  };
}

function activeImpactEditor(){return impactEditors.get(activity?.id);}
// Sticky writing-desk header: back control, draft title and save state stay visible while the form scrolls.
function impactSaveState(editor){
  if(editor.dirty)return {text:t('imp.desk.unsaved'),cls:'amber'};
  if(!editor.id)return {text:t('imp.desk.not_saved'),cls:'outline'};
  return activity.records.find(r=>r.id===editor.id)?.review_status==='confirmed'?{text:t('imp.desk.saved_confirmed'),cls:'green'}:{text:t('imp.desk.saved_pending'),cls:''};
}
function impactDeskBar(editor){
  const state=impactSaveState(editor),ai=editor.id?activity.records.find(r=>r.id===editor.id)?.ai_draft:null;
  return `<div class="impact-desk-bar" role="region" aria-label="${t('imp.desk.region')}"><button class="btn desk-back" type="button" data-impact="back">${icon('back')} ${t('imp.desk.back')}</button><div class="desk-title"><span class="desk-eyebrow">${editor.id?t('imp.desk.edit'):t('imp.desk.new')}</span><strong id="impact-desk-title">${esc(editor.title.trim()||t('imp.desk.untitled'))}</strong></div><div class="desk-badges">${ai?`<span class="badge ${ai.kind==='final'?'green':'outline'}">${ai.kind==='final'?t('ai.kind_final'):t('ai.kind_topic')}</span>`:''}<span id="impact-save-state" class="badge ${state.cls}" role="status">${state.text}</span></div></div>`;
}
function paintImpactSaveState(){
  const editor=activeImpactEditor(),el=$('#impact-save-state');if(!editor||!el)return;
  const state=impactSaveState(editor);el.textContent=state.text;el.className=`badge ${state.cls}`;
}
// Writing desk URLs: #activity/<id>/data/impact/draft/<record_id> or .../impact/new. Browser Back returns to the list.
function impactDeskHash(editor){return `#activity/${activity.id}/data/impact/${editor.id?'draft/'+editor.id:'new'}`;}
function impactListHash(){return `#activity/${activity.id}/data/impact`;}
function impactHashTarget(hash=location.hash){
  const p=hash.replace(/^#/,'').split('/');
  if(p[0]!=='activity'||p[2]!=='data'||p[3]!=='impact')return null;
  if(p[4]==='new')return {activityId:p[1],key:'new'};
  if(p[4]==='draft'&&p[5])return {activityId:p[1],key:decodeURIComponent(p[5])};
  return null;
}
const impactEditorKey=editor=>editor?(editor.id||'new'):null;
let impactPushNext=false,impactOpening=false;
function impactPanel(){
  const editor=activeImpactEditor(),records=activity.records.filter(r=>r.category==='impact'&&r.review_status!=='excluded');
  return `<div class="impact-heading"><div><h2>${t('label.impact')}</h2><p>${t('imp.list.intro')}</p></div><button type="button" class="btn primary" data-impact="new">${icon('plus')} ${t('imp.list.new')}</button></div>${editor?impactEditorPanel(editor):`<div class="impact-list">${records.length?`<table class="dense-table"><thead><tr><th>${t('imp.list.col_outcome')}</th><th>${t('label.review')}</th><th>${t('label.evidence')}</th></tr></thead><tbody>${records.map(r=>`<tr class="impact-row" data-impact-row="${r.id}" tabindex="0" role="link" aria-label="${t('imp.list.open_draft',{title:esc(r.title)})}"><td><strong>${esc(r.title)}</strong>${r.citations_stale?`<span class="subtext warning-text">${t('imp.list.sources_changed')}</span>`:''}</td><td>${badge(r.review_status)}</td><td>${t('imp.list.citations',{n:r.citations?.length||0})}</td></tr>`).join('')}</tbody></table>`:empty(t('imp.list.empty_title'),t('imp.list.empty_text'))}</div><p class="impact-note">${t('imp.list.note')}</p>`}`;
}
function impactEditorPanel(editor){
  return `${impactDeskBar(editor)}<div class="impact-editor" data-ui><section class="impact-writing"><div class="section-head"><h3>${editor.id?t('imp.desk.edit'):t('imp.desk.new')}</h3></div><form id="impact-form"><label for="impact-title">${t('imp.list.col_outcome')}</label><input id="impact-title" maxlength="180" required value="${esc(editor.title)}"><label for="impact-method">${t('label.evaluation_method')}</label><input id="impact-method" maxlength="500" value="${esc(editor.fields.evaluation_method||'')}"><label for="impact-notes">${t('imp.editor.draft')}</label><textarea id="impact-notes" rows="9" maxlength="10000">${esc(editor.fields.evaluation_notes||'')}</textarea><label for="impact-results">${t('label.quantitative_results')}</label><textarea id="impact-results" rows="3" maxlength="10000">${esc(editor.fields.quantitative_results||'')}</textarea><label for="impact-limitations">${t('label.limitations')}</label><textarea id="impact-limitations" rows="3" maxlength="10000">${esc(editor.fields.limitations||'')}</textarea><details><summary>${t('imp.editor.reference')}</summary><textarea id="impact-reference" aria-label="${t('imp.editor.reference')}" maxlength="10000">${esc(editor.fields.evidence_reference||'')}</textarea><p class="helper">${t('imp.editor.reference_help')}</p></details><div class="ai-availability"><button class="btn" type="button" disabled aria-describedby="ai-generation-note">${t('imp.editor.generate')}</button><span id="ai-generation-note">${t('imp.editor.not_connected')}</span></div><p id="impact-error" class="form-error" role="alert"></p><div class="actions"><button class="btn primary" type="submit">${t('imp.editor.save')}</button><button class="btn" type="button" data-impact="confirm" ${!editor.id||editor.dirty?'disabled':''}>${t('imp.editor.confirm')}</button><button class="btn" type="button" data-impact="reopen" ${!editor.id?'disabled':''}>${t('common.return_to_review')}</button></div></form></section><aside class="impact-evidence"><div class="section-head"><h3>${t('label.evidence')}</h3><a class="text-link" href="#activity/${activity.id}/evidence">${t('imp.editor.manage')}</a></div><p class="helper">${t('imp.editor.evidence_help')}</p><label for="impact-source-filter">${t('imp.editor.find')}</label><input id="impact-source-filter" type="search" value="${esc(editor.query||'')}"><label class="inline-check"><input id="impact-show-pending" type="checkbox" ${editor.showPending?'checked':''}> ${t('imp.editor.include_pending')}</label><p class="helper">${t('imp.editor.rag_note')}</p><div id="impact-source-list">${renderImpactSources(editor)}</div><section class="citation-section"><h3>${t('imp.editor.selected')}</h3><div id="impact-citations">${renderImpactCitations(editor)}</div></section></aside></div>`;
}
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
function sourceLeaf(editor,s){
  return `<li class="source-leaf"><article class="source-choice"><label><input type="checkbox" data-impact-source="${esc(s.key)}" ${editor.selected.has(s.key)?'checked':''}><span><strong>${esc(s.title)}</strong><small>${esc(s.purpose)} · ${esc(s.location||t('imp.tree.original_source'))}</small></span></label>${badge(s.review_status)}<p>${esc(s.text.slice(0,220))}${s.text.length>220?'…':''}</p><button type="button" class="text-link" data-impact="inspect" data-key="${esc(s.key)}">${t('imp.tree.read_source')}</button></article></li>`;
}
function sourceNode(editor,node){
  const keys=nodeKeys(node),selected=keys.filter(k=>editor.selected.has(k)).length;
  editor.treeKeys.set(node.id,keys);
  const open=(editor.query||'').trim()?true:(node.depth===0)!==editor.toggled.has(node.id);
  const children=!open?'':node.sources?node.sources.map(s=>sourceLeaf(editor,s)).join(''):node.children.map(child=>child.sources&&child.sources.length===1?sourceLeaf(editor,child.sources[0]):sourceNode(editor,child)).join('');
  return `<li class="source-node depth-${node.depth}" role="treeitem" aria-expanded="${open}"><div class="source-node-row"><button type="button" class="tree-toggle" data-impact="toggle-node" data-node="${esc(node.id)}" aria-expanded="${open}" aria-label="${open?t('imp.tree.collapse',{label:esc(node.label)}):t('imp.tree.expand',{label:esc(node.label)})}">${open?'▾':'▸'}</button><label class="inline-check"><input type="checkbox" data-impact-node="${esc(node.id)}" ${selected&&selected===keys.length?'checked':''} ${selected&&selected<keys.length?'data-indeterminate':''} aria-label="${t('imp.tree.select_all',{label:esc(node.label)})}"><span class="node-label">${esc(node.label)}</span></label><span class="node-count" title="${t('imp.tree.count_title')}">${selected?`${selected} / `:''}${keys.length}</span></div>${open?`<ul role="group">${children}</ul>`:''}</li>`;
}
function renderImpactSources(editor){
  const query=(editor.query||'').toLowerCase();
  editor.treeKeys=new Map();editor.toggled=editor.toggled||new Set();
  const visible=editor.sources.filter(s=>(editor.showPending||s.review_status==='confirmed')&&`${s.title} ${s.text} ${s.location} ${s.group?.column_label||''}`.toLowerCase().includes(query));
  if(!visible.length)return `<p class="helper">${t('imp.tree.no_match')}</p>`;
  const count=editor.selected.size;
  return `<p class="helper source-tree-count" role="status">${t('imp.tree.shown',{shown:visible.length,selected:count})}${count>100?` · <span class="warning-text">${t('imp.tree.max')}</span>`:''}</p><ul class="source-tree" role="tree" aria-label="${t('imp.tree.aria')}">${sourceTree(visible).map(node=>sourceNode(editor,node)).join('')}</ul>`;
}
function updateSourceList(editor){
  const list=$('#impact-source-list');if(!list)return;
  list.innerHTML=renderImpactSources(editor);paintSourceTree();
}
function paintSourceTree(){document.querySelectorAll('#impact-source-list [data-indeterminate]').forEach(input=>{input.indeterminate=true;});}
function renderImpactCitations(editor){
  return [...editor.selected.values()].map((s,i)=>{
    const current=editor.sources.find(item=>item.key===s.key),stale=!current||current.fingerprint!==s.fingerprint;
    return `<article class="citation-item"><button class="text-link" type="button" data-impact="inspect-selected" data-key="${esc(s.key)}">[${i+1}] ${esc(s.title)}</button><small>${esc(s.location||t('imp.tree.original_source'))}</small>${stale?`<p class="warning-text">${t('imp.cite.stale')}</p>`:''}${current?.review_status!=='confirmed'?`<p class="warning-text">${t('imp.cite.unconfirmed')}</p>`:''}<div class="actions">${stale&&current?`<button type="button" class="btn small" data-impact="refresh-citation" data-key="${esc(s.key)}">${t('imp.cite.use_current')}</button>`:''}<button type="button" class="btn small" data-impact="remove-citation" data-key="${esc(s.key)}">${t('common.remove')}</button></div></article>`;
  }).join('')||`<p class="helper">${t('imp.cite.none')}</p>`;
}
async function openImpact(record=null,{push=true}={}){
  const existing=activeImpactEditor();
  if(existing?.dirty&&!confirm(t('imp.confirm_discard')))return;
  const result=await api(`/activities/${activity.id}/impact-sources`);
  const editor={id:record?.id||null,version:record?.draft_version||0,title:record?.title||'',fields:{...record?.fields},sources:result.sources,selected:new Map((record?.citations||[]).map(c=>[c.key,c])),dirty:false,showPending:false,query:'',toggled:new Set(),treeKeys:new Map()};
  impactEditors.set(activity.id,editor);currentCategory='impact';impactPushNext=push;renderWorkspace();impactPushNext=false;$('#impact-title')?.focus();
}
function syncImpactSelection(){
  const editor=activeImpactEditor();$('#impact-citations').innerHTML=renderImpactCitations(editor);updateSourceList(editor);
  paintImpactSaveState();$('[data-impact="confirm"]').disabled=true;
}
async function saveImpact(){
  const editor=activeImpactEditor(),button=$('#impact-form [type="submit"]');
  if(editor.saving)return;editor.saving=true;
  setButtonBusy(button,true);$('#impact-error').textContent='';
  try{
    const result=await api(editor.id?`/records/${editor.id}/impact-draft`:`/activities/${activity.id}/impact-drafts`,editor.id?'PATCH':'POST',{title:editor.title,fields:editor.fields,version:editor.version,selected_sources:[...editor.selected.values()].map(s=>({key:s.key,fingerprint:s.fingerprint}))});
    activity=result.activity;const saved=activity.records.find(r=>r.id===result.record_id);editor.id=saved.id;editor.version=saved.draft_version;editor.fields={...saved.fields};editor.selected=new Map(saved.citations.map(c=>[c.key,c]));editor.dirty=false;renderWorkspace();toast(t('imp.toast_saved'));
  }catch(error){$('#impact-error').textContent=error.message;}finally{editor.saving=false;if(button.isConnected)setButtonBusy(button,false);}
}
const originalDataBody=dataBody;
dataBody=function(){return workspacePage==='data'&&currentCategory==='impact'?impactPanel():originalDataBody();};
const originalRenderWorkspace=renderWorkspace;
renderWorkspace=function(){
  originalRenderWorkspace();
  if(workspacePage==='data'&&!syncImpactRoute())return;
  if(workspacePage!=='data'||currentCategory!=='impact')return;
  const add=main.querySelector('[data-action="add-record"]');if(add)add.remove();
  const editor=activeImpactEditor();if(!editor)return;
  main.querySelector('.impact-evidence .section-head').insertAdjacentHTML('beforeend',`<button class="btn small" type="button" data-impact="refresh-sources">${t('imp.refresh_sources')}</button>`);
  const names={'impact-title':'title','impact-method':'evaluation_method','impact-notes':'evaluation_notes','impact-results':'quantitative_results','impact-limitations':'limitations','impact-reference':'evidence_reference'};
  for(const [id,key] of Object.entries(names))document.getElementById(id).oninput=e=>{key==='title'?editor.title=e.target.value:editor.fields[key]=e.target.value;editor.dirty=true;paintImpactSaveState();if(key==='title')$('#impact-desk-title').textContent=editor.title.trim()||t('imp.desk.untitled');$('[data-impact="confirm"]').disabled=true;};
  $('#impact-form').onsubmit=e=>{e.preventDefault();saveImpact();};
  $('#impact-source-filter').oninput=e=>{editor.query=e.target.value;updateSourceList(editor);};
  $('#impact-show-pending').onchange=e=>{editor.showPending=e.target.checked;updateSourceList(editor);};
  paintSourceTree();
};
// Opens the draft named in the URL (reload, Back/Forward) or keeps the URL in step with the desk. Returns false while opening.
function syncImpactRoute(){
  const target=impactHashTarget(),editor=activeImpactEditor();
  if(target&&target.activityId===activity.id){
    currentCategory='impact';
    if(impactEditorKey(editor)!==target.key){
      if(impactOpening)return false;
      const record=target.key==='new'?null:activity.records.find(r=>r.id===target.key&&r.category==='impact');
      if(target.key!=='new'&&!record){history.replaceState(null,'',impactListHash());toast(t('imp.draft_missing'));return true;}
      if(editor)impactEditors.delete(activity.id);
      impactOpening=true;
      openImpact(record,{push:false}).catch(error=>toast(error.message)).finally(()=>{impactOpening=false;});
      return false;
    }
  }
  const want=currentCategory==='impact'&&editor?impactDeskHash(editor):`#activity/${activity.id}/data/${currentCategory}`;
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
      if(editor.dirty&&!confirm(t('imp.confirm_discard'))){history.pushState(null,'',impactDeskHash(editor));return;}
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
document.addEventListener('change',e=>{
  const node=e.target.closest('[data-impact-node]');
  if(node){
    // Checking a node adds its sources; existing citation snapshots are never silently replaced.
    const editor=activeImpactEditor(),keys=editor.treeKeys.get(node.dataset.impactNode)||[];
    for(const key of keys){if(!node.checked)editor.selected.delete(key);else if(!editor.selected.has(key))editor.selected.set(key,editor.sources.find(s=>s.key===key));}
    editor.dirty=true;syncImpactSelection();return;
  }
  const input=e.target.closest('[data-impact-source]');if(!input)return;
  const editor=activeImpactEditor(),source=editor.sources.find(s=>s.key===input.dataset.impactSource);
  input.checked?editor.selected.set(source.key,source):editor.selected.delete(source.key);editor.dirty=true;syncImpactSelection();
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
    if(action==='delete-file'){setButtonBusy(button,true);await confirmFileDeletion(id);}
    if(action==='delete-file-confirm'){setButtonBusy(button,true);const name=activity.files.find(f=>f.id===id)?.name||t('imp.file_fallback');activity=await api(`/files/${id}`,'DELETE');rawCache.clear();modal.close();renderWorkspace();toast(t('imp.file_deleted',{name}));return;}
    if(action==='process'){setButtonBusy(button,true);const result=await api(`/files/${id}/process`,'POST',{});$('#process-message').textContent=result.message;setButtonBusy(button,false);}
    if(action==='new'||action==='open'){setButtonBusy(button,true);await openImpact(action==='open'?activity.records.find(r=>r.id===id):null);if(button.isConnected)setButtonBusy(button,false);}
    const editor=activeImpactEditor();
    if(action==='refresh-sources'){
      setButtonBusy(button,true);const result=await api(`/activities/${activity.id}/impact-sources`);editor.sources=result.sources;renderWorkspace();toast(t('imp.toast_refreshed'));
    }
    if(action==='toggle-node'){const node=button.dataset.node;editor.toggled.has(node)?editor.toggled.delete(node):editor.toggled.add(node);updateSourceList(editor);[...document.querySelectorAll('[data-impact="toggle-node"]')].find(b=>b.dataset.node===node)?.focus();return;}
    if(action==='back'){
      if(editor.dirty&&!confirm(t('imp.confirm_discard')))return;
      editor.dirty=false;
      // Return to the list entry this desk was opened from, so Back/Forward stay intuitive.
      if(editor.pushed)history.back();else location.hash=impactListHash();
    }
    if(action==='remove-citation'||action==='refresh-citation'){if(action==='remove-citation')editor.selected.delete(key);else editor.selected.set(key,editor.sources.find(s=>s.key===key));editor.dirty=true;syncImpactSelection();}
    if(action==='inspect'||action==='inspect-selected'){
      const source=action==='inspect-selected'?editor.selected.get(key):editor.sources.find(s=>s.key===key);
      const sourceFile=activity.files.find(f=>f.id===source.file_id);
      openModal(t('imp.source.title'),`${sourceFile?sourceBar({file:sourceFile,name:sourceFile.name,meta:esc(source.location||t('imp.tree.original_source')),workbook:true}):source.file_id?`<p class="warning-text">${t('imp.source.file_deleted')}</p>`:`<p class="helper">${t('imp.source.record')}</p>`}<h3>${esc(source.title)}</h3><p>${esc(source.location||t('imp.tree.original_source'))} · ${esc(source.purpose)}</p>${badge(source.review_status)}<pre class="source-quote">${esc(source.text)}</pre><p class="helper">${t('imp.source.provenance')}</p>`);
    }
    if(action==='confirm'||action==='reopen'){
      if(action==='confirm'&&!confirm(t('imp.confirm_reviewed')))return;
      setButtonBusy(button,true);activity=await api(`/records/${editor.id}/${action==='confirm'?'confirm':'reopen'}`,'POST',{});renderWorkspace();toast(action==='confirm'?t('imp.toast_confirmed'):t('imp.toast_reopened'));
    }
  }catch(error){const message=$('#impact-error')||$('#form-error');if(message)message.textContent=error.message;else toast(error.message);if(button.isConnected)setButtonBusy(button,false);}
},true);
const baseOpenModalImpact=openModal;
openModal=function(title,content){modal.classList.remove('preparation-dialog');preparationDirty=false;baseOpenModalImpact(title,content);};
modal.addEventListener('cancel',e=>{if(modal.classList.contains('preparation-dialog')&&preparationDirty&&!confirm(t('imp.prep.confirm_discard')))e.preventDefault();else preparationDirty=false;});
window.addEventListener('beforeunload',e=>{if(preparationDirty||[...impactEditors.values()].some(editor=>editor.dirty)){e.preventDefault();e.returnValue='';}});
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
function aiControls(){
  const reason=aiDisabledReason();
  return `<div class="ai-availability"><button class="btn" type="button" data-ai="start" ${reason?'disabled':''} aria-describedby="ai-generation-note">${t('ai.draft_with_ai')}</button><span id="ai-generation-note">${reason?esc(reason):t('ai.controls_note')}</span></div>`;
}
function aiComposed(ai){return ai.sentences.map(s=>s.text+s.numbers.map(n=>`[${n}]`).join('')).join('');}
function aiDraftView(editor){
  const record=aiRecord(editor),ai=record?.ai_draft;if(!ai?.sentences)return '';
  const flagged=ai.sentences.filter(s=>s.flags.length).length,edited=(editor.fields.evaluation_notes||'')!==aiComposed(ai);
  return `<section class="ai-draft-view" aria-label="${t('ai.view.aria')}"><div class="ai-draft-meta"><span class="badge ${ai.kind==='final'?'green':'outline'}">${ai.kind==='final'?t('ai.kind_final'):t('ai.kind_topic')}</span>${ai.kind!=='final'&&ai.topic?`<span>${t('ai.view.topic',{topic:esc(ai.topic)})}</span>`:''}${ai.status==='integrated'?`<span class="badge">${t('label.integrated')}</span>`:''}<span>${ai.mode==='retrieved'?t('ai.view.mode_retrieved'):t('ai.view.mode_whole')} · ${t('ai.view.units',{n:ai.units_sent})} · ${t('ai.view.chars',{n:fmtNumber(ai.chars||0)})} · ${esc(ai.model)}</span>${flagged?`<span class="warning-text">${t('ai.view.to_check',{n:flagged})}</span>`:`<span>${t('ai.view.all_passed')}</span>`}</div><p class="ai-sentences">${ai.sentences.map((s,i)=>`<span class="ai-sentence${s.flags.length?' flagged':''}${s.severity==='error'?' error':''}" ${s.flags.length?`data-ai-sentence="${i}" tabindex="0" role="button" title="${t('ai.view.why')}"`:''}>${esc(s.text)}</span>${s.numbers.map((n,j)=>`<button type="button" class="cite-chip" data-ai-chip="${i}:${j}" aria-label="${t('ai.view.citation',{n})}">${n}</button>`).join('')}`).join('')}</p>${ai.dropped?.length?`<p class="helper">${t('ai.view.dropped',{n:ai.dropped.length})}</p>`:''}${edited?`<p class="helper">${t('ai.view.edited')}</p>`:''}${ai.kind==='final'?`<p class="helper">${t('ai.view.integrated_from',{n:ai.integrated_from.length})}</p>`:''}</section>`;
}
const baseImpactEditorPanel=impactEditorPanel;
impactEditorPanel=function(editor){
  let html=baseImpactEditorPanel(editor).replace(/<div class="ai-availability">[\s\S]*?<\/div>/,aiControls());
  html=html.replace('<label for="impact-notes">',aiDraftView(editor)+'<label for="impact-notes">').replace(t('imp.editor.rag_note'),()=>t('ai.rag_note'));
  if(aiRecord(editor)?.review_status==='confirmed')html=html.replace('<button class="btn" type="button" data-impact="reopen"',`<button class="btn" type="button" data-ai="example-from-record">${t('ai.add_to_library')}</button><button class="btn" type="button" data-impact="reopen"`);
  return html;
};
const baseImpactPanel=impactPanel;
impactPanel=function(){
  if(activeImpactEditor())return baseImpactPanel();
  const records=activity.records.filter(r=>r.category==='impact'&&r.review_status!=='excluded'),reason=aiDisabledReason();
  const integrable=records.filter(r=>r.review_status==='confirmed'&&r.citations&&r.ai_draft?.kind!=='final').length;
  const aiCell=r=>{const ai=r.ai_draft;if(!ai)return r.citations?`<span class="subtext">${t('ai.list.manual')}</span>`:'';const flagged=(ai.sentences||[]).filter(s=>s.flags.length).length;return `<span class="subtext">${ai.kind==='final'?t('ai.kind_final'):ai.kind==='topic'?t('ai.list.ai_draft',{topic:esc(ai.topic)}):t('ai.list.manual')}${flagged?` · <span class="warning-text">${t('ai.list.to_check',{n:flagged})}</span>`:''}${ai.status==='integrated'?` · ${t('ai.list.kept')}`:''}</span>`;};
  return `<div class="impact-heading"><div><h2>${t('label.impact')}</h2><p>${t('imp.list.intro')}</p></div><div class="actions"><button type="button" class="btn" data-ai="examples">${t('ai.library')}</button><button type="button" class="btn" data-ai="integrate-pick" ${reason||!integrable?'disabled':''} title="${esc(reason||(!integrable?t('ai.integrate_first'):''))}">${t('ai.integrate_button')}</button><button type="button" class="btn" data-ai="start-new" ${reason?'disabled':''} title="${esc(reason)}">${t('ai.draft_with_ai')}</button><button type="button" class="btn primary" data-impact="new">${icon('plus')} ${t('imp.list.new')}</button></div></div><div class="impact-list">${records.length?`<table class="dense-table"><thead><tr><th>${t('imp.list.col_outcome')}</th><th>${t('label.review')}</th><th>${t('label.evidence')}</th></tr></thead><tbody>${records.map(r=>`<tr class="impact-row" data-impact-row="${r.id}" tabindex="0" role="link" aria-label="${t('imp.list.open_draft',{title:esc(r.title)})}"><td><strong>${esc(r.title)}</strong>${aiCell(r)}${r.citations_stale?`<span class="subtext warning-text">${t('imp.list.sources_changed')}</span>`:''}</td><td>${badge(r.review_status)}</td><td>${t('imp.list.citations',{n:r.citations?.length||0})}</td></tr>`).join('')}</tbody></table>`:empty(t('imp.list.empty_title'),t('imp.list.empty_text'))}</div><p class="impact-note">${reason?esc(reason):t('ai.list.note')}</p>`;
};

// ---- popovers (citation chips and flagged sentences)
function closeAiPopover(){document.getElementById('ai-popover')?.remove();aiPopoverAnchor=null;}
function showAiPopover(anchor,html){
  const same=aiPopoverAnchor===anchor;closeAiPopover();if(same)return;
  const pop=document.createElement('div');pop.id='ai-popover';pop.className='ai-popover';pop.setAttribute('role','dialog');pop.innerHTML=html;document.body.appendChild(pop);aiPopoverAnchor=anchor;
  const r=anchor.getBoundingClientRect(),w=Math.min(440,window.innerWidth-32);pop.style.width=w+'px';
  pop.style.left=Math.min(Math.max(16,r.left),window.innerWidth-w-16)+window.scrollX+'px';
  // Open upward when there is not enough room below the anchor, so the popover stays on screen.
  const h=pop.offsetHeight,below=window.innerHeight-r.bottom-12,above=r.top-12;
  pop.style.top=(h>below&&above>below?Math.max(8,r.top-h-6):r.bottom+6)+window.scrollY+'px';
  pop.querySelector('button')?.focus({preventScroll:true});
}
function citationPopover(editor,sentence,key,number){
  const c=editor.selected.get(key)||editor.sources.find(s=>s.key===key);
  if(!c)return `<p class="warning-text">${t('ai.pop.gone')}</p>`;
  const current=editor.sources.find(s=>s.key===key),stale=!current||current.fingerprint!==c.fingerprint;
  const fileExists=c.file_id&&activity.files.some(f=>f.id===c.file_id),parts=(c.location||'').split(' › ');
  let kind=t('ai.pop.record'),body='',actions='';
  if(c.key.startsWith('audio:')||c.group?.column==='transcript'){
    kind=t('ai.pop.audio');const start=c.start??(Number((c.key.split(':').pop()||'').split('-')[0])||0);
    body=`<p class="ai-pop-loc">${esc(c.location)}</p><blockquote>${esc(c.text)}</blockquote>`;
    if(fileExists)actions=`<audio controls preload="none" src="/api/files/${c.file_id}/content" data-ai-audio></audio><button class="btn small" type="button" data-ai-play="${Number(start)}">${t('ai.pop.play_from',{time:mmss(start)})}</button>`;
  }else if(/^(response|stats|survey):/.test(c.key)){
    kind=c.key.startsWith('stats:')?t('ai.pop.stats'):t('ai.pop.answer');
    const qa=c.text.startsWith('Question: ')&&c.text.includes('\nAnswer: ')?c.text.slice(10).split('\nAnswer: '):null;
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
function flagPopover(sentence){
  return `<div class="ai-pop-head"><strong>${sentence.severity==='error'?t('ai.pop.error'):t('ai.pop.check')}</strong><button class="close-btn" type="button" data-ai-close aria-label="${t('common.close')}">×</button></div><ul class="ai-pop-flags">${sentence.messages.map(m=>`<li>${esc(m)}</li>`).join('')}</ul>${sentence.basis?`<div class="ai-pop-basis"><span>${t('ai.pop.basis')}</span><q>${esc(sentence.basis)}</q></div>`:''}<p class="helper">${t('ai.pop.checks_help')}</p>`;
}
document.addEventListener('click',e=>{
  const chip=e.target.closest('[data-ai-chip]'),sentenceEl=e.target.closest('[data-ai-sentence]'),pop=e.target.closest('#ai-popover');
  const editor=activeImpactEditor(),ai=aiRecord(editor)?.ai_draft;
  if(chip&&ai){const [i,j]=chip.dataset.aiChip.split(':').map(Number),s=ai.sentences[i];showAiPopover(chip,citationPopover(editor,s,s.keys[j],s.numbers[j]));return;}
  if(sentenceEl&&ai){showAiPopover(sentenceEl,flagPopover(ai.sentences[Number(sentenceEl.dataset.aiSentence)]));return;}
  if(pop){
    if(e.target.closest('[data-ai-close]'))closeAiPopover();
    const play=e.target.closest('[data-ai-play]');if(play){const audio=pop.querySelector('[data-ai-audio]');audio.currentTime=Number(play.dataset.aiPlay);audio.play().catch(()=>{});}
    if(e.target.closest('[data-work]'))setTimeout(closeAiPopover);
    return;
  }
  closeAiPopover();
});
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&aiPopoverAnchor){const anchor=aiPopoverAnchor;closeAiPopover();anchor.focus?.();}
  if((e.key==='Enter'||e.key===' ')&&e.target.matches?.('[data-ai-sentence]')){e.preventDefault();e.target.click();}
});
const baseOpenModalAi=openModal;
openModal=function(title,content){closeAiPopover();modal.classList.remove('ai-dialog');baseOpenModalAi(title,content);};
const baseRenderWorkspaceAi=renderWorkspace;
renderWorkspace=function(){closeAiPopover();baseRenderWorkspaceAi();};

// ---- step 4: topics → preview → per-topic generation with progress
async function aiTopics(){if(!aiTopicsCache)aiTopicsCache=(await api('/impact-topics')).topics;return aiTopicsCache;}
async function aiStart(){
  const editor=activeImpactEditor();if(!editor)return;
  if(!editor.selected.size){
    const visible=editor.sources.filter(s=>editor.showPending||s.review_status==='confirmed');
    if(!visible.length){toast(t('ai.no_sources'));return;}
    for(const s of visible)editor.selected.set(s.key,s);
    syncImpactSelection();
    openModal(t('ai.choose.title'),`<p>${t('ai.choose.text',{n:visible.length,action:`<strong>${t('ai.draft_with_ai')}</strong>`})}</p><p class="helper">${t('ai.choose.help')}</p><div class="modal-actions"><button class="btn" type="button" data-action="close-modal">${t('ai.choose.review')}</button><button class="btn primary" type="button" data-ai="topics">${t('ai.choose.continue')}</button></div>`);
    return;
  }
  await aiTopicPicker();
}
async function aiTopicPicker(){
  const topics=await aiTopics(),editor=activeImpactEditor();
  openModal(t('ai.topics.title'),`<p class="helper">${t('ai.topics.help')}</p><fieldset class="ai-topic-list"><legend>${t('ai.topics.builtin')}</legend>${topics.map((tp,i)=>`<label class="inline-check"><input type="checkbox" data-ai-topic="${i}"><span><strong>${esc(tp.name)}</strong><small>${esc(tp.query)}</small></span></label>`).join('')}</fieldset><fieldset class="ai-custom"><legend>${t('ai.topics.custom')}</legend><label for="ai-custom-name">${t('ai.topics.topic')}</label><input id="ai-custom-name" maxlength="40"><label for="ai-custom-query">${t('ai.topics.words')}</label><input id="ai-custom-query" maxlength="300" placeholder="${t('ai.topics.words_placeholder')}"><div class="actions"><button class="btn small" type="button" data-ai="expand">${t('ai.topics.expand')}</button><span class="helper">${t('ai.topics.expand_help')}</span></div><p id="ai-expand-status" class="helper" role="status"></p></fieldset><label class="inline-check"><input type="checkbox" id="ai-include-pending" ${editor.showPending?'checked':''}> ${t('imp.editor.include_pending')}</label><p class="helper">${t('ai.topics.checked',{n:editor.selected.size})}</p><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button class="btn" type="button" data-action="close-modal">${t('common.cancel')}</button><button class="btn primary" type="button" data-ai="preview">${t('ai.topics.preview')}</button></div>`);
  modal.classList.add('ai-dialog');
}
function aiDeskHasText(editor){return !!(editor.title.trim()||(editor.fields.evaluation_notes||'').trim());}
async function aiPreview(){
  const topics=[...modal.querySelectorAll('[data-ai-topic]:checked')].map(i=>aiTopicsCache[Number(i.dataset.aiTopic)]);
  const name=$('#ai-custom-name').value.trim();if(name)topics.push({name,query:$('#ai-custom-query').value.trim()});
  if(!topics.length){$('#form-error').textContent=t('ai.topics.none');return;}
  const editor=activeImpactEditor();
  aiPending={topics,include_unconfirmed:$('#ai-include-pending').checked,source_keys:[...editor.selected.keys()]};
  const p=aiPreviewResult=await api(`/activities/${activity.id}/impact-generate`,'POST',{action:'preview',...aiPending});
  const groups=p.groups.filter(g=>Object.keys(g.sent).length).map(g=>`<li><strong>${esc(g.file)}${g.sheet?` › ${esc(g.sheet)}`:''}</strong>: ${Object.entries(g.sent).map(([k,n])=>`${esc(aiKindLabels[k]?t(aiKindLabels[k]):k)} ${n}`).join(t('common.list_sep'))}<details><summary>${t('ai.preview.columns',{n:g.columns.length})}</summary><ul>${g.columns.map(c=>`<li>${esc(c.label)} · ${c.count}</li>`).join('')}</ul></details></li>`).join('')||`<li>${t('ai.preview.nothing')}</li>`;
  const masked=Object.entries(p.masked).map(([k,n])=>`${esc(k)} ${n}`).join(t('common.list_sep'))||t('ai.preview.nothing_masked');
  const mode=p.topics.some(tp=>tp.mode==='retrieved')?`<strong>${t('ai.preview.retrieved_title')}</strong> ${t('ai.preview.retrieved_text',{budget:fmtNumber(p.budget)})}<ul>${p.topics.map(tp=>`<li>${t('ai.preview.topic_line',{topic:esc(tp.topic),units:tp.units_sent,chars:fmtNumber(tp.chars)})}</li>`).join('')}</ul>`:`<strong>${t('ai.preview.whole_title')}</strong> ${t('ai.preview.whole_text',{budget:fmtNumber(p.budget),chars:fmtNumber(p.chars),units:p.units_sent})}`;
  const hasText=aiDeskHasText(editor);
  openModal(t('ai.preview.title'),`<p>${t('ai.preview.summary',{n:esc(p.topics.length),topics:esc(p.topics.map(tp=>tp.topic).join('、')),model:esc(p.model)})}</p><section class="drawer-section"><h3>${t('ai.preview.included')}</h3><ul class="ai-preview-groups">${groups}</ul><p class="helper">${p.skipped.unchecked?t('ai.preview.unchecked',{n:p.skipped.unchecked}):''}${p.skipped.unconfirmed?t('ai.preview.unconfirmed',{n:p.skipped.unconfirmed}):''}${p.skipped.duplicate_record?t('ai.preview.duplicate',{n:p.skipped.duplicate_record}):''}</p></section><section class="drawer-section"><h3>${t('ai.preview.mode')}</h3><p>${mode}</p></section><section class="drawer-section"><h3>${t('ai.preview.masking')}</h3><p>${t('ai.preview.masked',{masked,terms:p.name_terms})}</p>${p.warnings.map(w=>`<p class="warning-text">${esc(w)}</p>`).join('')}<p class="helper">${t('ai.preview.examples',{examples:esc(p.examples.join(' · ')||t('ai.preview.examples_none'))})}</p></section>${hasText?`<p class="warning-text">${t('ai.preview.has_text')}</p><label class="inline-check"><input type="checkbox" id="ai-overwrite"> ${t('ai.preview.overwrite')}</label>`:''}<p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button class="btn" type="button" data-ai="topics">${t('common.back')}</button><button class="btn primary" type="button" data-ai="send" ${p.ai_enabled?'':'disabled'}>${t('ai.preview.send',{n:p.topics.length})}</button></div>`);
  modal.classList.add('ai-dialog');
}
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
  const editor=activeImpactEditor(),hasText=aiDeskHasText(editor);
  if(hasText&&!$('#ai-overwrite')?.checked){$('#form-error').textContent=t('ai.run.tick_overwrite',{label:t('ai.preview.overwrite')});return;}
  const topics=aiPending.topics,steps=[t('ai.run.preparing'),...topics.map((tp,i)=>t('ai.run.topic',{i:i+1,total:topics.length,name:tp.name})),t('ai.run.verifying'),t('ai.run.done')];
  aiProgress(t('ai.run.title'),steps);
  const p=aiPreviewResult;aiStep(0,'done',t('ai.run.prepared',{mode:p.topics.some(tp=>tp.mode==='retrieved')?t('ai.run.mode_retrieved'):t('ai.mode.whole'),units:p.units_sent,masked:p.masked_total}));
  const ids=[];let target=editor.id?{record_id:editor.id,version:editor.version}:null;
  for(const [i,topic] of topics.entries()){
    if(aiCancel){aiStep(i+1,'skipped',t('ai.run.stopped'));continue;}
    aiStep(i+1,'running');
    try{
      const r=await api(`/activities/${activity.id}/impact-generate`,'POST',{action:'draft',confirmed:true,topic,source_keys:aiPending.source_keys,include_unconfirmed:aiPending.include_unconfirmed,...(target||{})});
      if(r.activity)activity=r.activity;
      if(r.saved){ids.push(r.record_id);target=null;aiStep(i+1,'done',`“${r.heading}” · ${t('ai.view.to_check',{n:r.flags})} · ${aiModeLabel(r.mode)} · ${r.elapsed_s}s`);}
      else aiStep(i+1,'skipped',r.message);
    }catch(error){aiStep(i+1,'error',error.message);}
  }
  const v=steps.length-2;aiStep(v,'running');
  try{const r=await api(`/activities/${activity.id}/impact-generate`,'POST',{action:'verify',record_ids:ids});aiStep(v,'done',t('ai.run.verified',{saved:r.records.length,flagged:r.records.reduce((n,x)=>n+x.flagged,0),stale:r.records.filter(x=>x.stale).length}));}catch(error){aiStep(v,'error',error.message);}
  aiStep(v+1,'done');$('#ai-progress-label').textContent=t('ai.run.done');
  editor.dirty=false;
  aiFinish(`<button class="btn" type="button" data-ai="to-list">${t('imp.desk.back')}</button>${ids.length?`<button class="btn primary" type="button" data-ai="open-draft" data-id="${ids[0]}">${t('ai.run.open_first')}</button>`:''}`);
}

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
    if(action==='start')await aiStart();
    if(action==='start-new'){setButtonBusy(button,true);await openImpact(null);await aiStart();}
    if(action==='topics')await aiTopicPicker();
    if(action==='expand'){
      const name=$('#ai-custom-name').value.trim();if(!name){$('#ai-expand-status').textContent=t('ai.expand.enter');return;}
      setButtonBusy(button,true);$('#ai-expand-status').textContent=t('ai.expand.asking');
      const r=await api('/impact-topics/expand','POST',{name});$('#ai-custom-query').value=r.query;$('#ai-expand-status').textContent=t('ai.expand.done');setButtonBusy(button,false);
    }
    if(action==='preview'){setButtonBusy(button,true);await aiPreview();}
    if(action==='send')await aiRun();
    if(action==='cancel'){aiCancel=true;button.disabled=true;button.textContent=t('ai.progress.stopping');}
    if(action==='to-list'){modal.close();impactEditors.delete(activity.id);renderWorkspace();}
    if(action==='open-draft'){modal.close();const editor=activeImpactEditor();if(editor)editor.dirty=false;await openImpact(activity.records.find(r=>r.id===id));}
    if(action==='integrate-pick')aiIntegratePicker();
    if(action==='integrate')await aiIntegrate();
    if(action==='examples')await aiExamples();
    if(action==='example-delete'){if(!confirm(t('ai.ex.confirm_delete')))return;await aiExamples(await api(`/impact-examples/${id}`,'DELETE'));}
    if(action==='example-from-record'){setButtonBusy(button,true);await api('/impact-examples','POST',{record_id:activeImpactEditor().id});setButtonBusy(button,false);toast(t('ai.ex.added_library'));}
  }catch(error){const message=$('#form-error')||$('#impact-error');if(message)message.textContent=error.message;else toast(error.message);if(button.isConnected)setButtonBusy(button,false);}
});
route();
