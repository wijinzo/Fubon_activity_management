'use strict';
// Evidence preparation and Impact authoring. Deliberately no simulated AI responses.
const purposeLabels={photo:'Activity photo',audio:'Short audio',document:'Brief / document',attendance:'Attendance sheet',survey:'Questionnaire responses',excel:'Activity Excel',evidence:'Supporting evidence only'};
const purposeAccept={photo:'.png,.jpg,.jpeg,.webp',audio:'.mp3,.wav,.m4a',document:'.pdf,.txt,.docx,.png,.jpg,.jpeg,.webp',attendance:'.pdf,.png,.jpg,.jpeg,.webp,.xlsx,.csv',survey:'.xlsx,.csv',excel:'.xlsx,.xls',evidence:'.png,.jpg,.jpeg,.webp,.mp3,.wav,.m4a,.mp4,.mov,.pdf,.txt,.docx,.csv,.xlsx,.xls'};
const purposeOptions=selected=>Object.entries(purposeLabels).map(([key,text])=>`<option value="${key}" ${key===selected?'selected':''}>${text}</option>`).join('');
const processingLabels={awaiting_integration:'Waiting for integration',manual_ready:'Manual content available',not_requested:'No extraction requested'};
const impactEditors=new Map();
let preparationDirty=false;

function preparationStatus(file){
  const p=file.preparation;
  return p?`${badge(p.review_status)}<span class="subtext">${esc(processingLabels[p.processing_status])}</span>`:badge(file.status);
}
const baseEvidencePanel=evidencePanel;
evidencePanel=function(){
  const html=baseEvidencePanel();
  const container=document.createElement('div');container.innerHTML=html;
  container.firstElementChild.classList.add('evidence-workspace');
  for(const button of container.querySelectorAll('[data-work="evidence-detail"]')){
    const file=activity.files.find(f=>f.id===button.dataset.id), row=button.closest('tr');
    if(file?.preparation){
      row.cells[1].innerHTML=preparationStatus(file);
      const meta=row.querySelector('.subtext');meta.textContent=`${purposeLabels[file.preparation.purpose]} · ${(file.size/1024).toFixed(1)} KB`;
    }
    button.textContent='Review source';
  }
  return container.innerHTML;
};

const baseEvidenceDetail=evidenceDetail;
evidenceDetail=function(file){
  baseEvidenceDetail(file);
  modal.querySelector('.modal-head').insertAdjacentHTML('afterend',`<section class="preparation-summary"><p>${file.preparation?esc(purposeLabels[file.preparation.purpose]):'Source file'} · ${file.preparation?esc(processingLabels[file.preparation.processing_status]):'Original saved'}</p><button class="btn primary" data-impact="prepare" data-id="${file.id}">Edit prepared content</button></section>`);
};

function sourcePreview(file){
  const ext=file.name.split('.').pop().toLowerCase(),url=`/api/files/${file.id}/content`;
  if(['png','jpg','jpeg','webp'].includes(ext))return `<img class="evidence-preview" src="${url}" alt="${esc(file.name)}">`;
  if(['mp3','wav','m4a'].includes(ext))return `<audio controls src="${url}" aria-label="${esc(file.name)}"></audio>`;
  return `<p class="helper">Open the original alongside the prepared content to check it.</p>`;
}
function attendanceRow(row={name:'',signature:'unclear',name_unclear:false}){
  return `<tr data-attendance-row><td><input data-attendance-name aria-label="Participant name" maxlength="160" value="${esc(row.name)}"><label class="inline-check"><input type="checkbox" data-name-unclear ${row.name_unclear?'checked':''}> Unclear name</label></td><td><select data-signature aria-label="Signature state">${[['present','Mark present'],['blank','Blank'],['unclear','Unclear']].map(([v,t])=>`<option value="${v}" ${row.signature===v?'selected':''}>${t}</option>`).join('')}</select></td><td data-attendance-state></td><td><button class="btn small" type="button" data-prep-remove aria-label="Remove attendance row">${icon('trash')}</button></td></tr>`;
}
function surveyRow(row={question:'',answer:'',response_ref:''}){
  return `<div class="survey-row" data-survey-row><label>Question<textarea data-question maxlength="2000" required>${esc(row.question)}</textarea></label><label>Answer<textarea data-answer maxlength="10000">${esc(row.answer)}</textarea></label><label>Anonymous response reference<input data-response-ref maxlength="160" value="${esc(row.response_ref)}"></label><button class="btn small" type="button" data-prep-remove>Remove answer</button></div>`;
}
function collectAttendance(){return [...modal.querySelectorAll('[data-attendance-row]')].map(row=>({name:row.querySelector('[data-attendance-name]').value.trim(),signature:row.querySelector('[data-signature]').value,name_unclear:row.querySelector('[data-name-unclear]').checked}));}
function attendanceState(row){return row.name_unclear||row.signature==='unclear'?'needs_review':row.name?(row.signature==='present'?'present':'absent'):row.signature==='present'?'needs_review':'ignored';}
function updateAttendanceCounts(){
  const states={present:0,absent:0,needs_review:0,ignored:0},labels={present:'Present',absent:'Absent',needs_review:'Needs review',ignored:'Blank row'};
  collectAttendance().forEach((row,i)=>{const state=attendanceState(row);states[state]++;modal.querySelectorAll('[data-attendance-state]')[i].innerHTML=`<span class="badge ${state==='needs_review'?'amber':state==='present'?'green':'outline'}">${labels[state]}</span>`;});
  const counts=modal.querySelector('#attendance-counts');if(counts)counts.textContent=`Present ${states.present} · Absent ${states.absent} · Needs review ${states.needs_review} · Blank rows ${states.ignored}`;
}
function prepareFile(file){
  const p=file.preparation,ext=file.name.split('.').pop().toLowerCase();
  const inferred=['png','jpg','jpeg','webp'].includes(ext)?'photo':['mp3','wav','m4a'].includes(ext)?'audio':['xlsx','xls'].includes(ext)?'excel':['mp4','mov'].includes(ext)?'evidence':'document';
  let purpose=p?.purpose||inferred;
  const initial=p?.payload||{text:'',location:'',attendance_rows:[],survey_rows:[]};
  openModal('Prepare evidence',`<div class="preparation-grid"><aside><h3>${esc(file.name)}</h3>${sourcePreview(file)}<a class="btn" href="/api/files/${file.id}" target="_blank" rel="noopener">Download original</a>${ext==='xlsx'?`<button class="btn" type="button" data-work="raw" data-id="${file.id}">Raw data / mapping</button>`:''}<p class="helper">Content entered here is human-authored. OCR, transcription and AI extraction are not connected.</p><button class="btn" type="button" data-impact="process" data-id="${file.id}">Check processing availability</button><p id="process-message" class="helper" role="status"></p></aside><form id="preparation-form"><label for="prep-purpose">File purpose</label><select id="prep-purpose">${purposeOptions(purpose)}</select><div id="prepared-fields"></div><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button type="button" class="btn" data-impact="prep-close">Cancel</button><button type="submit" class="btn">Save for review</button><button type="submit" class="btn primary" data-prep-confirm>Save and confirm source</button></div></form></div>`);
  modal.classList.add('preparation-dialog');
  const renderFields=data=>{
    $('#prepared-fields').innerHTML=`<label for="prep-text">${purpose==='audio'?'Transcript':purpose==='photo'?'Description':'Prepared text / notes'}</label><textarea id="prep-text" maxlength="50000" rows="7">${esc(data.text)}</textarea><label for="prep-location">Source location</label><input id="prep-location" maxlength="300" value="${esc(data.location)}" placeholder="Page, worksheet / row, or audio segment">${purpose==='document'?'<p class="helper">A brief describes planned activity, not verified outcomes.</p>':''}${purpose==='attendance'?`<h3>Attendance rows</h3><p class="helper">For a pre-filled roster: name + signature mark = present. Uncertain rows need review. Counts are not unique beneficiaries.</p><p id="attendance-counts" class="attendance-counts" role="status"></p><div class="table-scroll"><table class="dense-table"><thead><tr><th>Name</th><th>Signature</th><th>Result</th><th>Action</th></tr></thead><tbody id="attendance-rows">${data.attendance_rows.map(attendanceRow).join('')}</tbody></table></div><button class="btn" type="button" id="add-attendance">Add attendance row</button>`:''}${purpose==='survey'?`<h3>Questionnaire answers</h3><p class="helper">Use anonymous references. Automatic CSV parsing and question-type statistics are not connected yet.</p><div id="survey-rows">${data.survey_rows.map(surveyRow).join('')}</div><button class="btn" type="button" id="add-survey">Add answer</button>`:''}`;
    $('#add-attendance')?.addEventListener('click',()=>{$('#attendance-rows').insertAdjacentHTML('beforeend',attendanceRow());preparationDirty=true;updateAttendanceCounts();});
    $('#add-survey')?.addEventListener('click',()=>{$('#survey-rows').insertAdjacentHTML('beforeend',surveyRow());preparationDirty=true;});
    updateAttendanceCounts();
  };
  renderFields(initial);preparationDirty=false;
  $('#prep-purpose').onchange=e=>{
    if(!confirm('Changing purpose clears unsaved prepared fields. Continue?')){e.target.value=purpose;return;}
    purpose=e.target.value;preparationDirty=true;renderFields({text:'',location:'',attendance_rows:[],survey_rows:[]});
  };
  $('#preparation-form').oninput=()=>{preparationDirty=true;updateAttendanceCounts();};
  $('#preparation-form').onclick=e=>{const remove=e.target.closest('[data-prep-remove]');if(remove){remove.closest('[data-attendance-row],[data-survey-row]').remove();preparationDirty=true;updateAttendanceCounts();}};
  $('#preparation-form').onsubmit=async e=>{
    e.preventDefault();const status=e.submitter?.hasAttribute('data-prep-confirm')?'confirmed':'pending_review';
    const payload={text:$('#prep-text').value,location:$('#prep-location').value,attendance_rows:collectAttendance(),survey_rows:[...modal.querySelectorAll('[data-survey-row]')].map(row=>({question:row.querySelector('[data-question]').value,answer:row.querySelector('[data-answer]').value,response_ref:row.querySelector('[data-response-ref]').value}))};
    await formSubmit(e.target,async()=>{activity=await api(`/files/${file.id}/preparation`,'PATCH',{purpose,payload,revision:p?.revision||0,review_status:status});preparationDirty=false;modal.close();renderWorkspace();toast(status==='confirmed'?'Source confirmed. Indexing is not connected.':'Prepared content saved for review.');});
  };
}

function activeImpactEditor(){return impactEditors.get(activity?.id);}
function impactPanel(){
  const editor=activeImpactEditor(),records=activity.records.filter(r=>r.category==='impact'&&r.review_status!=='excluded');
  return `<div class="impact-heading"><div><h2>Impact</h2><p>Draft outcomes and check the evidence behind them.</p></div><button type="button" class="btn primary" data-impact="new">${icon('plus')} New Impact draft</button></div>${editor?impactEditorPanel(editor):`<div class="impact-list">${records.length?`<table class="dense-table"><thead><tr><th>Outcome / topic</th><th>Review</th><th>Evidence</th><th>Action</th></tr></thead><tbody>${records.map(r=>`<tr><td><strong>${esc(r.title)}</strong>${r.citations_stale?'<span class="subtext warning-text">Sources changed — review needed</span>':''}</td><td>${badge(r.review_status)}</td><td>${r.citations?.length||0} citations</td><td><button type="button" class="btn small" data-impact="open" data-id="${r.id}">Open draft</button></td></tr>`).join('')}</tbody></table>`:empty('No Impact drafts yet','Start a draft and select evidence from this activity.')}</div><p class="impact-note">AI generation and RAG are not connected. Manual drafting and source review are available.</p>`}`;
}
function impactEditorPanel(editor){
  return `<div class="impact-editor" data-ui><section class="impact-writing"><div class="section-head"><h3>${editor.id?'Edit Impact':'New Impact'}</h3><button class="btn small" type="button" data-impact="back">Back to drafts</button></div><form id="impact-form"><label for="impact-title">Outcome / topic</label><input id="impact-title" maxlength="180" required value="${esc(editor.title)}"><label for="impact-method">Evaluation method</label><input id="impact-method" maxlength="500" value="${esc(editor.fields.evaluation_method||'')}"><label for="impact-notes">Impact draft</label><textarea id="impact-notes" rows="9" maxlength="10000">${esc(editor.fields.evaluation_notes||'')}</textarea><label for="impact-results">Quantitative results</label><textarea id="impact-results" rows="3" maxlength="10000">${esc(editor.fields.quantitative_results||'')}</textarea><label for="impact-limitations">Limitations / missing evidence</label><textarea id="impact-limitations" rows="3" maxlength="10000">${esc(editor.fields.limitations||'')}</textarea><details><summary>Additional evidence reference</summary><textarea id="impact-reference" aria-label="Additional evidence reference" maxlength="10000">${esc(editor.fields.evidence_reference||'')}</textarea><p class="helper">Selected citations replace this reference when saved.</p></details><div class="ai-availability"><button class="btn" type="button" disabled aria-describedby="ai-generation-note">Generate with AI</button><span id="ai-generation-note">AI / RAG not connected</span></div><p id="impact-error" class="form-error" role="alert"></p><p id="impact-save-state" class="helper" role="status">${editor.dirty?'Unsaved changes':editor.id?'Saved · '+(activity.records.find(r=>r.id===editor.id)?.review_status==='confirmed'?'Confirmed':'Pending review'):'Not saved yet'}</p><div class="actions"><button class="btn primary" type="submit">Save draft</button><button class="btn" type="button" data-impact="confirm" ${!editor.id||editor.dirty?'disabled':''}>Confirm Impact</button><button class="btn" type="button" data-impact="reopen" ${!editor.id?'disabled':''}>Return to review</button></div></form></section><aside class="impact-evidence"><div class="section-head"><h3>Evidence</h3><a class="text-link" href="#activity/${activity.id}/evidence">Manage / upload</a></div><p class="helper">Current activity only. Select sources and cite them as [1], [2] in the draft. Planning documents provide context, not outcome proof.</p><label for="impact-source-filter">Find source text</label><input id="impact-source-filter" type="search" value="${esc(editor.query||'')}"><label class="inline-check"><input id="impact-show-pending" type="checkbox" ${editor.showPending?'checked':''}> Include unconfirmed sources</label><p class="helper">Embedding / RAG is not connected. This is a manual source list with keyword filtering.</p><div id="impact-source-list">${renderImpactSources(editor)}</div><section class="citation-section"><h3>Selected citations</h3><div id="impact-citations">${renderImpactCitations(editor)}</div></section></aside></div>`;
}
function renderImpactSources(editor){
  const query=(editor.query||'').toLowerCase();
  const visible=editor.sources.filter(s=>(editor.showPending||s.review_status==='confirmed')&&`${s.title} ${s.text}`.toLowerCase().includes(query));
  return visible.length?visible.map(s=>`<article class="source-choice"><label><input type="checkbox" data-impact-source="${esc(s.key)}" ${editor.selected.has(s.key)?'checked':''}><span><strong>${esc(s.title)}</strong><small>${esc(s.purpose)} · ${esc(s.location||'Original source')}</small></span></label>${badge(s.review_status)}<p>${esc(s.text.slice(0,220))}${s.text.length>220?'…':''}</p><button type="button" class="text-link" data-impact="inspect" data-key="${esc(s.key)}">Read source</button></article>`).join(''):'<p class="helper">No matching sources. Prepare and confirm content in Evidence, or include unconfirmed sources for drafting.</p>';
}
function renderImpactCitations(editor){
  return [...editor.selected.values()].map((s,i)=>{
    const current=editor.sources.find(item=>item.key===s.key),stale=!current||current.fingerprint!==s.fingerprint;
    return `<article class="citation-item"><button class="text-link" type="button" data-impact="inspect-selected" data-key="${esc(s.key)}">[${i+1}] ${esc(s.title)}</button><small>${esc(s.location||'Original source')}</small>${stale?'<p class="warning-text">Source changed or removed. Review before refreshing.</p>':''}${current?.review_status!=='confirmed'?'<p class="warning-text">Source is not confirmed.</p>':''}<div class="actions">${stale&&current?`<button type="button" class="btn small" data-impact="refresh-citation" data-key="${esc(s.key)}">Use current source</button>`:''}<button type="button" class="btn small" data-impact="remove-citation" data-key="${esc(s.key)}">Remove</button></div></article>`;
  }).join('')||'<p class="helper">No citations selected.</p>';
}
async function openImpact(record=null){
  const existing=activeImpactEditor();
  if(existing?.dirty&&!confirm('Discard unsaved Impact changes?'))return;
  const result=await api(`/activities/${activity.id}/impact-sources`);
  const editor={id:record?.id||null,version:record?.draft_version||0,title:record?.title||'',fields:{...record?.fields},sources:result.sources,selected:new Map((record?.citations||[]).map(c=>[c.key,c])),dirty:false,showPending:false,query:''};
  impactEditors.set(activity.id,editor);currentCategory='impact';renderWorkspace();$('#impact-title')?.focus();
}
function syncImpactSelection(){
  const editor=activeImpactEditor();$('#impact-citations').innerHTML=renderImpactCitations(editor);$('#impact-source-list').innerHTML=renderImpactSources(editor);
  $('#impact-save-state').textContent='Unsaved changes';$('[data-impact="confirm"]').disabled=true;
}
async function saveImpact(){
  const editor=activeImpactEditor(),button=$('#impact-form [type="submit"]');
  if(editor.saving)return;editor.saving=true;
  setButtonBusy(button,true);$('#impact-error').textContent='';
  try{
    const result=await api(editor.id?`/records/${editor.id}/impact-draft`:`/activities/${activity.id}/impact-drafts`,editor.id?'PATCH':'POST',{title:editor.title,fields:editor.fields,version:editor.version,selected_sources:[...editor.selected.values()].map(s=>({key:s.key,fingerprint:s.fingerprint}))});
    activity=result.activity;const saved=activity.records.find(r=>r.id===result.record_id);editor.id=saved.id;editor.version=saved.draft_version;editor.fields={...saved.fields};editor.selected=new Map(saved.citations.map(c=>[c.key,c]));editor.dirty=false;renderWorkspace();toast('Impact draft saved for review.');
  }catch(error){$('#impact-error').textContent=error.message;}finally{editor.saving=false;if(button.isConnected)setButtonBusy(button,false);}
}
const originalDataBody=dataBody;
dataBody=function(){return workspacePage==='data'&&currentCategory==='impact'?impactPanel():originalDataBody();};
const originalRenderWorkspace=renderWorkspace;
renderWorkspace=function(){
  originalRenderWorkspace();
  if(workspacePage!=='data'||currentCategory!=='impact')return;
  const add=main.querySelector('[data-action="add-record"]');if(add)add.remove();
  const editor=activeImpactEditor();if(!editor)return;
  main.querySelector('.impact-evidence .section-head').insertAdjacentHTML('beforeend','<button class="btn small" type="button" data-impact="refresh-sources">Refresh sources</button>');
  const names={'impact-title':'title','impact-method':'evaluation_method','impact-notes':'evaluation_notes','impact-results':'quantitative_results','impact-limitations':'limitations','impact-reference':'evidence_reference'};
  for(const [id,key] of Object.entries(names))document.getElementById(id).oninput=e=>{key==='title'?editor.title=e.target.value:editor.fields[key]=e.target.value;editor.dirty=true;$('#impact-save-state').textContent='Unsaved changes';$('[data-impact="confirm"]').disabled=true;};
  $('#impact-form').onsubmit=e=>{e.preventDefault();saveImpact();};
  $('#impact-source-filter').oninput=e=>{editor.query=e.target.value;$('#impact-source-list').innerHTML=renderImpactSources(editor);};
  $('#impact-show-pending').onchange=e=>{editor.showPending=e.target.checked;$('#impact-source-list').innerHTML=renderImpactSources(editor);};
};
document.addEventListener('change',e=>{
  const input=e.target.closest('[data-impact-source]');if(!input)return;
  const editor=activeImpactEditor(),source=editor.sources.find(s=>s.key===input.dataset.impactSource);
  input.checked?editor.selected.set(source.key,source):editor.selected.delete(source.key);editor.dirty=true;syncImpactSelection();
});
document.addEventListener('click',async e=>{
  const close=e.target.closest('[data-action="close-modal"],[data-impact="prep-close"]');
  if(close&&modal.classList.contains('preparation-dialog')){
    e.preventDefault();e.stopImmediatePropagation();if(preparationDirty&&!confirm('Discard unsaved source changes?'))return;preparationDirty=false;modal.close();return;
  }
  const button=e.target.closest('[data-impact]');if(!button||button.disabled)return;
  e.preventDefault();e.stopImmediatePropagation();
  const action=button.dataset.impact,id=button.dataset.id,key=button.dataset.key;
  try{
    if(action==='prepare')prepareFile(activity.files.find(f=>f.id===id));
    if(action==='process'){setButtonBusy(button,true);const result=await api(`/files/${id}/process`,'POST',{});$('#process-message').textContent=result.message;setButtonBusy(button,false);}
    if(action==='new'||action==='open'){setButtonBusy(button,true);await openImpact(action==='open'?activity.records.find(r=>r.id===id):null);if(button.isConnected)setButtonBusy(button,false);}
    const editor=activeImpactEditor();
    if(action==='refresh-sources'){
      setButtonBusy(button,true);const result=await api(`/activities/${activity.id}/impact-sources`);editor.sources=result.sources;renderWorkspace();toast('Source list refreshed. Existing citation snapshots are unchanged.');
    }
    if(action==='back'){if(editor.dirty&&!confirm('Discard unsaved Impact changes?'))return;impactEditors.delete(activity.id);renderWorkspace();}
    if(action==='remove-citation'||action==='refresh-citation'){if(action==='remove-citation')editor.selected.delete(key);else editor.selected.set(key,editor.sources.find(s=>s.key===key));editor.dirty=true;syncImpactSelection();}
    if(action==='inspect'||action==='inspect-selected'){
      const source=action==='inspect-selected'?editor.selected.get(key):editor.sources.find(s=>s.key===key);
      openModal('Source evidence',`<h3>${esc(source.title)}</h3><p>${esc(source.location||'Original source')} · ${esc(source.purpose)}</p>${badge(source.review_status)}<pre class="source-quote">${esc(source.text)}</pre>${source.file_id?`<a class="btn" href="/api/files/${source.file_id}" target="_blank" rel="noopener">Download original</a>`:'<p class="helper">Activity record. Review the source in Data.</p>'}<p class="helper">A citation shows provenance, not proof that the Impact interpretation is correct.</p>`);
    }
    if(action==='confirm'||action==='reopen'){
      if(action==='confirm'&&!confirm('Confirm that the draft and its source evidence have been reviewed?'))return;
      setButtonBusy(button,true);activity=await api(`/records/${editor.id}/${action==='confirm'?'confirm':'reopen'}`,'POST',{});renderWorkspace();toast(action==='confirm'?'Impact confirmed for reporting.':'Impact returned to review.');
    }
  }catch(error){const message=$('#impact-error')||$('#form-error');if(message)message.textContent=error.message;else toast(error.message);if(button.isConnected)setButtonBusy(button,false);}
},true);
const baseOpenModalImpact=openModal;
openModal=function(title,content){modal.classList.remove('preparation-dialog');preparationDirty=false;baseOpenModalImpact(title,content);};
modal.addEventListener('cancel',e=>{if(modal.classList.contains('preparation-dialog')&&preparationDirty&&!confirm('Discard unsaved source changes?'))e.preventDefault();else preparationDirty=false;});
window.addEventListener('beforeunload',e=>{if(preparationDirty||[...impactEditors.values()].some(editor=>editor.dirty)){e.preventDefault();e.returnValue='';}});
route();
