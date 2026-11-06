'use strict';
// Evidence preparation and Impact authoring. AI drafting (impact_ai.py) runs only after a confirmed preview; no simulated AI responses.
const purposeLabels={photo:'Activity photo',audio:'Short audio',document:'Brief / document',attendance:'Attendance sheet',survey:'Questionnaire responses',excel:'Activity Excel',evidence:'Other'};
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
    const file=activity.files.find(f=>f.id===button.dataset.id), row=button.closest('tr'), purpose=file&&filePurpose(file);
    if(file?.preparation)row.cells[1].innerHTML=preparationStatus(file);
    if(purpose){const meta=row.querySelector('.subtext');meta.textContent=`${purposeLabels[purpose]} · ${(file.size/1024).toFixed(1)} KB`;}
    button.textContent='Details';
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
  if(c.identity)return '<span class="muted">Values hidden (identifies respondents)</span>';
  if(!c.answered)return '<span class="muted">No answers</span>';
  if(c.distribution)return `${c.distribution.map(d=>`${esc(d.value)} ${d.count}`).join(' · ')}${c.invalid?` · Invalid ${c.invalid}`:''}<span class="subtext">Positive (${esc(c.positive.options.join(' + '))}) ${(c.positive.share*100).toFixed(1)}%</span>`;
  if(c.options)return `${c.options.slice(0,8).map(o=>`${esc(String(o.value).slice(0,40))} ${o.count}`).join(' · ')}${c.separator?`<span class="subtext">Respondents per option · separator: ${esc(c.separator_name)}</span>`:''}`;
  if(c.average_length!=null)return `Average ${c.average_length} characters${c.list_items?`<span class="subtext">約略統計 (approximate) · frequent items: ${c.list_items.items.map(i=>`${esc(String(i.value).slice(0,40))} ${i.count}`).join(' · ')}</span>`:''}`;
  return '<span class="muted">Answered count only</span>';
}
function statisticsSection(file){
  const sheets=file.survey_stats||[],sheet=/\.(xlsx|xls|csv)$/i.test(file.name);
  if(!sheets.length)return sheet||filePurpose(file)==='survey'?`<section class="drawer-section"><h3>Column statistics</h3><p class="muted">Statistics are computed when a questionnaire worksheet is imported through Questionnaire setup.</p></section>`:'';
  const typeName=type=>(surveyTypes.find(([v])=>v===type)||[type,label(type)])[1];
  return `<section class="drawer-section"><h3>Column statistics</h3><p class="helper">Computed by the program at import time from the kept rows. They describe answers, not outcomes.</p>${sheets.map(sheet=>`<h4 class="stats-sheet">${esc(sheet.sheet_name)} <span class="muted">· ${sheet.columns[0]?.responses??0} responses</span></h4><div class="table-scroll"><table class="dense-table stats-table"><thead><tr><th>Column</th><th>Question</th><th>Type</th><th>Answered</th><th>Statistics</th></tr></thead><tbody>${sheet.columns.map(c=>`<tr><td>${esc(c.letter)}</td><td>${esc(c.header)}</td><td>${esc(typeName(c.type))}</td><td>${c.answered}</td><td>${columnStatsHtml(c)}</td></tr>`).join('')}</tbody></table></div>`).join('')}</section>`;
}
evidenceDetail=function(file){
  if(!file)return;
  const p=file.preparation,purpose=filePurpose(file),ext=file.name.split('.').pop().toLowerCase(),url=`/api/files/${file.id}/content`;
  const records=activity.records.filter(r=>r.source.file_id===file.id||r.evidence_ids.includes(file.id));
  const imported=records.filter(r=>r.source.file_id===file.id);
  const byCategory=Object.keys(definitions).map(c=>[c,imported.filter(r=>r.category===c).length]).filter(([,n])=>n);
  const inline=['png','jpg','jpeg','webp','mp4','mov','mp3','wav','m4a'].includes(ext);
  const preview=['png','jpg','jpeg','webp'].includes(ext)?`<img class="evidence-preview" src="${url}" alt="${esc(file.name)}">`:['mp4','mov'].includes(ext)?`<video class="evidence-preview" src="${url}" controls></video>`:['mp3','wav','m4a'].includes(ext)?`<audio src="${url}" controls></audio>`:'';
  const info=[['File type',label(file.kind)],['Purpose',purpose?purposeLabels[purpose]:'Not specified (legacy upload)'],['Size',`${(file.size/1024).toFixed(1)} KB`],['Uploaded',new Date(file.created_at).toLocaleString('en-GB')],['Imported records',byCategory.length?byCategory.map(([c,n])=>`${label(c)} ${n}`).join(' · '):'None'],['Linked to records',String(records.length-imported.length)]];
  openModal(file.name,`<div class="drawer-status">${badge(file.status)}${p?badge(p.review_status):''}<span>${esc(purpose?purposeLabels[purpose]:label(file.kind))}</span></div><div class="drawer-actions">${inline?`<a class="btn small" href="${url}" target="_blank" rel="noopener">Open original</a>`:''}${ext==='xlsx'?`<button class="btn small ${file.status==='needs_setup'?'primary':''}" data-work="survey" data-id="${file.id}">Questionnaire setup</button><button class="btn small" data-work="raw" data-id="${file.id}">Workbook view</button>`:''}<button class="btn small" data-impact="prepare" data-id="${file.id}">${p?'Edit prepared content':'Add prepared content'}</button><a class="btn small" href="/api/files/${file.id}">${icon('download')} Download</a><button class="btn small danger-text" data-impact="delete-file" data-id="${file.id}">${icon('trash')} Delete</button></div>${preview?`<section class="drawer-section"><h3>Preview</h3>${preview}</section>`:''}<section class="drawer-section"><h3>File details</h3><dl class="info-grid">${info.map(([k,v])=>`<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl></section><section class="drawer-section"><h3>Preparation and review</h3>${p?`<dl class="info-grid"><div><dt>Review status</dt><dd>${badge(p.review_status)}</dd></div><div><dt>Processing</dt><dd>${esc(processingLabels[p.processing_status]||p.processing_status)}</dd></div><div><dt>Revision</dt><dd>${p.revision}</dd></div><div><dt>Updated</dt><dd>${esc(new Date(p.updated_at).toLocaleString('en-GB'))}</dd></div>${p.attendance_summary&&p.payload.attendance_rows.length?`<div><dt>Attendance rows</dt><dd>Present ${p.attendance_summary.present} · Absent ${p.attendance_summary.absent} · Needs review ${p.attendance_summary.needs_review}</dd></div>`:''}</dl>`:`<p class="muted">${purpose==='survey'?'Questionnaire workbook: answers are imported through Questionnaire setup and reviewed as Data records.':'No prepared content. Add it manually to use this file as Impact evidence.'}</p>`}<p class="helper">OCR, transcription and AI extraction are not connected.</p></section><section class="drawer-section"><h3>Processing details</h3>${file.warning?`<p class="upload-notice">${esc(file.warning)}</p>`:'<p class="muted">No processing warnings.</p>'}</section>${statisticsSection(file)}<section class="drawer-section"><div class="section-head"><h3>Related records</h3><button class="btn small" data-work="describe" data-id="${file.id}">Add description</button></div>${records.map(r=>`<div class="evidence-record"><button class="cell-link" data-work="detail" data-id="${r.id}">${esc(r.title)}</button>${badge(r.review_status)}<small>${esc(label(r.category))}${r.source.file_id===file.id?' · imported from this file':' · linked evidence'}</small></div>`).join('')||'<p class="muted">No related records yet.</p>'}</section>`);
  modal.classList.add('detail-drawer');
};
async function confirmFileDeletion(id){
  const d=await api(`/files/${id}/deletion`);
  const categories=Object.keys(definitions).filter(c=>d.records_by_category[c]).map(c=>`${label(c)} ${d.records_by_category[c]}`);
  openModal('Delete file',`<p><strong>${esc(d.file_name)}</strong> will be permanently deleted from this workspace. To use it again, upload it again.</p><ul class="deletion-list"><li><strong>Imported records: ${d.records}</strong>${categories.length?` (${esc(categories.join(' · '))})`:''} — deleted, with their evidence links and review decisions.</li><li><strong>Evidence links: ${d.evidence_links}</strong> — removed.${d.linked_records.length?` ${d.linked_records.length} other record${d.linked_records.length===1?'':'s'} linked to this file return to pending review.`:''}</li><li><strong>Workbook review:</strong> ${d.row_decisions} row decisions, ${d.column_settings} column settings, ${d.resolutions} resolved checklist items${d.survey_statistics?`, ${d.survey_statistics} questionnaire statistics`:''} — deleted.</li><li><strong>Preparation:</strong> ${d.preparation?`revision ${d.preparation.revision} (${esc(label(d.preparation.review_status))}) — deleted.`:'none.'}</li><li><strong>Impact drafts citing this file: ${d.impact_drafts.length}</strong>${d.impact_drafts.length?` — kept, with their citation snapshots. Their citations become stale, they return to pending review and cannot be confirmed until the citations are removed or replaced.<ul>${d.impact_drafts.map(r=>`<li>${esc(r.title)}</li>`).join('')}</ul>`:'.'}</li></ul><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button class="btn" type="button" data-action="close-modal">Cancel</button><button class="btn danger" type="button" data-impact="delete-file-confirm" data-id="${esc(id)}">Delete file permanently</button></div>`);
}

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
  let purpose=p?.purpose||filePurpose(file)||inferred;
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
// Source tree: file › Data category › question/column › source. Impact records are never sources.
function sourceTree(visible){
  const categories=Object.keys(definitions).filter(c=>c!=='impact'),files=new Map();
  const fileOrder=[...activity.files.map(f=>f.id),'_none'];
  for(const s of visible){
    const g=s.group||{file_id:s.file_id,category:'observations',column:'other',column_label:'Other sources'};
    const fileKey=g.file_id&&activity.files.some(f=>f.id===g.file_id)?g.file_id:'_none';
    if(!files.has(fileKey))files.set(fileKey,{id:'f:'+fileKey,label:fileKey==='_none'?'Records not tied to a file':activity.files.find(f=>f.id===fileKey).name,depth:0,children:new Map()});
    const file=files.get(fileKey),category=categories.includes(g.category)?g.category:'observations';
    if(!file.children.has(category))file.children.set(category,{id:`${file.id}|c:${category}`,label:label(category),depth:1,order:categories.indexOf(category),children:new Map()});
    const node=file.children.get(category),column=g.column||'other';
    if(!node.children.has(column))node.children.set(column,{id:`${node.id}|q:${column}`,label:g.column_label||'Sources',depth:2,sources:[]});
    node.children.get(column).sources.push(s);
  }
  return [...files.values()].sort((a,b)=>fileOrder.indexOf(a.id.slice(2))-fileOrder.indexOf(b.id.slice(2))).map(file=>({...file,children:[...file.children.values()].sort((a,b)=>a.order-b.order).map(c=>({...c,children:[...c.children.values()]}))}));
}
function nodeKeys(node){return node.sources?node.sources.map(s=>s.key):node.children.flatMap(nodeKeys);}
function sourceLeaf(editor,s){
  return `<li class="source-leaf"><article class="source-choice"><label><input type="checkbox" data-impact-source="${esc(s.key)}" ${editor.selected.has(s.key)?'checked':''}><span><strong>${esc(s.title)}</strong><small>${esc(s.purpose)} · ${esc(s.location||'Original source')}</small></span></label>${badge(s.review_status)}<p>${esc(s.text.slice(0,220))}${s.text.length>220?'…':''}</p><button type="button" class="text-link" data-impact="inspect" data-key="${esc(s.key)}">Read source</button></article></li>`;
}
function sourceNode(editor,node){
  const keys=nodeKeys(node),selected=keys.filter(k=>editor.selected.has(k)).length;
  editor.treeKeys.set(node.id,keys);
  const open=(editor.query||'').trim()?true:(node.depth===0)!==editor.toggled.has(node.id);
  const children=!open?'':node.sources?node.sources.map(s=>sourceLeaf(editor,s)).join(''):node.children.map(child=>child.sources&&child.sources.length===1?sourceLeaf(editor,child.sources[0]):sourceNode(editor,child)).join('');
  return `<li class="source-node depth-${node.depth}" role="treeitem" aria-expanded="${open}"><div class="source-node-row"><button type="button" class="tree-toggle" data-impact="toggle-node" data-node="${esc(node.id)}" aria-expanded="${open}" aria-label="${open?'Collapse':'Expand'} ${esc(node.label)}">${open?'▾':'▸'}</button><label class="inline-check"><input type="checkbox" data-impact-node="${esc(node.id)}" ${selected&&selected===keys.length?'checked':''} ${selected&&selected<keys.length?'data-indeterminate':''} aria-label="Select all sources in ${esc(node.label)}"><span class="node-label">${esc(node.label)}</span></label><span class="node-count" title="Selected / sources">${selected?`${selected} / `:''}${keys.length}</span></div>${open?`<ul role="group">${children}</ul>`:''}</li>`;
}
function renderImpactSources(editor){
  const query=(editor.query||'').toLowerCase();
  editor.treeKeys=new Map();editor.toggled=editor.toggled||new Set();
  const visible=editor.sources.filter(s=>(editor.showPending||s.review_status==='confirmed')&&`${s.title} ${s.text} ${s.location} ${s.group?.column_label||''}`.toLowerCase().includes(query));
  if(!visible.length)return '<p class="helper">No matching sources. Prepare and confirm content in Evidence, or include unconfirmed sources for drafting.</p>';
  const count=editor.selected.size;
  return `<p class="helper source-tree-count" role="status">${visible.length} sources shown · ${count} selected${count>100?' · <span class="warning-text">At most 100 sources can be saved per draft.</span>':''}</p><ul class="source-tree" role="tree" aria-label="Evidence sources">${sourceTree(visible).map(node=>sourceNode(editor,node)).join('')}</ul>`;
}
function updateSourceList(editor){
  const list=$('#impact-source-list');if(!list)return;
  list.innerHTML=renderImpactSources(editor);paintSourceTree();
}
function paintSourceTree(){document.querySelectorAll('#impact-source-list [data-indeterminate]').forEach(input=>{input.indeterminate=true;});}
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
  const editor={id:record?.id||null,version:record?.draft_version||0,title:record?.title||'',fields:{...record?.fields},sources:result.sources,selected:new Map((record?.citations||[]).map(c=>[c.key,c])),dirty:false,showPending:false,query:'',toggled:new Set(),treeKeys:new Map()};
  impactEditors.set(activity.id,editor);currentCategory='impact';renderWorkspace();$('#impact-title')?.focus();
}
function syncImpactSelection(){
  const editor=activeImpactEditor();$('#impact-citations').innerHTML=renderImpactCitations(editor);updateSourceList(editor);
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
  $('#impact-source-filter').oninput=e=>{editor.query=e.target.value;updateSourceList(editor);};
  $('#impact-show-pending').onchange=e=>{editor.showPending=e.target.checked;updateSourceList(editor);};
  paintSourceTree();
};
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
    e.preventDefault();e.stopImmediatePropagation();if(preparationDirty&&!confirm('Discard unsaved source changes?'))return;preparationDirty=false;modal.close();return;
  }
  const button=e.target.closest('[data-impact]');if(!button||button.disabled)return;
  e.preventDefault();e.stopImmediatePropagation();
  const action=button.dataset.impact,id=button.dataset.id,key=button.dataset.key;
  try{
    if(action==='prepare')prepareFile(activity.files.find(f=>f.id===id));
    if(action==='delete-file'){setButtonBusy(button,true);await confirmFileDeletion(id);}
    if(action==='delete-file-confirm'){setButtonBusy(button,true);const name=activity.files.find(f=>f.id===id)?.name||'File';activity=await api(`/files/${id}`,'DELETE');rawCache.clear();modal.close();renderWorkspace();toast(`${name} deleted.`);return;}
    if(action==='process'){setButtonBusy(button,true);const result=await api(`/files/${id}/process`,'POST',{});$('#process-message').textContent=result.message;setButtonBusy(button,false);}
    if(action==='new'||action==='open'){setButtonBusy(button,true);await openImpact(action==='open'?activity.records.find(r=>r.id===id):null);if(button.isConnected)setButtonBusy(button,false);}
    const editor=activeImpactEditor();
    if(action==='refresh-sources'){
      setButtonBusy(button,true);const result=await api(`/activities/${activity.id}/impact-sources`);editor.sources=result.sources;renderWorkspace();toast('Source list refreshed. Existing citation snapshots are unchanged.');
    }
    if(action==='toggle-node'){const node=button.dataset.node;editor.toggled.has(node)?editor.toggled.delete(node):editor.toggled.add(node);updateSourceList(editor);[...document.querySelectorAll('[data-impact="toggle-node"]')].find(b=>b.dataset.node===node)?.focus();return;}
    if(action==='back'){if(editor.dirty&&!confirm('Discard unsaved Impact changes?'))return;impactEditors.delete(activity.id);renderWorkspace();}
    if(action==='remove-citation'||action==='refresh-citation'){if(action==='remove-citation')editor.selected.delete(key);else editor.selected.set(key,editor.sources.find(s=>s.key===key));editor.dirty=true;syncImpactSelection();}
    if(action==='inspect'||action==='inspect-selected'){
      const source=action==='inspect-selected'?editor.selected.get(key):editor.sources.find(s=>s.key===key);
      openModal('Source evidence',`<h3>${esc(source.title)}</h3><p>${esc(source.location||'Original source')} · ${esc(source.purpose)}</p>${badge(source.review_status)}<pre class="source-quote">${esc(source.text)}</pre>${source.file_id?(activity.files.some(f=>f.id===source.file_id)?`<a class="btn" href="/api/files/${source.file_id}" target="_blank" rel="noopener">Download original</a>`:'<p class="warning-text">The original file was deleted. This is the saved citation snapshot.</p>'):'<p class="helper">Activity record. Review the source in Data.</p>'}<p class="helper">A citation shows provenance, not proof that the Impact interpretation is correct.</p>`);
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
// ---- AI-assisted drafting (step 4) and integration into final impacts (step 5). Server side: impact_ai.py.
// Nothing is sent before a preview is confirmed. The browser only learns activity.ai_enabled (a boolean).
let aiTopicsCache=null,aiPending=null,aiCancel=false,aiPopoverAnchor=null,aiPreviewResult=null;
const aiKindLabels={summary:'summaries',statistics:'statistics',attendance:'attendance',answer:'answers',transcript:'transcript segments',document:'documents',record:'records'};
function aiDisabledReason(){return activity?.ai_enabled?'':'AI drafting is not configured on this server (no OpenAI API key). Manual drafting and source selection still work.';}
function aiRecord(editor){return editor?.id?activity.records.find(r=>r.id===editor.id):null;}
function mmss(s){s=Math.floor(Number(s)||0);return `${String(Math.floor(s/60)).padStart(2,'0')}:${String(s%60).padStart(2,'0')}`;}
function colIndex(letters){let n=0;for(const c of letters)n=n*26+c.charCodeAt(0)-64;return n-1;}
function aiControls(){
  const reason=aiDisabledReason();
  return `<div class="ai-availability"><button class="btn" type="button" data-ai="start" ${reason?'disabled':''} aria-describedby="ai-generation-note">Draft with AI</button><span id="ai-generation-note">${reason?esc(reason):'Sends the sources checked in the tree (program statistics always included) after a preview.'}</span></div>`;
}
function aiComposed(ai){return ai.sentences.map(s=>s.text+s.numbers.map(n=>`[${n}]`).join('')).join('');}
function aiDraftView(editor){
  const record=aiRecord(editor),ai=record?.ai_draft;if(!ai?.sentences)return '';
  const flagged=ai.sentences.filter(s=>s.flags.length).length,edited=(editor.fields.evaluation_notes||'')!==aiComposed(ai);
  return `<section class="ai-draft-view" aria-label="AI draft with citations"><div class="ai-draft-meta"><span class="badge ${ai.kind==='final'?'green':'outline'}">${ai.kind==='final'?'AI final impact':'AI topic draft'}</span>${ai.kind!=='final'&&ai.topic?`<span>Topic: ${esc(ai.topic)}</span>`:''}${ai.status==='integrated'?'<span class="badge">Integrated</span>':''}<span>${ai.mode==='retrieved'?'Retrieved sources (BM25)':'All selected sources sent whole'} · ${ai.units_sent} units · ${Number(ai.chars||0).toLocaleString('en-GB')} characters · ${esc(ai.model)}</span>${flagged?`<span class="warning-text">${flagged} sentence${flagged===1?'':'s'} to check</span>`:'<span>All sentences passed the checks</span>'}</div><p class="ai-sentences">${ai.sentences.map((s,i)=>`<span class="ai-sentence${s.flags.length?' flagged':''}${s.severity==='error'?' error':''}" ${s.flags.length?`data-ai-sentence="${i}" tabindex="0" role="button" title="Show why this sentence needs checking"`:''}>${esc(s.text)}</span>${s.numbers.map((n,j)=>`<button type="button" class="cite-chip" data-ai-chip="${i}:${j}" aria-label="Citation ${n}">${n}</button>`).join('')}`).join('')}</p>${ai.dropped?.length?`<p class="helper">${ai.dropped.length} sentence${ai.dropped.length===1?' was':'s were'} dropped: no valid source was cited.</p>`:''}${edited?'<p class="helper">The draft text below was edited after generation; this view shows the AI version and its checks.</p>':''}${ai.kind==='final'?`<p class="helper">Integrated from ${ai.integrated_from.length} confirmed drafts, checked against their original sources. The drafts are kept and marked Integrated, so they are not counted twice.</p>`:''}</section>`;
}
const baseImpactEditorPanel=impactEditorPanel;
impactEditorPanel=function(editor){
  let html=baseImpactEditorPanel(editor).replace(/<div class="ai-availability">[\s\S]*?<\/div>/,aiControls());
  html=html.replace('<label for="impact-notes">',aiDraftView(editor)+'<label for="impact-notes">').replace('Embedding / RAG is not connected. This is a manual source list with keyword filtering.','Keyword filter over this activity\'s sources. The checked sources are also what Draft with AI may send.');
  if(aiRecord(editor)?.review_status==='confirmed')html=html.replace('<button class="btn" type="button" data-impact="reopen"','<button class="btn" type="button" data-ai="example-from-record">Add to example library</button><button class="btn" type="button" data-impact="reopen"');
  return html;
};
const baseImpactPanel=impactPanel;
impactPanel=function(){
  if(activeImpactEditor())return baseImpactPanel();
  const records=activity.records.filter(r=>r.category==='impact'&&r.review_status!=='excluded'),reason=aiDisabledReason();
  const integrable=records.filter(r=>r.review_status==='confirmed'&&r.citations&&r.ai_draft?.kind!=='final').length;
  const aiCell=r=>{const ai=r.ai_draft;if(!ai)return r.citations?'<span class="subtext">Manual draft</span>':'';const flagged=(ai.sentences||[]).filter(s=>s.flags.length).length;return `<span class="subtext">${ai.kind==='final'?'AI final impact':ai.kind==='topic'?`AI draft · ${esc(ai.topic)}`:'Manual draft'}${flagged?` · <span class="warning-text">${flagged} to check</span>`:''}${ai.status==='integrated'?' · kept for traceability, not counted':''}</span>`;};
  return `<div class="impact-heading"><div><h2>Impact</h2><p>Draft outcomes and check the evidence behind them.</p></div><div class="actions"><button type="button" class="btn" data-ai="examples">Example library</button><button type="button" class="btn" data-ai="integrate-pick" ${reason||!integrable?'disabled':''} title="${esc(reason||(!integrable?'Confirm topic drafts first':''))}">Integrate confirmed drafts</button><button type="button" class="btn" data-ai="start-new" ${reason?'disabled':''} title="${esc(reason)}">Draft with AI</button><button type="button" class="btn primary" data-impact="new">${icon('plus')} New Impact draft</button></div></div><div class="impact-list">${records.length?`<table class="dense-table"><thead><tr><th>Outcome / topic</th><th>Review</th><th>Evidence</th><th>Action</th></tr></thead><tbody>${records.map(r=>`<tr><td><strong>${esc(r.title)}</strong>${aiCell(r)}${r.citations_stale?'<span class="subtext warning-text">Sources changed — review needed</span>':''}</td><td>${badge(r.review_status)}</td><td>${r.citations?.length||0} citations</td><td><button type="button" class="btn small" data-impact="open" data-id="${r.id}">Open draft</button></td></tr>`).join('')}</tbody></table>`:empty('No Impact drafts yet','Start a draft and select evidence from this activity.')}</div><p class="impact-note">${reason?esc(reason):'Draft with AI writes one pending draft per topic from the checked sources; Integrate rewrites confirmed drafts into 1–3 final impacts. Integrated drafts stay visible for traceability but are excluded from reports and summaries.'}</p>`;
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
  if(!c)return '<p class="warning-text">This citation is no longer part of the draft.</p>';
  const current=editor.sources.find(s=>s.key===key),stale=!current||current.fingerprint!==c.fingerprint;
  const fileExists=c.file_id&&activity.files.some(f=>f.id===c.file_id),parts=(c.location||'').split(' › ');
  let kind='Record',body='',actions='';
  if(c.key.startsWith('audio:')||c.group?.column==='transcript'){
    kind='Audio transcript';const start=c.start??(Number((c.key.split(':').pop()||'').split('-')[0])||0);
    body=`<p class="ai-pop-loc">${esc(c.location)}</p><blockquote>${esc(c.text)}</blockquote>`;
    if(fileExists)actions=`<audio controls preload="none" src="/api/files/${c.file_id}/content" data-ai-audio></audio><button class="btn small" type="button" data-ai-play="${Number(start)}">Play from ${mmss(start)}</button>`;
  }else if(/^(response|stats|survey):/.test(c.key)){
    kind=c.key.startsWith('stats:')?'Questionnaire statistics (computed)':'Questionnaire answer';
    const qa=c.text.startsWith('Question: ')&&c.text.includes('\nAnswer: ')?c.text.slice(10).split('\nAnswer: '):null;
    const cell=parts[2]||'',m=/^([A-Z]+)(\d+)$/.exec(cell),col=/column ([A-Z]+)/.exec(cell);
    body=`<p class="ai-pop-loc">${esc(c.location)}${c.respondent_id?` · ${esc(c.respondent_id)}`:''}</p>${qa?`<p class="ai-pop-q">${esc(qa[0])}</p><blockquote>${esc(qa[1])}</blockquote>`:`<pre class="ai-pop-values">${esc(c.text)}</pre>`}`;
    if(fileExists&&parts[1]&&/\.xlsx$/i.test(parts[0]))actions=`<button class="btn small" type="button" data-work="raw-jump" data-id="${c.file_id}" data-sheet="${esc(parts[1])}" ${m?`data-row="${m[2]}" data-column="${colIndex(m[1])}"`:col?`data-column="${colIndex(col[1])}"`:''}>Open in workbook</button>`;
  }else if(c.key.startsWith('file:')){
    kind='Prepared document';body=`<p class="ai-pop-loc">${esc(c.title)}${c.location?` › ${esc(c.location)}`:''}</p><blockquote>${esc(c.text.slice(0,700))}${c.text.length>700?'…':''}</blockquote>`;
  }else{
    kind=c.key.startsWith('summary:')?'Program summary (computed)':c.key.startsWith('attendance:')?'Attendance (computed)':'Record';
    body=`<p class="ai-pop-loc"><strong>${esc(c.title)}</strong>${c.location?` · ${esc(c.location)}`:''}</p><pre class="ai-pop-values">${esc(c.text)}</pre>`;
  }
  const basis=sentence.basis?`<div class="ai-pop-basis"><span>Basis the model copied${sentence.basis_key===key?' from this source':sentence.basis_key?' from another cited source':' (not found verbatim)'}</span><q>${esc(sentence.basis)}</q></div>`:'';
  return `<div class="ai-pop-head"><strong>[${number}] ${esc(kind)}</strong>${badge(c.review_status)}<button class="close-btn" type="button" data-ai-close aria-label="Close">×</button></div>${stale?`<p class="warning-text">${current?'Source changed since this citation was saved.':'Source no longer available; this is the saved snapshot.'}</p>`:''}${body}${basis}<div class="actions">${actions}<button class="btn small" type="button" data-impact="inspect-selected" data-key="${esc(key)}">Full source</button></div>`;
}
function flagPopover(sentence){
  return `<div class="ai-pop-head"><strong>${sentence.severity==='error'?'Error':'Check this sentence'}</strong><button class="close-btn" type="button" data-ai-close aria-label="Close">×</button></div><ul class="ai-pop-flags">${sentence.messages.map(m=>`<li>${esc(m)}</li>`).join('')}</ul>${sentence.basis?`<div class="ai-pop-basis"><span>Basis</span><q>${esc(sentence.basis)}</q></div>`:''}<p class="helper">Checks are warnings. Edit the draft or its citations before confirming.</p>`;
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
    if(!visible.length){toast('No confirmed sources yet. Confirm Data records or prepared sources first, or include unconfirmed sources.');return;}
    for(const s of visible)editor.selected.set(s.key,s);
    syncImpactSelection();
    openModal('Choose the sources to send',`<p>All ${visible.length} visible sources are now checked in the source tree. Uncheck the files, columns or answers that should not be sent (for example a column of film titles), then choose <strong>Draft with AI</strong> again.</p><p class="helper">Program-computed statistics and summaries are always sent, even for unchecked columns, so numbers are never lost.</p><div class="modal-actions"><button class="btn" type="button" data-action="close-modal">Review the tree</button><button class="btn primary" type="button" data-ai="topics">Continue with all checked</button></div>`);
    return;
  }
  await aiTopicPicker();
}
async function aiTopicPicker(){
  const topics=await aiTopics(),editor=activeImpactEditor();
  openModal('Draft with AI — choose topics',`<p class="helper">One draft is written per topic, one request at a time, and saved as a pending Impact draft with its citations.</p><fieldset class="ai-topic-list"><legend>Built-in topics</legend>${topics.map((t,i)=>`<label class="inline-check"><input type="checkbox" data-ai-topic="${i}"><span><strong>${esc(t.name)}</strong><small>${esc(t.query)}</small></span></label>`).join('')}</fieldset><fieldset class="ai-custom"><legend>Custom direction (optional)</legend><label for="ai-custom-name">Topic</label><input id="ai-custom-name" maxlength="40"><label for="ai-custom-query">Search words</label><input id="ai-custom-query" maxlength="300" placeholder="Words respondents might use"><div class="actions"><button class="btn small" type="button" data-ai="expand">Expand with AI</button><span class="helper">Sends only the topic text.</span></div><p id="ai-expand-status" class="helper" role="status"></p></fieldset><label class="inline-check"><input type="checkbox" id="ai-include-pending" ${editor.showPending?'checked':''}> Include unconfirmed sources</label><p class="helper">${editor.selected.size} sources checked in the tree.</p><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button class="btn" type="button" data-action="close-modal">Cancel</button><button class="btn primary" type="button" data-ai="preview">Preview what will be sent</button></div>`);
  modal.classList.add('ai-dialog');
}
function aiDeskHasText(editor){return !!(editor.title.trim()||(editor.fields.evaluation_notes||'').trim());}
async function aiPreview(){
  const topics=[...modal.querySelectorAll('[data-ai-topic]:checked')].map(i=>aiTopicsCache[Number(i.dataset.aiTopic)]);
  const name=$('#ai-custom-name').value.trim();if(name)topics.push({name,query:$('#ai-custom-query').value.trim()});
  if(!topics.length){$('#form-error').textContent='Choose at least one topic.';return;}
  const editor=activeImpactEditor();
  aiPending={topics,include_unconfirmed:$('#ai-include-pending').checked,source_keys:[...editor.selected.keys()]};
  const p=aiPreviewResult=await api(`/activities/${activity.id}/impact-generate`,'POST',{action:'preview',...aiPending});
  const groups=p.groups.filter(g=>Object.keys(g.sent).length).map(g=>`<li><strong>${esc(g.file)}${g.sheet?` › ${esc(g.sheet)}`:''}</strong>: ${Object.entries(g.sent).map(([k,n])=>`${esc(aiKindLabels[k]||k)} ${n}`).join(', ')}<details><summary>${g.columns.length} column${g.columns.length===1?'':'s'} / groups</summary><ul>${g.columns.map(c=>`<li>${esc(c.label)} · ${c.count}</li>`).join('')}</ul></details></li>`).join('')||'<li>Nothing would be sent.</li>';
  const masked=Object.entries(p.masked).map(([k,n])=>`${esc(k)} ${n}`).join(', ')||'nothing matched';
  const mode=p.topics.some(t=>t.mode==='retrieved')?`<strong>Retrieved per topic.</strong> The checked sources exceed the ${p.budget.toLocaleString('en-GB')}-character budget, so for each topic the most relevant ones are retrieved (BM25 over character bigrams). Program statistics are always included.<ul>${p.topics.map(t=>`<li>${esc(t.topic)}: ${t.units_sent} units, ${t.chars.toLocaleString('en-GB')} characters</li>`).join('')}</ul>`:`<strong>Whole.</strong> All checked sources fit the ${p.budget.toLocaleString('en-GB')}-character budget and are sent whole (${p.chars.toLocaleString('en-GB')} characters, ${p.units_sent} units) for every topic.`;
  const hasText=aiDeskHasText(editor);
  openModal('Preview before sending',`<p>${esc(p.topics.length)} topic${p.topics.length===1?'':'s'} · ${esc(p.topics.map(t=>t.topic).join('、'))} · model ${esc(p.model)}</p><section class="drawer-section"><h3>Included sources</h3><ul class="ai-preview-groups">${groups}</ul><p class="helper">${p.skipped.unchecked?`${p.skipped.unchecked} unchecked sources are not sent as text. `:''}${p.skipped.unconfirmed?`${p.skipped.unconfirmed} unconfirmed sources are left out. `:''}${p.skipped.duplicate_record?`${p.skipped.duplicate_record} open-answer records are sent as their individual answers instead.`:''}</p></section><section class="drawer-section"><h3>Mode</h3><p>${mode}</p></section><section class="drawer-section"><h3>Masking</h3><p>Masked before sending: ${masked}. Names come from ${p.name_terms} identity-column terms (full names and given names), read from the original workbooks and never stored.</p>${p.warnings.map(w=>`<p class="warning-text">${esc(w)}</p>`).join('')}<p class="helper">Style references (never evidence): ${esc(p.examples.join(' · ')||'none')}. The masked text actually sent is stored with each draft for audit.</p></section>${hasText?'<p class="warning-text">This desk already has text. The first topic draft will replace it; the others become new drafts.</p><label class="inline-check"><input type="checkbox" id="ai-overwrite"> Replace the text in this desk</label>':''}<p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button class="btn" type="button" data-ai="topics">Back</button><button class="btn primary" type="button" data-ai="send" ${p.ai_enabled?'':'disabled'}>Send to OpenAI and draft ${p.topics.length} topic${p.topics.length===1?'':'s'}</button></div>`);
  modal.classList.add('ai-dialog');
}
function aiProgress(title,steps){
  openModal(title,`<progress id="ai-progress" max="${steps.length-1}" value="0" aria-label="Progress"></progress><p id="ai-progress-label" class="helper" role="status">${esc(steps[0])}</p><ol class="ai-steps">${steps.map((s,i)=>`<li data-ai-step="${i}" class="pending"><span class="ai-step-dot" aria-hidden="true"></span><span><strong>${esc(s)}</strong><small data-ai-detail></small></span></li>`).join('')}</ol><div class="modal-actions" id="ai-progress-actions"><button class="btn" type="button" data-ai="cancel">Stop after this step</button></div>`);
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
  if(hasText&&!$('#ai-overwrite')?.checked){$('#form-error').textContent='Tick “Replace the text in this desk”, or go back and open a new draft.';return;}
  const topics=aiPending.topics,steps=['Preparing sources',...topics.map((t,i)=>`Topic ${i+1}/${topics.length}: ${t.name}`),'Verifying citations','Done'];
  aiProgress('Drafting with AI',steps);
  const p=aiPreviewResult;aiStep(0,'done',`${p.topics.some(t=>t.mode==='retrieved')?'retrieved per topic':'whole'} · ${p.units_sent} units · masked ${p.masked_total}`);
  const ids=[];let target=editor.id?{record_id:editor.id,version:editor.version}:null;
  for(const [i,topic] of topics.entries()){
    if(aiCancel){aiStep(i+1,'skipped','Stopped');continue;}
    aiStep(i+1,'running');
    try{
      const r=await api(`/activities/${activity.id}/impact-generate`,'POST',{action:'draft',confirmed:true,topic,source_keys:aiPending.source_keys,include_unconfirmed:aiPending.include_unconfirmed,...(target||{})});
      if(r.activity)activity=r.activity;
      if(r.saved){ids.push(r.record_id);target=null;aiStep(i+1,'done',`“${r.heading}” · ${r.flags} sentence${r.flags===1?'':'s'} to check · ${r.mode} · ${r.elapsed_s}s`);}
      else aiStep(i+1,'skipped',r.message);
    }catch(error){aiStep(i+1,'error',error.message);}
  }
  const v=steps.length-2;aiStep(v,'running');
  try{const r=await api(`/activities/${activity.id}/impact-generate`,'POST',{action:'verify',record_ids:ids});aiStep(v,'done',`${r.records.length} drafts saved · ${r.records.reduce((n,x)=>n+x.flagged,0)} sentences flagged · ${r.records.filter(x=>x.stale).length} stale`);}catch(error){aiStep(v,'error',error.message);}
  aiStep(v+1,'done');$('#ai-progress-label').textContent='Done';
  editor.dirty=false;
  aiFinish(`<button class="btn" type="button" data-ai="to-list">Back to drafts</button>${ids.length?`<button class="btn primary" type="button" data-ai="open-draft" data-id="${ids[0]}">Open first draft</button>`:''}`);
}

// ---- step 5: integrate confirmed drafts into final impacts
function aiIntegratePicker(){
  const candidates=activity.records.filter(r=>r.category==='impact'&&r.citations&&r.ai_draft?.kind!=='final'&&r.review_status!=='integrated');
  openModal('Integrate confirmed drafts',`<p class="helper">Confirmed topic drafts are rewritten into 1–3 final impacts in the style of the client reports. Every sentence is checked again against the original sources the drafts cited. Final impacts are pending until confirmed; the drafts are kept, marked Integrated and excluded from reports so nothing is counted twice.</p><div class="checkbox-list">${candidates.map(r=>{const ok=r.review_status==='confirmed'&&!r.citations_stale;return `<label><input type="checkbox" data-ai-integrate="${r.id}" ${ok?'checked':'disabled'}><span><strong>${esc(r.title)}</strong> ${badge(r.review_status)}<small class="subtext">${r.ai_draft?.topic?esc(r.ai_draft.topic)+' · ':''}${r.citations.length} citations${ok?'':' · confirm it first'}</small></span></label>`;}).join('')||'<p class="muted">No drafts yet.</p>'}</div><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button class="btn" type="button" data-action="close-modal">Cancel</button><button class="btn primary" type="button" data-ai="integrate" ${activity.ai_enabled?'':'disabled'}>Send to OpenAI and integrate</button></div>`);
  modal.classList.add('ai-dialog');
}
async function aiIntegrate(){
  const ids=[...modal.querySelectorAll('[data-ai-integrate]:checked')].map(i=>i.dataset.aiIntegrate);
  if(!ids.length){$('#form-error').textContent='Choose at least one confirmed draft.';return;}
  aiProgress('Integrating final impacts',['Collecting confirmed drafts','Writing final impacts (AI)','Verifying citations against original sources','Done']);
  $('#ai-progress-actions').innerHTML='';
  aiStep(0,'done',`${ids.length} confirmed drafts`);aiStep(1,'running');
  let saved=[];
  try{const r=await api(`/activities/${activity.id}/impact-generate`,'POST',{action:'integrate',confirmed:true,record_ids:ids});activity=r.activity;saved=r.saved;aiStep(1,'done',`${r.results.filter(x=>x.saved).map(x=>`“${x.heading}”`).join(' · ')||'nothing saved'} · ${r.elapsed_s}s`);}
  catch(error){aiStep(1,'error',error.message);}
  aiStep(2,'running');
  try{const r=await api(`/activities/${activity.id}/impact-generate`,'POST',{action:'verify',record_ids:saved});aiStep(2,'done',`${r.records.reduce((n,x)=>n+x.flagged,0)} sentences flagged · ${r.records.filter(x=>x.stale).length} stale`);}catch(error){aiStep(2,'error',error.message);}
  aiStep(3,'done');$('#ai-progress-label').textContent='Done';renderWorkspace();
  aiFinish(`<button class="btn" type="button" data-ai="to-list">Back to drafts</button>${saved.length?`<button class="btn primary" type="button" data-ai="open-draft" data-id="${saved[0]}">Open first final impact</button>`:''}`);
}

// ---- style example library
async function aiExamples(data){
  const r=data||await api('/impact-examples');
  openModal('Example library',`<p class="helper">Past impact texts used only as style references (2–3 most similar per request). They are never evidence and cannot be cited. Confirmed impacts can be added from the writing desk.</p><ul class="ai-example-list">${r.examples.map(x=>`<li><div><strong>${esc(x.heading)}</strong><p>${esc(x.explanation)}</p><small class="subtext">${esc({seed:'Client example',confirmed_impact:'Confirmed impact',manual:'Added manually'}[x.origin]||x.origin)}${x.tags.length?' · '+x.tags.map(esc).join('、'):''}</small></div><button class="btn small danger-text" type="button" data-ai="example-delete" data-id="${x.id}">Delete</button></li>`).join('')||'<li class="muted">No examples.</li>'}</ul><form id="ai-example-form" class="ai-example-form"><h3>Add an example</h3><label for="ai-ex-heading">Heading</label><input id="ai-ex-heading" maxlength="80" required><label for="ai-ex-text">Explanation</label><textarea id="ai-ex-text" maxlength="600" rows="3" required></textarea><label for="ai-ex-tags">Program / topic tags (comma separated)</label><input id="ai-ex-tags" maxlength="300"><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button class="btn" type="button" data-action="close-modal">Close</button><button class="btn primary" type="submit">Add example</button></div></form>`);
  modal.classList.add('ai-dialog');
  $('#ai-example-form').onsubmit=async e=>{e.preventDefault();try{await aiExamples(await api('/impact-examples','POST',{heading:$('#ai-ex-heading').value,explanation:$('#ai-ex-text').value,tags:$('#ai-ex-tags').value}));toast('Example added.');}catch(error){$('#form-error').textContent=error.message;}};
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
      const name=$('#ai-custom-name').value.trim();if(!name){$('#ai-expand-status').textContent='Enter a topic first.';return;}
      setButtonBusy(button,true);$('#ai-expand-status').textContent='Asking for search words (only the topic text is sent)…';
      const r=await api('/impact-topics/expand','POST',{name});$('#ai-custom-query').value=r.query;$('#ai-expand-status').textContent='Search words added. Edit them if needed.';setButtonBusy(button,false);
    }
    if(action==='preview'){setButtonBusy(button,true);await aiPreview();}
    if(action==='send')await aiRun();
    if(action==='cancel'){aiCancel=true;button.disabled=true;button.textContent='Stopping after this step…';}
    if(action==='to-list'){modal.close();impactEditors.delete(activity.id);renderWorkspace();}
    if(action==='open-draft'){modal.close();const editor=activeImpactEditor();if(editor)editor.dirty=false;await openImpact(activity.records.find(r=>r.id===id));}
    if(action==='integrate-pick')aiIntegratePicker();
    if(action==='integrate')await aiIntegrate();
    if(action==='examples')await aiExamples();
    if(action==='example-delete'){if(!confirm('Delete this example from the library?'))return;await aiExamples(await api(`/impact-examples/${id}`,'DELETE'));}
    if(action==='example-from-record'){setButtonBusy(button,true);await api('/impact-examples','POST',{record_id:activeImpactEditor().id});setButtonBusy(button,false);toast('Added to the example library.');}
  }catch(error){const message=$('#form-error')||$('#impact-error');if(message)message.textContent=error.message;else toast(error.message);if(button.isConnected)setButtonBusy(button,false);}
});
route();
