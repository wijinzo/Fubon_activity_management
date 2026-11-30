'use strict';
processingLabels.attendance_recognized='att.recognized';
// Attendance is a source of participation statistics; names never become report items.
const attendanceBasePrepare=prepareFile;
prepareFile=function(file){
  if(filePurpose(file)!=='attendance')return attendanceBasePrepare(file);
  const p=file.preparation,data=p?.payload||{},legacy=data.attendance_rows||[];
  let revision=p?.revision||0;
  const table=structuredClone(data.attendance_table||{sessions:[{label:t('att.session'),date:''}],columns_verified:false,identities_verified:false,
    rows:legacy.map(r=>({name:r.name,name_unclear:r.name_unclear,person_ref:'',participant_group:'',organization:'',cells:[{state:r.signature,bbox:[]}]}))});
  const image=/\.(png|jpe?g|webp)$/i.test(file.name),pdf=/\.pdf$/i.test(file.name),visual=image||pdf;
  let pageCount=data.attendance_extraction?.page_count||1;
  const pageUrl=n=>pdf?`/api/files/${file.id}/attendance-pages/${n}`:`/api/files/${file.id}/content`;
  openModal(t('att.title'),`<div id="attendance-job" class="attendance-job" role="status" aria-live="polite" hidden><strong>${t('att.processing')}</strong><progress aria-label="${t('att.processing')}"></progress><span id="attendance-job-time"></span></div><div class="attendance-workspace"><aside><h3>${esc(file.name)}</h3>${pdf?`<label for="attendance-page">${t('att.pdf_page')}</label><select id="attendance-page"></select><p class="helper">${t('att.pdf_help')}</p>`:''}${visual?`<div class="attendance-image-scroll"><div id="attendance-preview-status" class="attendance-preview-status" role="status"><progress aria-label="${t('att.preview_loading')}"></progress><span>${t('att.preview_loading')}</span></div><div class="attendance-image"><img id="attendance-preview" hidden alt="${esc(file.name)}"><span id="attendance-highlight" hidden></span></div></div>`:sourcePreview(file)}${originalFileAction(file)}<p class="helper">${t(visual?'att.send_notice':'att.image_only')}</p><button type="button" class="btn" id="attendance-recognize" ${visual?'':'disabled'}>${t('att.recognize')}</button><p id="attendance-message" role="status" aria-live="polite"></p></aside><form id="attendance-form"><p class="helper">${t('att.intro')}</p><section id="attendance-summary" aria-live="polite"></section><details class="attendance-settings" open><summary>${t('att.sessions')}</summary><div id="attendance-sessions"></div><button type="button" class="btn small" id="attendance-add-session">${t('att.add_session')}</button><p class="helper">${t('att.date_help')}</p></details><label class="inline-check"><input type="checkbox" id="attendance-columns" ${table.columns_verified?'checked':''}>${t('att.columns_verified')}</label><details class="attendance-settings" ${table.rows.length?'':'open'}><summary>${t('att.review_rows')}</summary><label class="inline-check"><input type="checkbox" id="attendance-only-unclear">${t('att.only_unclear')}</label><div class="table-scroll"><table class="dense-table attendance-grid"><thead id="attendance-head"></thead><tbody id="attendance-body"></tbody></table></div><button type="button" class="btn small" id="attendance-add-row">${t('att.add_row')}</button><p class="helper">${t('att.identity_help')}</p><label class="inline-check"><input type="checkbox" id="attendance-identities" ${table.identities_verified?'checked':''}>${t('att.identities_verified')}</label></details><p class="helper">${t('att.output_help')}</p><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button type="button" class="btn" data-impact="prep-close">${t('common.cancel')}</button><button type="submit" class="btn">${t('att.save')}</button><button type="submit" class="btn primary" data-attendance-export>${t('att.create')}</button></div></form></div>`);
  modal.classList.add('preparation-dialog');preparationDirty=false;
  const preview=$('#attendance-preview'),previewStatus=$('#attendance-preview-status');
  const loadPage=page=>{
    if(!preview)return;
    preview.hidden=true;previewStatus.hidden=false;
    previewStatus.innerHTML=`<progress aria-label="${t('att.preview_loading')}"></progress><span>${t(pdf?'att.pdf_converting':'att.preview_loading',{n:page})}</span>`;
    previewStatus.setAttribute('role','status');
    preview.closest('.attendance-image-scroll').setAttribute('aria-busy','true');
    preview.onload=()=>{preview.hidden=false;previewStatus.hidden=true;preview.closest('.attendance-image-scroll').setAttribute('aria-busy','false');};
    preview.onerror=()=>{preview.hidden=true;previewStatus.innerHTML=`<span>${t('att.preview_failed')}</span>`;previewStatus.setAttribute('role','alert');preview.closest('.attendance-image-scroll').setAttribute('aria-busy','false');};
    preview.src=pageUrl(page);
  };
  loadPage(1);
  if(pdf){
    const selector=$('#attendance-page'),message=$('#attendance-message');
    const options=()=>{const selected=selector.value||'1';selector.innerHTML=Array.from({length:pageCount},(_,i)=>`<option value="${i+1}">${t('att.page_n',{n:i+1})}</option>`).join('');selector.value=selected;};
    options();
    selector.onchange=()=>{loadPage(Number(selector.value));$('#attendance-highlight').hidden=true;};
    api(`/files/${file.id}/attendance-pages`).then(info=>{if(selector.isConnected){pageCount=info.page_count;options();}}).catch(error=>{if(message.isConnected){message.textContent=error.message;message.setAttribute('role','alert');}});
    const extraction=data.attendance_extraction;
    if(extraction){
      message.textContent=t('att.pdf_result',{n:extraction.page_count,skipped:(extraction.skipped_pages||[]).join(', ')||'—',duplicates:(extraction.duplicate_pages||[]).map(d=>`${d.page}→${d.duplicate_of}`).join(', ')||'—'});
    }
  }
  if(data.attendance_extraction?.omitted_boxes){
    const note=t('att.boxes_omitted',{n:data.attendance_extraction.omitted_boxes});
    $('#attendance-message').textContent=[$('#attendance-message').textContent,note].filter(Boolean).join(' ');
  }
  const stateOptions=s=>[['present','att.marked'],['blank','att.blank'],['unclear','att.unclear'],['not_applicable','att.not_applicable']].map(([value,key])=>`<option value="${value}" ${s===value?'selected':''}>${t(key)}</option>`).join('');
  const input=(r,key,i)=>`<input data-att-row="${i}" data-att-key="${key}" aria-label="${esc(t('att.'+key))}" maxlength="160" value="${esc(r[key])}">`;
  const renderSummary=()=>{
    let total=0,unclear=0;
    const sessions=table.sessions.map((s,i)=>{const present=table.rows.filter(r=>r.cells[i].state==='present').length,pending=table.rows.filter(r=>r.cells[i].state==='unclear').length;total+=present;unclear+=pending;return `<div><strong>${esc(s.label)}</strong><span>${t('att.session_count',{n:present,pending})}</span></div>`;}).join('');
    const refs=table.rows.filter(r=>r.cells.some(c=>['present','unclear'].includes(c.state))).map(r=>r.person_ref.trim());
    const identityValid=refs.every(Boolean)&&new Set(refs).size===refs.length;
    const unique=table.identities_verified&&identityValid&&!unclear?new Set(table.rows.filter(r=>r.cells.some(c=>c.state==='present')).map(r=>r.person_ref)).size:null;
    $('#attendance-summary').innerHTML=`<div class="attendance-total"><strong>${t('att.total',{n:total})}</strong><span>${unique===null?t('att.unique_unknown'):t('att.unique',{n:unique})}</span></div><div class="attendance-session-counts">${sessions}</div>${unclear?`<p class="warning-text">${t('att.pending',{n:unclear})}</p>`:''}`;
    $('#attendance-form [data-attendance-export]').disabled=!table.rows.length||!!unclear||!table.columns_verified||(table.identities_verified&&!identityValid);
  };
  const render=()=>{
    $('#attendance-sessions').innerHTML=table.sessions.map((s,i)=>`<div class="attendance-session"><label>${t('att.session')}<input data-session="${i}" data-session-key="label" maxlength="160" required value="${esc(s.label)}"></label><label>${t('att.date')}<input type="date" data-session="${i}" data-session-key="date" value="${esc(s.date)}"></label><button type="button" class="btn small" data-remove-session="${i}" aria-label="${t('att.remove_session')}" ${table.sessions.length===1?'disabled':''}>${icon('trash')}</button></div>`).join('');
    $('#attendance-head').innerHTML=`<tr>${['att.name','att.participant_group','att.organization','att.person_ref'].map(k=>`<th>${t(k)}</th>`).join('')}${table.sessions.map(s=>`<th>${esc(s.label)}</th>`).join('')}<th>${t('common.actions')}</th></tr>`;
    $('#attendance-body').innerHTML=table.rows.map((r,i)=>`<tr data-attendance-row-index="${i}" ${$('#attendance-only-unclear').checked&&!r.cells.some(c=>c.state==='unclear')?'hidden':''}>${['name','participant_group','organization','person_ref'].map(key=>`<td>${key==='name'&&pdf?`<span class="subtext">${t('att.page_n',{n:r.cells.find(c=>c.state!=='not_applicable')?.page||1})}</span>`:''}${input(r,key,i)}${key==='name'&&r.name_unclear?`<span class="subtext">${t('att.name_unclear')}</span>`:''}</td>`).join('')}${r.cells.map((c,j)=>`<td><select data-att-cell="${i}" data-session-index="${j}" aria-label="${esc(table.sessions[j].label)} · ${i+1}">${stateOptions(c.state)}</select></td>`).join('')}<td><button type="button" class="btn small" data-remove-row="${i}" aria-label="${t('att.remove_row')}">${icon('trash')}</button></td></tr>`).join('');
    renderSummary();
  };
  const changed=()=>{preparationDirty=true;renderSummary();};
  const highlight=(i,j)=>{
    const cell=table.rows[i]?.cells[j],box=cell?.bbox||[],el=$('#attendance-highlight');if(!el)return;
    if(pdf&&cell?.state!=='not_applicable'){
      const selector=$('#attendance-page'),page=cell?.page||1;
      if(Number(selector.value)!==page){selector.value=String(page);loadPage(page);}
    }
    el.hidden=box.length!==4;
    if(box.length===4){Object.assign(el.style,{left:`${box[0]*100}%`,top:`${box[1]*100}%`,width:`${(box[2]-box[0])*100}%`,height:`${(box[3]-box[1])*100}%`});el.scrollIntoView({block:'nearest',inline:'nearest'});}
    modal.querySelectorAll('[data-attendance-row-index]').forEach(row=>row.classList.toggle('selected',Number(row.dataset.attendanceRowIndex)===i));
  };
  $('#attendance-form').addEventListener('focusin',e=>{if(e.target.matches('[data-att-cell]'))highlight(Number(e.target.dataset.attCell),Number(e.target.dataset.sessionIndex));});
  $('#attendance-form').addEventListener('input',e=>{
    const el=e.target;
    if(el.matches('[data-att-row]')){table.rows[el.dataset.attRow][el.dataset.attKey]=el.value;if(el.dataset.attKey==='name')table.rows[el.dataset.attRow].name_unclear=false;}
    else if(el.matches('[data-att-cell]')){table.rows[el.dataset.attCell].cells[el.dataset.sessionIndex].state=el.value;highlight(Number(el.dataset.attCell),Number(el.dataset.sessionIndex));}
    else if(el.matches('[data-session]')){table.sessions[el.dataset.session][el.dataset.sessionKey]=el.value;table.columns_verified=false;$('#attendance-columns').checked=false;}
    else if(el.id==='attendance-columns')table.columns_verified=el.checked;
    else if(el.id==='attendance-identities')table.identities_verified=el.checked;
    else return;
    changed();
  });
  $('#attendance-only-unclear').onchange=render;
  $('#attendance-add-row').onclick=()=>{if(table.rows.length>=500)return;table.rows.push({name:'',name_unclear:false,person_ref:'',participant_group:'',organization:'',cells:table.sessions.map(()=>({state:'unclear',bbox:[]}))});changed();render();};
  $('#attendance-add-session').onclick=()=>{if(table.sessions.length>=20)return;table.sessions.push({label:t('att.session')+' '+(table.sessions.length+1),date:''});table.rows.forEach(r=>r.cells.push({state:'unclear',bbox:[]}));table.columns_verified=false;$('#attendance-columns').checked=false;changed();render();};
  $('#attendance-form').addEventListener('click',e=>{
    const b=e.target.closest('[data-remove-row],[data-remove-session]');if(!b)return;
    if(b.hasAttribute('data-remove-row'))table.rows.splice(Number(b.dataset.removeRow),1);
    else{const i=Number(b.dataset.removeSession);table.sessions.splice(i,1);table.rows.forEach(r=>r.cells.splice(i,1));table.columns_verified=false;$('#attendance-columns').checked=false;}
    changed();render();
  });
  $('#attendance-recognize').onclick=async e=>{
    if(!confirm(t('att.consent')))return;
    if((table.rows.length||preparationDirty)&&!confirm(t('att.overwrite')))return;
    const button=e.currentTarget,form=$('#attendance-form'),message=$('#attendance-message');
    const job=$('#attendance-job'),started=Date.now();
    const controls=[...form.querySelectorAll('input,select,textarea,button'),...modal.querySelectorAll('#attendance-page')].map(el=>[el,el.disabled]);
    controls.forEach(([el])=>el.disabled=true);
    job.hidden=false;form.setAttribute('aria-busy','true');job.scrollIntoView({block:'nearest'});
    const tick=()=>{if(job.isConnected)$('#attendance-job-time').textContent=t('att.elapsed',{n:Math.floor((Date.now()-started)/1000)});};
    tick();const timer=setInterval(tick,1000);
    setButtonBusy(button,true);message.textContent=t('att.processing');
    try{
      const result=await api(`/files/${file.id}/process`,'POST',{revision,consent:true,overwrite:true});
      if(!result.available){message.textContent=result.message;return;}
      activity=result.activity;renderWorkspace();
      if(modal.open&&modal.contains(form)){prepareFile(activity.files.find(f=>f.id===file.id));const current=$('#attendance-message');current.textContent=[result.message,current.textContent].filter(Boolean).join(' ');}
      else toast(result.message);
    }catch(error){message.textContent=error.message;message.setAttribute('role','alert');}
    finally{
      clearInterval(timer);
      if(job.isConnected){job.hidden=true;form.setAttribute('aria-busy','false');controls.forEach(([el,disabled])=>el.disabled=disabled);}
      if(button.isConnected)setButtonBusy(button,false);
    }
  };
  $('#attendance-form').onsubmit=async e=>{
    e.preventDefault();const exporting=e.submitter?.hasAttribute('data-attendance-export');
    await formSubmit(e.target,async()=>{
      if(exporting&&activity.records.some(r=>r.source.kind==='attendance'&&r.source.file_id===file.id))throw new Error(t('att.already_exported'));
      activity=await api(`/files/${file.id}/preparation`,'PATCH',{purpose:'attendance',revision,review_status:exporting?'confirmed':'pending_review',
        payload:{text:data.text||'',location:data.location||'',attendance_rows:[],survey_rows:[],attendance_table:table}});
      revision=activity.files.find(f=>f.id===file.id).preparation.revision;preparationDirty=false;
      if(exporting)activity=await api(`/files/${file.id}/attendance-export`,'POST',{revision});
      modal.close();renderWorkspace();toast(t(exporting?'att.created':'att.saved'));
    });
  };
  render();
  mountFilePurpose(file,'attendance');
};
const attendanceBaseDetail=evidenceDetail;
evidenceDetail=function(file){
  attendanceBaseDetail(file);
  if(filePurpose(file)!=='attendance')return;
  const stats=file.preparation?.participation_summary;
  const button=modal.querySelector('[data-impact="prepare"]');if(button)button.textContent=t('common.edit');
  if(!stats)return;
  modal.querySelector('.drawer-status').insertAdjacentHTML('afterend',`<section class="attendance-total"><strong>${t('att.total',{n:stats.participant_attendances})}</strong><span>${stats.unique_participants===null?t('att.unique_unknown'):t('att.unique',{n:stats.unique_participants})}</span>${stats.needs_review?`<span>${t('att.pending',{n:stats.needs_review})}</span>`:''}</section>`);
};
