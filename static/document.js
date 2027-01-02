'use strict';
processingLabels.proposal_prepared='proposal.processing';
const proposalFields=[['goal','proposal.field.goal'],['target_group','proposal.field.target_group'],['planned_participants','proposal.field.planned_participants'],['planned_date','proposal.field.planned_date'],['planned_time','proposal.field.planned_time'],['location','proposal.field.location'],['planned_resources','proposal.field.planned_resources'],['planned_activities','proposal.field.planned_activities'],['expected_outcomes','proposal.field.expected_outcomes'],['other','proposal.field.other']];
const documentBasePrepare=prepareFile;
prepareFile=function(file){return filePurpose(file)==='document'?prepareDocumentFile(file):documentBasePrepare(file);};
function prepareDocumentFile(file,automatic=false,highlightIndex=null){
  const p=file.preparation,data=p?.payload||{},meta=data.proposal_extraction||{},pdf=/\.pdf$/i.test(file.name),image=/\.(png|jpe?g|webp|heic|heif)$/i.test(file.name);
  const items=structuredClone(data.proposal_items|| (data.text?[{field:'other',value:data.text,quote:data.text.slice(0,500),page:1}]:[]));
  const reportItems=structuredClone(documentReportDraftItems(data));
  openModal(t('proposal.title'),`<div class="preparation-grid"><aside><h3>${esc(file.name)}</h3>${pdf?`<label for="document-page">${t('att.pdf_page')}</label><input id="document-page" type="number" min="1" step="1" value="1" ${meta.page_count?`max="${Number(meta.page_count)}"`:''}><iframe id="document-preview" class="document-pdf-preview" title="${esc(file.name)}"></iframe><p class="helper">${t('proposal.pdf_original_help')}</p>`:image?sourcePreview(file):/\.pptx$/i.test(file.name)?`<iframe class="document-pdf-preview" src="/api/files/${file.id}/view?lang=${encodeURIComponent(uiLang)}" title="${esc(file.name)}"></iframe>`:`<details ${meta.source_text?'open':''}><summary>${t('proposal.original_text')}</summary><pre class="source-quote" style="white-space:pre-wrap;max-height:45vh;overflow:auto">${esc(meta.source_text||t('proposal.open_original'))}</pre></details>`}${originalFileAction(file)}<p class="helper">${t('proposal.notice')}</p><button type="button" class="btn" id="document-process">${t(items.length?'proposal.regenerate':'proposal.generate')}</button></aside><form id="document-form"><div id="document-status" role="status" aria-live="polite"></div><p class="helper">${t('document_report.report_note')}</p>${documentReportEditor(reportItems)}<p class="helper">${t('proposal.auto_help')}</p><details class="document-planning-reference"><summary>${t('document_report.activity_context')}</summary><div id="document-items"></div><button type="button" class="btn" id="document-add">${t('proposal.add')}</button></details><label for="document-location">${t('imp.prep.source_location')}</label><input id="document-location" maxlength="300" value="${esc(data.location||'')}"><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button type="button" class="btn" data-impact="prep-close">${t('common.cancel')}</button><button class="btn" type="submit">${t('photo.save')}</button><button class="btn primary" type="submit" data-document-confirm>${t('proposal.confirm')}</button></div></form></div>`);
  modal.classList.add('preparation-dialog');preparationDirty=false;
  const preview=page=>{
    if(!pdf)return;
    const selector=$('#document-page');
    if(!Number.isInteger(page)||page<1||meta.page_count&&page>meta.page_count){selector.reportValidity();return;}
    const frame=$('#document-preview');frame.src=`/api/files/${file.id}/view?lang=${encodeURIComponent(uiLang)}#page=${page}&view=FitH`;
    frame.title=file.name+' · '+t('att.page_n',{n:page});
  };
  if(pdf){preview(1);$('#document-page').onchange=event=>preview(Number(event.target.value));}
  const render=()=>{
    const indexed=items.map((item,i)=>({item,i}));
    $('#document-items').innerHTML=proposalFields.map(([key,fieldLabel])=>{const group=indexed.filter(row=>row.item.field===key);if(!group.length)return '';return `<section class="document-planning-group" data-planning-field="${key}"><div class="section-head document-group-heading"><h4>${t(fieldLabel)}</h4><span class="count">${group.length}</span></div>${group.map(({item,i})=>`<section class="drawer-section" data-proposal-item="${i}"><label>${t('proposal.field_label')}<select data-proposal-key="field">${proposalFields.map(([key,label])=>`<option value="${key}" ${key===item.field?'selected':''}>${t(label)}</option>`).join('')}</select></label><label>${t('proposal.value')}<textarea data-proposal-key="value" maxlength="3000" required rows="3">${esc(item.value)}</textarea></label><label>${t('proposal.quote')}<textarea data-proposal-key="quote" maxlength="500" required rows="2">${esc(item.quote)}</textarea></label><div class="actions">${pdf?`<button class="btn small" type="button" data-document-page="${item.page}">${t('att.page_n',{n:item.page})}</button>`:''}<button class="btn small danger-text" type="button" data-document-remove="${i}">${t('proposal.remove')}</button></div></section>`).join('')}</section>`;}).join('');
  };
  render();
  mountDocumentReportEditor(reportItems,()=>Number($('#document-page')?.value)||1);
  if(highlightIndex!==null){const row=modal.querySelector(`[data-proposal-item="${highlightIndex}"]`);if(row){row.closest('.document-planning-reference').open=true;row.style.borderLeft='3px solid var(--accent)';row.scrollIntoView({block:'center'});row.querySelector('textarea')?.focus({preventScroll:true});}}
  const form=$('#document-form'),button=$('#document-process'),status=$('#document-status');
  form.oninput=event=>{const row=event.target.closest('[data-proposal-item]');if(row&&event.target.dataset.proposalKey)items[Number(row.dataset.proposalItem)][event.target.dataset.proposalKey]=event.target.value;preparationDirty=true;};
  form.onchange=event=>{if(event.target.dataset.proposalKey==='field')render();};
  $('#document-add').onclick=()=>{if(items.length>=100)return;items.push({field:'other',value:'',quote:'',page:Number($('#document-page')?.value)||1});preparationDirty=true;render();};
  form.addEventListener('click',event=>{const remove=event.target.closest('[data-document-remove]'),page=event.target.closest('[data-document-page]');if(remove){items.splice(Number(remove.dataset.documentRemove),1);preparationDirty=true;render();}if(page){$('#document-page').value=page.dataset.documentPage;preview(Number(page.dataset.documentPage));}});
  const run=async()=>{
    if((items.length||reportItems.length||preparationDirty)&&!confirm(t('proposal.overwrite')))return;
    const controls=[...form.querySelectorAll('button,input,textarea,select'),...modal.querySelectorAll('#document-page')].map(el=>[el,el.disabled]);controls.forEach(([el])=>el.disabled=true);setButtonBusy(button,true);form.setAttribute('aria-busy','true');
    status.innerHTML=`<p class="audio-next-note">${t('proposal.working')}<progress style="width:100%" aria-label="${t('proposal.working')}"></progress></p>`;status.scrollIntoView({block:'nearest'});
    try{const result=await api(`/files/${file.id}/process`,'POST',{revision:p?.revision||0,consent:true,overwrite:true});if(!result.available){status.textContent=result.message;return;}activity=result.activity;renderWorkspace();if(modal.open&&modal.contains(form)){prepareDocumentFile(activity.files.find(f=>f.id===file.id));$('#document-status').textContent=result.message;}else toast(result.message);}
    catch(error){status.textContent=error.message;status.setAttribute('role','alert');}
    finally{if(form.isConnected){controls.forEach(([el,disabled])=>el.disabled=disabled);form.setAttribute('aria-busy','false');setButtonBusy(button,false);}}
  };
  button.onclick=run;
  form.onsubmit=event=>{event.preventDefault();const confirmed=event.submitter?.hasAttribute('data-document-confirm');formSubmit(form,async()=>{activity=await api(`/files/${file.id}/preparation`,'PATCH',{purpose:'document',revision:p?.revision||0,review_status:confirmed?'confirmed':'pending_review',payload:{proposal_items:items,report_items:reportItems,report_items_reviewed:true,location:$('#document-location').value}});preparationDirty=false;modal.close();renderWorkspace();toast(t(confirmed?'proposal.confirmed':'proposal.saved'));if(confirmed&&reportItems.length)useDocumentData(activity.files.find(f=>f.id===file.id));});};
  mountFilePurpose(file,'document');
  if(automatic)run();
}


const proposalActivityTargets={planned_date:'activity_date',planned_time:'activity_time',location:'location'};
function proposalActivitySourceLink(key){
  const source=activity.field_sources?.[key];
  const file=source&&activity.files.find(f=>f.id===source.file_id);
  if(!file||activity[key]!==source.value)return '';
  return `<button type="button" class="btn text small" data-proposal-snapshot="${key}">${t('proposal.source_link')} · ${esc(file.name)}${source.automatic?` · ${t(file.preparation?.review_status==='confirmed'&&file.preparation?.revision===source.revision?'proposal.auto_done':'proposal.auto_pending')}`:''}</button>`;
}
function proposalFieldLinks(file){
  const prep=file.preparation,items=prep?.payload?.proposal_items||[];
  const reportFields=new Set(['target_group','planned_resources','planned_activities','planned_participants']);
  const indexed=items.map((item,i)=>({item,i})).filter(row=>!reportFields.has(row.item.field));
  return `<h4>${t('document_report.activity_context')}</h4>${proposalFields.map(([fieldKey,fieldLabel])=>{const group=indexed.filter(row=>row.item.field===fieldKey);if(!group.length)return '';return `<section class="document-planning-group" data-planning-field="${fieldKey}"><div class="section-head document-group-heading"><h5>${t(fieldLabel)}</h5><span class="count">${group.length}</span></div>${group.map(({item,i})=>{
    const target=proposalActivityTargets[item.field],source=activity.field_sources?.[target];
    const automatic=source?.automatic&&source.file_id===file.id&&source.item_index===i&&activity[target]===source.value;
    return `<div class="drawer-section"><button type="button" class="btn text small" data-proposal-source="${file.id}" data-item="${i}">${esc(t('proposal.field.'+item.field))}</button><p>${esc(item.value)}</p><div class="actions">${target?`<span>${t('ws.activity_information')} / ${esc(label(target))}</span><button type="button" class="btn small" data-proposal-apply="${file.id}" data-item="${i}" ${prep.review_status==='confirmed'?'':'disabled'}>${t('proposal.apply')}</button>${automatic?`<span class="badge">${t(prep.review_status==='confirmed'&&prep.revision===source.revision?'proposal.auto_done':'proposal.auto_pending')}</span>`:activity[target]?`<p class="helper">${t('proposal.different',{value:esc(activity[target])})}</p>`:`<p class="helper">${t('proposal.ambiguous')}</p>`}`:`<span>${t('proposal.reference')}</span>`}</div></div>`;
  }).join('')}</section>`;}).join('')}${prep?.review_status!=='confirmed'?`<p class="helper">${t('proposal.review_to_apply')}</p>`:''}`;
}
function proposalDateSuggestion(value){
  value=value.replace(/\s+/g,'');
  const matches=[...value.matchAll(/(?:(\d{4})(?:年|[-/]))?(\d{1,2})(?:月|[-/])(\d{1,2})日?/g)];
  const explicit=matches.find(match=>match[1])?.[1];if(!explicit)return '';
  let year=explicit;const dates=[];
  const add=(y,m,d)=>{const text=`${y}-${m.padStart(2,'0')}-${d.padStart(2,'0')}`,parsed=new Date(text+'T00:00:00Z');if(!Number.isFinite(parsed.getTime())||parsed.toISOString().slice(0,10)!==text)return false;dates.push(text);return true;};
  for(const match of matches){if(match[1])year=match[1];if(!add(year,match[2],match[3]))return '';}
  for(const match of value.matchAll(/(?:至|到|[~～–—-])(\d{1,2})日(?!\d)/g)){
    const preceding=matches.filter(m=>m.index+m[0].length<=match.index),previous=preceding.at(-1);
    if(previous&&!add([...preceding].reverse().find(m=>m[1])?.[1]||explicit,previous[2],match[1]))return '';
  }
  return dates.sort()[0]||'';
}

function applyProposalField(file,index){
  const prep=file.preparation,item=prep?.payload?.proposal_items?.[index],key=proposalActivityTargets[item?.field];
  if(!key||prep.review_status!=='confirmed')return;
  const previous=activity[key]||'',suggestion=key==='activity_date'?proposalDateSuggestion(item.value):item.value,value=suggestion||(key==='activity_date'?previous:'');
  const incompleteDate=key==='activity_date'&&!suggestion;
  openModal(t('proposal.apply_title'),`<form id="proposal-apply-form"><p class="helper">${t('document_report.step')}</p><p>${t('proposal.apply_help')}</p><h3>${t('ws.activity_information')} / ${esc(label(key))}</h3><p>${t('proposal.current')}: ${fmt(previous)}</p><blockquote class="source-quote">${esc(item.value)}<br>${esc(item.quote)}<br>${esc(file.name)} · ${t('att.page_n',{n:item.page})}</blockquote><label for="proposal-apply-value">${t('proposal.new_value')}</label><input id="proposal-apply-value" name="value" type="${key==='activity_date'?'date':'text'}" maxlength="${key==='activity_date'?10:160}" required value="${esc(value)}">${key==='activity_date'&&!incompleteDate?`<p class="helper">${t('proposal.apply_date_help')}</p>`:''}<p class="helper">${t('proposal.preview_help')}</p><p id="form-error" class="form-error" role="alert"></p><p id="proposal-date-status" role="status" class="date-status" hidden></p><div id="proposal-apply-preview"></div>${actionsFooter(t('document_report.preview'))}</form>`);
  let reviewedValue=null;
  const syncDateButton=()=>{
    const value=$('#proposal-apply-value').value;
    const reason=incompleteDate&&(!value?'proposal.no_date':value===previous?'proposal.same_date':'');
    const status=$('#proposal-date-status'),submit=$('#proposal-apply-form button[type=submit]');
    status.hidden=!reason;
    status.textContent=reason?t(reason):'';
    submit.disabled=!!reason;
    submit.setAttribute('aria-describedby',status.id);
  };
  syncDateButton();
  $('#proposal-apply-value').oninput=()=>{reviewedValue=null;$('#proposal-apply-preview').innerHTML='';$('#proposal-apply-form button[type=submit]').textContent=t('document_report.preview');syncDateButton();};
  $('#proposal-apply-form').onsubmit=event=>{event.preventDefault();formSubmit(event.target,async fd=>{
    const value=fd.get('value');
    if(reviewedValue!==value){reviewedValue=value;$('#proposal-apply-preview').innerHTML=`<dl class="info-grid"><div><dt>${esc(label(key))}</dt><dd>${fmt(previous)} → <strong>${esc(value)}</strong></dd></div></dl>`;event.target.querySelector('button[type=submit]').textContent=t('document_report.confirm');return;}
    activity=await api(`/files/${file.id}/document-apply`,'POST',{revision:prep.revision,item_index:index,value:fd.get('value'),previous_value:previous,confirmed:true});
    modal.close();renderWorkspace();toast(t('proposal.applied'));evidenceDetail(activity.files.find(f=>f.id===file.id));
  });};
}
document.addEventListener('click',event=>{
  const snapshot=event.target.closest('[data-proposal-snapshot]');
  if(snapshot){event.preventDefault();showProposalSnapshot(snapshot.dataset.proposalSnapshot);return;}
  const source=event.target.closest('[data-proposal-source]'),apply=event.target.closest('[data-proposal-apply]'),button=source||apply;
  if(!button)return;event.preventDefault();
  const file=activity.files.find(f=>f.id===(source?button.dataset.proposalSource:button.dataset.proposalApply));if(!file)return;
  const index=Number(button.dataset.item);
  if(source)prepareDocumentFile(file,false,index);else applyProposalField(file,index);
});

function showProposalSnapshot(key){
  const source=activity.field_sources?.[key],file=activity.files.find(f=>f.id===source?.file_id);if(!file)return;
  if(source.clue_id){showClueSource(source);return;}
  const stale=file.preparation?.revision!==source.revision;
  openModal(t('proposal.source_link'),`<h3>${esc(label(key))}: ${esc(source.value)}</h3><p>${esc(file.name)} · ${t('att.page_n',{n:source.page})}</p><blockquote class="source-quote">${esc(source.source_value)}<br>${esc(source.quote)}</blockquote>${stale?`<p class="audio-next-note">${t('proposal.source_changed')}</p>`:''}<button type="button" class="btn" id="proposal-open-source">${t('proposal.title')}</button>`);
  $('#proposal-open-source').onclick=()=>{prepareDocumentFile(file,false,stale?null:source.item_index);};
}
