'use strict';
// A worksheet without the template headers. The customer is shown the result first ("我們這樣讀你的表格，對嗎？")
// using their own values, and only changes what is wrong. The suggestion comes from AI (when the uploader agreed)
// or from common header wording; the program checks every column and nothing is imported until 匯入 is pressed.
let mapState=null,mapSheet='',mapDraft=null,mapCheck=null,mapCheckSeq=0,mapEditing=false,mapPickHeader=false;
const mapKinds={outputs:['map.kind.outputs','map.kind.outputs.example'],personnel:['map.kind.personnel','map.kind.personnel.example'],resources:['map.kind.resources','map.kind.resources.example']};
const mapAiAdvice={survey:'map.advice.survey',attendance:'map.advice.attendance',other:'map.advice.other'};
// Plain names for what a column can be (keys written out for the catalog check).
const mapTargetText={activity_name:'map.t.activity_name',activity_date:'map.t.activity_date',contribution_stage:'map.t.contribution_stage',
  personnel_type:'map.t.personnel_type',personnel_role:'map.t.personnel_role',personnel_count:'map.t.personnel_count',working_hours:'map.t.working_hours',
  total_person_hours:'map.t.total_person_hours',people_names:'map.t.people_names',notes:'map.t.notes',resource_item:'map.t.resource_item',
  resource_quantity:'map.t.resource_quantity',activity_duration_hours:'map.t.activity_duration_hours',participant_count:'map.t.participant_count',
  participant_group:'map.t.participant_group',organization_name:'map.t.organization_name',evaluation_method:'map.t.evaluation_method',
  quantitative_results:'map.t.quantitative_results',evaluation_notes:'map.t.evaluation_notes'};
const mapTargetLabel=key=>mapTargetText[key]?t(mapTargetText[key]):label(key);
const MAP_PREVIEW_ROWS=8;

async function sheetMapping(fileId,sheetName=''){
  mapState=await api(`/files/${fileId}/sheet-mapping`);
  if(!mapState.sheets.length){toast(t('map.none'));return;}
  // Sheets the uploader agreed to have read by AI are read now, before the customer sees anything.
  const toRead=mapState.ai_enabled?mapState.sheets.filter(s=>s.status==='pending'&&s.ai_consent&&!s.proposal).map(s=>s.name):[];
  if(toRead.length){
    openModal(t('map.title'),`<p class="map-loading"><progress></progress> ${t('map.reading',{n:toRead.length})}</p>`);
    try{for(let i=0;i<toRead.length;i+=8)mapState=await api(`/files/${fileId}/sheet-mapping/propose`,'POST',{sheets:toRead.slice(i,i+8)});}
    catch(e){toast(t('map.ai_failed',{reason:e.message}));mapState=await api(`/files/${fileId}/sheet-mapping`);}
  }
  const pending=mapState.sheets.find(s=>s.status==='pending');
  mapSheet=mapState.sheets.some(s=>s.name===sheetName)?sheetName:(pending||mapState.sheets[0]).name;
  mapReset();mapShow();
}
function mapCurrent(){return mapState.sheets.find(s=>s.name===mapSheet);}
function mapReset(){
  const s=mapCurrent(),p=s.confirmed||s.proposal||s.guess;
  const kind=p&&mapKinds[p.kind]?p.kind:null;
  mapDraft={kind,header_row:p?.header_row||s.guess_header_row||1,columns:kind?{...(p.columns||{})}:{},from_proposal:!s.confirmed&&!!s.proposal};
  mapCheck=s.confirmed?null:(s.proposal?.check||null);mapEditing=false;mapPickHeader=false;
}
function mapShow(){const s=mapCurrent();if(s.status==='pending'&&mapDraft.kind&&!mapCheck)mapRunCheck();else renderSheetMapping();}
function mapCells(s,row){return s.rows.find(r=>r.row===row)?.cells||{};}
function mapRowText(s,row){const c=mapCells(s,row);return Object.keys(c).sort((a,b)=>a-b).slice(0,8).map(k=>esc(c[k].slice(0,20))).join('｜');}
function mapNext(){const next=mapState.sheets.find(x=>x.status==='pending');if(next){mapSheet=next.name;mapReset();mapShow();}else{modal.close();toast(t('map.all_done'));}}
function mapUsedColumns(s){return s.columns.filter(c=>s.rows.some(r=>r.row>mapDraft.header_row&&r.cells[c]));}

function renderSheetMapping(){
  const s=mapCurrent(),p=s.proposal,i=mapState.sheets.indexOf(s)+1,n=mapState.sheets.length;
  const nav=`<div class="map-nav"><span>${t('map.sheet_progress',{i,n})}</span>${n>1?`<select id="map-sheet" aria-label="${t('map.sheet_choose')}">${mapState.sheets.map(x=>`<option value="${esc(x.name)}" ${x.name===mapSheet?'selected':''}>${esc(x.name)}${x.status==='imported'?` · ${t('map.status.imported')}`:x.status==='skipped'?` · ${t('map.status.skipped')}`:''}</option>`).join('')}</select>`:`<strong>${esc(s.name)}</strong>`}</div>`;
  if(s.status==='imported')return mapFinished(nav,`<p class="upload-notice">${t('map.imported_note',{n:s.records})}</p>`,`<button type="button" class="btn" id="map-undo" ${s.confirmed_records?'disabled':''}>${t('map.undo')}</button>`,s.confirmed_records?`<p class="helper">${t('map.undo_blocked')}</p>`:'');
  if(s.status==='skipped')return mapFinished(nav,`<p class="upload-notice">${t('map.skipped_note')}</p>`,`<button type="button" class="btn" id="map-unskip">${t('map.unskip')}</button>`,'');
  const askAi=mapState.ai_enabled&&!p?`<button type="button" class="link" id="map-ai">${t('map.ai_ask')}</button>`:'';
  // AI says this is not an inputs/outputs table: say so plainly and offer the two sensible choices.
  if(!mapEditing&&p&&mapAiAdvice[p.kind]&&!mapKinds[p.kind])return mapFrame(nav,t('map.q_what'),`<div class="upload-notice"><p>${t(mapAiAdvice[p.kind])}</p>${p.reason?`<p class="helper">${esc(p.reason)}</p>`:''}</div>`,
    `<button type="button" class="btn" id="map-skip">${t('map.skip')}</button><button type="button" class="btn primary" id="map-pick-kind">${t('map.set_myself')}</button>`);
  if(!mapDraft.kind)return mapFrame(nav,t('map.q_what'),`<p class="helper">${t('map.q_what_help')}</p><div class="map-kinds">${Object.entries(mapKinds).map(([k,[name,ex]])=>`<button type="button" class="map-kind" data-map-kind="${k}"><strong>${t(name)}</strong><span>${t(ex)}</span></button>`).join('')}</div>${askAi?`<p>${askAi}</p>`:''}`,
    `<button type="button" class="btn" id="map-skip" style="margin-right:auto">${t('map.skip')}</button>`);
  const head=mapCells(s,mapDraft.header_row),checks=new Map((mapCheck?.columns||[]).map(c=>[String(c.column),c]));
  const all=mapUsedColumns(s).map(String),used=all.filter(c=>(mapDraft.columns[c]||'ignore')!=='ignore');
  const shown=mapEditing?all:used;
  const options=key=>`${mapState.targets[mapDraft.kind].map(k=>`<option value="${k}" ${key===k?'selected':''}>${esc(mapTargetLabel(k))}</option>`).join('')}<option value="ignore" ${key==='ignore'?'selected':''}>${t('map.ignore')}</option>`;
  const th=shown.map(c=>{const target=mapDraft.columns[c]||'ignore',chk=checks.get(c),yours=`<small>${t('map.your_name',{name:esc(head[c]||sheetLetter(c))})}</small>`,dropped=chk?.status==='dropped'?`<small class="map-bad">${t('map.col_dropped')}</small>`:'';
    return mapEditing?`<th><select data-map-column="${c}" aria-label="${t('map.field_for',{name:esc(head[c]||sheetLetter(c))})}">${options(target)}</select>${yours}${dropped}</th>`:`<th>${esc(mapTargetLabel(target))}${yours}${dropped}</th>`;}).join('');
  const data=s.rows.filter(r=>r.row>mapDraft.header_row&&shown.some(c=>r.cells[c]));
  let unreadable=0;
  const body=data.slice(0,MAP_PREVIEW_ROWS).map(r=>`<tr>${shown.map(c=>{const v=r.cells[c]||'',target=mapDraft.columns[c]||'ignore',bad=checks.get(c)?.bad_rows?.includes(r.row);
    if(bad)unreadable++;return target==='ignore'?`<td class="map-off">${esc(v)}</td>`:bad?`<td class="map-unread">${t('map.unreadable',{value:esc(v)})}</td>`:`<td>${esc(v)}</td>`;}).join('')}</tr>`).join('');
  const total=mapCheck?.rows??data.length,more=total>MAP_PREVIEW_ROWS?`<p class="helper">${t('map.more_rows',{n:total-MAP_PREVIEW_ROWS})}</p>`:'';
  const badTotal=(mapCheck?.columns||[]).filter(c=>c.status==='warn'&&c.invalid).reduce((a,c)=>a+c.invalid,0);
  const unused=all.filter(c=>!used.includes(c));
  const kindLine=`<div class="map-found"><span>${t('map.looks_like',{kind:t(mapKinds[mapDraft.kind][0])})}</span>${p?.reason&&!mapEditing?`<span class="helper">${esc(p.reason)}</span>`:''}<span class="map-switch">${t('map.not_this')} ${Object.keys(mapKinds).filter(k=>k!==mapDraft.kind).map(k=>`<button type="button" class="link" data-map-kind="${k}">${t(mapKinds[k][0])}</button>`).join(' ')}</span></div>`;
  const picker=mapPickHeader?`<div class="map-rows"><p class="helper">${t('map.header_pick')}</p>${s.rows.slice(0,10).map(r=>`<label class="${r.row===mapDraft.header_row?'on':''}"><input type="radio" name="map-header" value="${r.row}" ${r.row===mapDraft.header_row?'checked':''}><span class="map-row-no">${t('map.row_n',{n:r.row})}</span><span>${mapRowText(s,r.row)}</span></label>`).join('')}</div>`:'';
  const notes=[badTotal?t('map.unreadable_note',{n:badTotal}):'',mapCheck?.excluded?t('map.excluded_rows',{n:mapCheck.excluded}):'',!mapCheck?t('map.checking'):!mapCheck.ready?t('map.not_ready'):''].filter(Boolean).map(x=>`<p class="map-warnline">${x}</p>`).join('');
  const content=`${kindLine}<div class="table-scroll map-preview-table"><table class="dense-table"><thead><tr>${th}</tr></thead><tbody>${body}</tbody></table></div>${more}${notes}${!mapEditing&&unused.length?`<p class="helper">${t('map.unused',{names:unused.map(c=>esc(head[c]||sheetLetter(c))).join('、')})} <button type="button" class="link" id="map-edit2">${t('map.use_column')}</button></p>`:''}${picker}${askAi?`<p>${askAi}</p>`:''}`;
  const ready=mapCheck?.ready;
  const actions=mapEditing?`<button type="button" class="link" id="map-header-toggle" style="margin-right:auto">${t(mapPickHeader?'map.header_close':'map.header_wrong')}</button><button type="button" class="btn primary" id="map-done">${t('map.done_editing')}</button>`
    :`<button type="button" class="btn" id="map-skip" style="margin-right:auto">${t('map.skip')}</button><button type="button" class="btn" id="map-edit">${t('map.edit')}</button><button type="submit" class="btn primary" ${ready?'':'disabled'}>${ready?t('map.import_n',{n:total}):t('map.import')}</button>`;
  mapFrame(nav,mapEditing?t('map.q_fix'):t('map.q_right'),content,actions);
}
function mapFrame(nav,title,content,actions){
  openModal(t('map.title'),`<form id="map-form">${nav}<h3 class="map-question">${title}</h3>${content}<p id="form-error" class="form-error" role="alert"></p><div class="modal-actions">${actions}</div></form>`);
  modal.classList.add('map-dialog');mapBind();
}
function mapFinished(nav,notice,button,extra){
  mapFrame(nav,esc(mapCurrent().name),notice+extra,`<button type="button" class="btn" data-action="close-modal">${t('common.close')}</button>${button}`);
}
function mapBind(){
  const on=(id,f)=>{const el=document.getElementById(id);if(el)el.onclick=f;};
  $('#map-sheet')?.addEventListener('change',e=>{mapSheet=e.target.value;mapReset();mapShow();});
  on('map-ai',mapAskModel);
  on('map-edit',()=>{mapEditing=true;renderSheetMapping();});on('map-edit2',()=>{mapEditing=true;renderSheetMapping();});
  on('map-done',()=>{mapEditing=false;mapPickHeader=false;renderSheetMapping();});
  on('map-header-toggle',()=>{mapPickHeader=!mapPickHeader;renderSheetMapping();});
  // "我要自己設定": drop the AI's "not an activity table" answer locally and ask what the sheet records.
  on('map-pick-kind',()=>{mapCurrent().proposal=null;mapDraft.kind=null;mapDraft.columns={};mapEditing=false;renderSheetMapping();});
  on('map-skip',e=>mapSetSkip(e.target,true));on('map-unskip',e=>mapSetSkip(e.target,false));
  on('map-undo',async e=>{setButtonBusy(e.target,true);try{mapState={...mapState,...await api(`/files/${mapState.file_id}/sheet-mapping/undo`,'POST',{sheet_name:mapSheet})};activity=await api(`/activities/${activity.id}`);renderWorkspace();mapReset();mapShow();toast(t('map.undone'));}catch(err){toast(err.message);setButtonBusy(e.target,false);}});
  modal.querySelectorAll('[data-map-kind]').forEach(b=>b.onclick=()=>{const k=b.dataset.mapKind;
    if(k!==mapDraft.kind){mapDraft.kind=k;for(const c of Object.keys(mapDraft.columns))if(!mapState.targets[k].includes(mapDraft.columns[c]))mapDraft.columns[c]='ignore';}
    mapDraft.from_proposal=false;mapEditing=true;mapRunCheck();});
  modal.querySelectorAll('input[name="map-header"]').forEach(r=>r.onchange=()=>{mapDraft.header_row=Number(r.value);mapPickHeader=false;mapDraft.from_proposal=false;mapRunCheck();});
  modal.querySelectorAll('[data-map-column]').forEach(sel=>sel.onchange=()=>{const v=sel.value;
    // A meaning belongs to one column: picking it here clears it elsewhere.
    if(v!=='ignore')for(const [k,x] of Object.entries(mapDraft.columns))if(x===v&&k!==sel.dataset.mapColumn)mapDraft.columns[k]='ignore';
    mapDraft.columns[sel.dataset.mapColumn]=v;mapDraft.from_proposal=false;mapRunCheck();});
  $('#map-form').onsubmit=e=>{e.preventDefault();formSubmit(e.target,async()=>{const r=await api(`/files/${mapState.file_id}/sheet-mapping`,'POST',{sheet_name:mapSheet,...mapBody(),from_proposal:mapDraft.from_proposal});
    activity=r.activity;mapState={...mapState,sheets:r.sheets};renderWorkspace();toast(t('map.imported_toast',{n:r.records}));mapNext();});};
}
async function mapSetSkip(button,skip){
  setButtonBusy(button,true);
  try{const r=await api(`/files/${mapState.file_id}/sheet-mapping/skip`,'POST',{sheet_name:mapSheet,skip});activity=r.activity;mapState={...mapState,sheets:r.sheets};renderWorkspace();
    if(skip)mapNext();else{mapReset();mapShow();}}
  catch(e){toast(e.message);setButtonBusy(button,false);}
}
function mapBody(){return {kind:mapDraft.kind,header_row:mapDraft.header_row,columns:Object.fromEntries(Object.entries(mapDraft.columns).filter(([,v])=>v&&v!=='ignore'))};}
async function mapRunCheck(){
  const seq=++mapCheckSeq;mapCheck=null;renderSheetMapping();
  try{const r=await api(`/files/${mapState.file_id}/sheet-mapping/check`,'POST',{sheet_name:mapSheet,...mapBody()});if(seq!==mapCheckSeq)return;mapCheck=r;}
  catch(e){if(seq!==mapCheckSeq)return;mapCheck={columns:[],rows:0,ready:false};toast(e.message);}
  renderSheetMapping();
}
// Without consent at upload, AI is only used after the customer sees what would be sent.
async function mapAskModel(){
  const preview=await api(`/files/${mapState.file_id}/sheet-mapping/preview`,'POST',{sheets:[mapSheet]});
  openModal(t('map.send_title'),`<p>${t('map.send_intro')}</p><details><summary>${t('map.send_show')}</summary><pre class="map-preview">${esc(preview.text)}</pre></details><p id="form-error" class="form-error" role="alert"></p><div class="modal-actions"><button type="button" class="btn" id="map-send-cancel">${t('common.cancel')}</button><button type="button" class="btn primary" id="map-send">${t('map.send')}</button></div>`);
  $('#map-send-cancel').onclick=()=>renderSheetMapping();
  $('#map-send').onclick=async e=>{setButtonBusy(e.target,true);try{mapState=await api(`/files/${mapState.file_id}/sheet-mapping/propose`,'POST',{sheets:[mapSheet],confirm_send:true});mapReset();mapShow();}catch(err){$('#form-error').textContent=err.message;setButtonBusy(e.target,false);}};
}
function sheetLetter(i){let s='';i=Number(i)+1;while(i){const r=(i-1)%26;s=String.fromCharCode(65+r)+s;i=Math.floor((i-1)/26);}return s;}
