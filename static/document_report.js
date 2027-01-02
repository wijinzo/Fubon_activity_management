'use strict';
// Uses the current document preparation and the existing conflict cards; no extra extraction request.
const documentReportFields={
  stakeholders:['organization_name','participant_group','audience','personnel_role','content_description'],
  inputs:['personnel_type','personnel_role','personnel_count','working_hours','total_person_hours','resource_item','resource_quantity','resource_unit','financial_amount','currency','content_description'],
  outputs:['participant_group','organization_name','participant_count','unique_participant_count','registration_count','response_count','activity_duration_hours','session_count','output_item','output_quantity','output_unit','content_description']
};
const documentReportFieldLabel=k=>k==='content_description'?t('document_report.description'):label(k);
const documentReportNumeric=new Set(['personnel_count','working_hours','total_person_hours','resource_quantity','financial_amount','participant_count','unique_participant_count','registration_count','response_count','activity_duration_hours','session_count','output_quantity']);
const documentReportInteger=new Set(['personnel_count','participant_count','unique_participant_count','registration_count','response_count','session_count']);
const documentMeasureLabels={attendances:'document_report.attendances',online_attendances:'document_report.online_attendances',people:'document_report.people',registrations:'document_report.registrations',responses:'document_report.responses'};
const documentScopeText=scope=>Object.entries(scope||{}).filter(([,v])=>v).map(([k,v])=>k==='measure'&&documentMeasureLabels[v]?t(documentMeasureLabels[v]):esc(v)).join(' · ');
const documentReportScope=['activity_name','activity_date','reporting_period','subject','measure','coverage'];
const documentScopeLabel=k=>k==='subject'?'document_report.subject':k==='measure'?'document_report.measure':k==='coverage'?'document_report.coverage':'label.'+k;
const documentNatureOptions=value=>['actual','planned','unclear'].map(v=>`<option value="${v}" ${v===value?'selected':''}>${t('label.'+v)}</option>`).join('');
function legacyDocumentReportItems(items=[]){
  const targets={target_group:'stakeholders',planned_resources:'inputs',planned_activities:'outputs',planned_participants:'outputs'};
  return items.filter(i=>targets[i.field]).map(i=>({category:targets[i.field],title:(label(targets[i.field])+' · '+i.value).slice(0,180),nature:'planned',fields:i.field==='target_group'?{audience:i.value}:{content_description:i.value},scope:{},quote:i.quote,page:i.page||1}));
}
function documentReportDraftItems(payload={}){
  return payload.report_items?.length||payload.report_items_reviewed?payload.report_items||[]:legacyDocumentReportItems(payload.proposal_items||[]);
}
function documentCategoryMarkup(items,renderItem,className='document-category-group'){
  const indexed=items.map((item,index)=>({item,index}));
  return Object.keys(documentReportFields).map(category=>{
    const group=indexed.filter(row=>row.item.category===category);if(!group.length)return '';
    return `<section class="${className}" data-document-category="${category}"><div class="section-head document-group-heading"><h4>${label(category)}</h4><span class="count">${group.length}</span></div>${group.map(({item,index})=>renderItem(item,index)).join('')}</section>`;
  }).join('');
}
function documentReportGroupedValues(items,file){
  return Object.keys(documentReportFields).map(category=>{
    const group=items.filter(item=>item.category===category);if(!group.length)return '';
    const keys=documentReportFields[category].filter(key=>group.some(item=>item.fields[key]!==undefined&&item.fields[key]!==null&&item.fields[key]!==''));
    return `<section class="document-category-group" data-document-category="${category}"><div class="section-head document-group-heading"><h4>${label(category)}</h4><span class="count">${group.length}</span></div>${keys.map(key=>`<div class="document-field-group" data-document-field-group="${key}"><h5>${esc(documentReportFieldLabel(key))}</h5>${group.filter(item=>item.fields[key]!==undefined&&item.fields[key]!==null&&item.fields[key]!=='').map(item=>`<div class="document-group-value"><p><span class="extracted-copy">${fmt(item.fields[key])}${key==='financial_amount'&&item.fields.currency?` ${esc(item.fields.currency)}`:key==='output_quantity'&&item.fields.output_unit?` ${esc(item.fields.output_unit)}`:key==='resource_quantity'&&item.fields.resource_unit?` ${esc(item.fields.resource_unit)}`:''}</span><span class="badge outline">${t('label.'+item.nature)}</span>${item.record_ids?.length?`<span class="badge green">${t('document_report.already')}</span>`:''}${!documentReportNumeric.has(key)?` <button type="button" class="text-link document-value-edit" data-document-value-edit="${file.id}" data-item-index="${item.index??items.indexOf(item)}" data-value-field="${key}" aria-label="${esc(t('document_report.edit_value'))} · ${esc(documentReportFieldLabel(key))}">${t('common.edit')}</button>`:''}</p><details class="document-group-source"><summary>${esc(file.name)} · ${t('att.page_n',{n:item.page})}</summary><blockquote class="source-quote">${esc(item.quote)}</blockquote></details>${item.key&&documentItemConflicts(item).some(c=>c.open)?documentReviewLink():''}</div>`).join('')}</div>`).join('')}</section>`;
  }).join('');
}
function documentReportEditor(items){
  return `<section class="document-report-editor"><h3>${t('document_report.title')}</h3><p class="helper">${t('document_report.help')}</p><div id="document-report-items"></div><button type="button" class="btn" id="document-report-add">${t('document_report.add')}</button></section>`;
}
function mountDocumentReportEditor(items,pageNumber){
  const host=$('#document-report-items');if(!host)return;
  const render=()=>{
    host.innerHTML=documentCategoryMarkup(items,(item,i)=>`<section class="document-report-item" data-report-item="${i}"><header class="extracted-head"><strong>${label(item.category)} · ${i+1}</strong><span class="badge outline">${t('att.page_n',{n:item.page})}</span></header><div class="document-report-grid"><label>${t('ws.category')}<select data-report-key="category">${Object.keys(documentReportFields).map(c=>`<option value="${c}" ${c===item.category?'selected':''}>${label(c)}</option>`).join('')}</select></label><label>${t('document_report.nature')}<select data-report-key="nature">${documentNatureOptions(item.nature)}</select></label></div><label>${t('label.title')}<input data-report-key="title" maxlength="180" required value="${esc(item.title)}"></label><div class="document-report-values">${Object.entries(item.fields).map(([key,value])=>`<div class="document-report-field"><label>${esc(documentReportFieldLabel(key))}${!documentReportNumeric.has(key)&&!['currency','resource_unit','output_unit'].includes(key)?`<textarea data-report-field="${key}" rows="2" maxlength="${key==='content_description'?3000:10000}" >${esc(value)}</textarea>`:`<input data-report-field="${key}" type="${documentReportNumeric.has(key)?'number':'text'}" ${documentReportNumeric.has(key)?`min="0" step="${documentReportInteger.has(key)?'1':'any'}"`:''} value="${esc(value)}">`}</label><button type="button" class="btn small" data-report-remove-field="${key}" aria-label="${esc(t('document_report.remove_field'))} · ${esc(documentReportFieldLabel(key))}">×</button></div>`).join('')}</div><div class="actions"><label class="sr-only" for="report-add-field-${i}">${t('document_report.field')}</label><select id="report-add-field-${i}" data-report-new-field><option value="">${t('document_report.field')}</option>${documentReportFields[item.category].filter(k=>!(k in item.fields)).map(k=>`<option value="${k}">${esc(label(k))}</option>`).join('')}</select></div><details class="document-report-scope"><summary>${t('document_report.scope')}</summary><div class="document-report-grid">${documentReportScope.map(k=>`<label>${t(documentScopeLabel(k))}${k==='measure'?`<select data-report-scope="measure"><option value=""></option>${item.scope[k]&&!documentMeasureLabels[item.scope[k]]?`<option value="${esc(item.scope[k])}" selected>${esc(item.scope[k])}</option>`:''}${['attendances','online_attendances','people','registrations','responses'].map(v=>`<option value="${v}" ${item.scope[k]===v?'selected':''}>${t(documentMeasureLabels[v])}</option>`).join('')}</select>`:`<input data-report-scope="${k}" type="${k==='activity_date'?'date':'text'}" maxlength="160" value="${esc(item.scope[k]||'')}">`}</label>`).join('')}</div></details><label>${t('proposal.quote')}<textarea data-report-key="quote" maxlength="1500" required rows="3">${esc(item.quote)}</textarea></label><div class="actions"><label>${t('att.pdf_page')}<input type="number" min="1" max="10" step="1" data-report-key="page" value="${item.page}"></label><button type="button" class="btn small danger-text" data-report-remove>${t('proposal.remove')}</button></div></section>`,'document-editor-group');
  };
  render();
  host.addEventListener('input',event=>{
    const row=event.target.closest('[data-report-item]');if(!row)return;const item=items[Number(row.dataset.reportItem)],el=event.target;
    if(el.dataset.reportField){const k=el.dataset.reportField;item.fields[k]=documentReportNumeric.has(k)?(el.value===''?null:Number(el.value)):el.value;}
    if(el.dataset.reportScope)item.scope[el.dataset.reportScope]=el.value;
    if(el.dataset.reportKey&&el.dataset.reportKey!=='category')item[el.dataset.reportKey]=el.dataset.reportKey==='page'?Number(el.value):el.value;
    if(el.dataset.reportKey==='page')row.querySelector('.extracted-head span').textContent=t('att.page_n',{n:item.page});
    preparationDirty=true;
  });
  host.addEventListener('change',event=>{
    const row=event.target.closest('[data-report-item]');if(!row)return;const item=items[Number(row.dataset.reportItem)],el=event.target;
    if(el.dataset.reportKey==='category'){item.category=el.value;item.fields=Object.fromEntries(Object.entries(item.fields).filter(([k])=>documentReportFields[item.category].includes(k)));render();preparationDirty=true;}
    if(el.hasAttribute('data-report-new-field')&&el.value){item.fields[el.value]=documentReportNumeric.has(el.value)?null:'';preparationDirty=true;render();}
  });
  host.addEventListener('click',event=>{
    const row=event.target.closest('[data-report-item]');if(!row)return;const i=Number(row.dataset.reportItem);
    if(event.target.closest('[data-report-remove]')){items.splice(i,1);preparationDirty=true;render();}
    const remove=event.target.closest('[data-report-remove-field]');if(remove){delete items[i].fields[remove.dataset.reportRemoveField];preparationDirty=true;render();}
  });
  $('#document-report-add').onclick=()=>{if(items.length>=100)return;items.push({category:'stakeholders',title:'',nature:'unclear',fields:{content_description:''},scope:{},quote:'',page:pageNumber()});preparationDirty=true;render();const row=host.querySelector(`[data-report-item="${items.length-1}"]`);row?.scrollIntoView({block:'nearest'});row?.querySelector('input')?.focus();};
}
function documentItemConflicts(item){return (activity.conflicts||[]).filter(c=>c.document_report&&c.items.some(s=>s.ref.document_key===item.key&&s.file_id===item.file_id));}
function documentReviewLink(){return `<a class="text-link" href="#activity/${activity.id}/review" data-document-conflicts>${t('document_report.check')} ${icon('arrow')}</a>`;}
function documentReportUsage(file){
  const items=(activity.document_candidates||[]).filter(i=>i.file_id===file.id);if(filePurpose(file)!=='document')return '';
  const displayItems=items.length?items:documentReportDraftItems(file.preparation?.payload).map(i=>({...i,record_ids:[],file_id:file.id}));
  return `<section class="drawer-section document-report-usage"><div class="section-head"><h3>${t('document_report.title')}</h3><div class="actions"><button type="button" class="btn small ${items.length?'':'primary'}" data-document-source="${file.id}">${t('document_report.prepare')}</button>${items.length?`<button type="button" class="btn small primary" data-document-use="${file.id}">${t('document_report.use')}</button>`:''}</div></div><p class="helper">${t('document_report.entry_help')}</p>${!items.length?`<p class="helper">${t(displayItems.length?'document_report.extracted_unmapped':file.preparation?.payload?.proposal_extraction?'document_report.no_candidates':'document_report.not_prepared')}</p>`:''}<div class="document-report-summary">${Object.keys(documentReportFields).map(c=>`<span>${label(c)} ${displayItems.filter(i=>i.category===c).length}</span>`).join('')}</div>${documentReportGroupedValues(displayItems,file)}</section>`;
}
function useDocumentData(file,selectedKey=null,initialSelections=[]){
  const items=(activity.document_candidates||[]).filter(i=>i.file_id===file.id),selections=new Map(initialSelections.map(selection=>[selection.key,selection]));
  const render=()=>{
    openModal(t('document_report.use'),`<p class="helper">${t('document_report.step')}</p><h3>${t('document_report.choose')}</h3>${(file.preparation?.payload?.proposal_items||[]).some(i=>proposalActivityTargets[i.field])?`<section class="document-use-item"><h3>${t('ws.activity_information')}</h3>${file.preparation.payload.proposal_items.map((item,index)=>proposalActivityTargets[item.field]?`<p>${esc(item.value)} <button class="btn small" type="button" data-proposal-apply="${file.id}" data-item="${index}" ${file.preparation.review_status==='confirmed'?'':'disabled'}>${label(proposalActivityTargets[item.field])} ${icon('arrow')}</button></p>`:'').join('')}</section>`:''}${items.length?documentCategoryMarkup(items,item=>{
      const conflicts=documentItemConflicts(item),blocked=conflicts.some(c=>c.open||c.decision?.decision==='adopt'&&!(c.items[c.decision.choice].ref.document_key===item.key&&c.items[c.decision.choice].file_id===file.id)&&!(c.rule==='document_duplicate'&&c.items[c.decision.choice].ref.record_id));
      const disabled=blocked||item.review_status!=='confirmed'||item.nature==='unclear',selection=selections.get(item.key);
      const targets=activity.records.filter(r=>r.category===item.category&&r.review_status!=='excluded'&&(r.fields.data_nature||'actual')===item.nature);
      return `<section class="document-use-item" data-document-key="${item.key}"><label class="inline-check"><input type="checkbox" aria-label="${esc(t('document_report.selected'))}: ${esc(item.title)}" data-document-select ${disabled?'disabled':''} ${selection?'checked':''}><strong>${esc(item.title)}</strong></label><p><span class="badge outline">${label(item.category)} · ${t('label.'+item.nature)}</span>${item.record_ids.length?` <span class="badge">${t('document_report.already')}</span>`:''} <button type="button" class="text-link" data-document-edit-description>${t('document_report.edit_description')}</button></p><blockquote class="source-quote">${esc(item.quote)}</blockquote><small>${esc(file.name)} · ${t('att.page_n',{n:item.page})}</small>${blocked?documentReviewLink():''}${item.review_status!=='confirmed'?`<p class="helper">${t('document_report.pending')}</p>`:''}${item.nature==='unclear'?`<p class="helper">${t('document_report.unclear')}</p>`:''}<div class="document-report-grid"><label>${t('document_report.choose')}<select data-document-target ${disabled?'disabled':''}><option value="new" ${item.record_ids.length?'disabled':''}>${t('document_report.new')} · ${label(item.category)}</option>${targets.map(r=>`<option value="${r.id}" ${selection?.record_id===r.id?'selected':''}>${esc(r.title)}</option>`).join('')}</select></label><label>${t('common.actions')}<select data-document-mode ${disabled||!selection?.record_id?'disabled':''}><option value="link">${t('document_report.link')}</option><option value="update" ${selection?.target==='update'?'selected':''}>${t('document_report.update')}</option></select></label></div></section>`;
    },'document-use-group'):`<p>${t('document_report.empty')}</p>`}<p class="helper">${t('document_report.report_note')}</p><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button type="button" class="btn" data-action="close-modal">${t('common.cancel')}</button><button type="button" class="btn primary" id="document-use-preview">${t('document_report.preview')}</button></div>`);
    modal.classList.add('document-use-dialog');
    modal.querySelectorAll('[data-document-key]').forEach(row=>{
      const item=items.find(i=>i.key===row.dataset.documentKey),target=row.querySelector('[data-document-target]'),mode=row.querySelector('[data-document-mode]'),box=row.querySelector('[data-document-select]');
      if(!selections.has(item.key)&&item.record_ids.length)target.value=item.record_ids[0];
      if(!selections.has(item.key)&&!item.record_ids.length){const chosen=documentItemConflicts(item).find(c=>c.rule==='document_duplicate'&&c.decision?.decision==='adopt'&&c.items[c.decision.choice].ref.record_id);if(chosen)target.value=chosen.items[chosen.decision.choice].ref.record_id;}
      const sync=()=>{mode.disabled=box.disabled||target.value==='new';if(box.checked)selections.set(item.key,{key:item.key,revision:item.revision,target:target.value==='new'?'new':mode.value,record_id:target.value==='new'?undefined:target.value});else selections.delete(item.key);};
      for(const el of [box,target,mode])el.onchange=sync;sync();
      row.querySelector('[data-document-edit-description]').onclick=()=>editDescription(row,item);
    });
    if(selectedKey){const row=modal.querySelector(`[data-document-key="${selectedKey}"]`);row?.scrollIntoView({block:'center'});selectedKey=null;}
    $('#document-use-preview').onclick=async event=>{
      if(!selections.size){$('#form-error').textContent=t('document_report.no_selection');return;}
      const button=event.currentTarget;setButtonBusy(button,true);
      try{const chosen=[...selections.values()],preview=await api(`/files/${file.id}/report-adopt`,'POST',{selections:chosen});showPreview(chosen,preview);}catch(error){if(button.isConnected)$('#form-error').textContent=error.message;}finally{if(button.isConnected)setButtonBusy(button,false);}
    };
  };
  const editDescription=(row,item)=>{
    if(modal.querySelector('.document-use-edit'))return;
    const keys=Object.keys(item.fields).filter(key=>!documentReportNumeric.has(key)&&!['currency','resource_unit','output_unit'].includes(key));
    const form=document.createElement('form');form.className='document-use-edit';
    form.innerHTML=`<p class="helper">${t('document_report.edit_description_help')}</p><label>${t('label.title')}<input data-use-edit-title maxlength="180" required value="${esc(item.title)}"></label>${keys.map(key=>`<label>${esc(documentReportFieldLabel(key))}<textarea data-use-edit-field="${key}" rows="3" maxlength="3000">${esc(item.fields[key])}</textarea></label>`).join('')}<p class="form-error" role="alert"></p><div class="actions"><button type="button" class="btn small" data-use-edit-cancel>${t('common.cancel')}</button><button type="submit" class="btn small primary">${t('common.save_changes')}</button></div>`;
    row.querySelector('[data-document-edit-description]').after(form);
    const controls=[...modal.querySelectorAll('[data-document-edit-description],#document-use-preview,[data-document-select],[data-document-target],[data-document-mode]')].map(el=>[el,el.disabled]);controls.forEach(([el])=>el.disabled=true);
    const restore=()=>controls.forEach(([el,disabled])=>el.disabled=disabled);
    form.querySelector('[data-use-edit-cancel]').onclick=()=>{restore();form.remove();};
    form.querySelector('textarea,input').focus();
    form.onsubmit=async event=>{
      event.preventDefault();let title=form.querySelector('[data-use-edit-title]').value.trim();const fields={...item.fields};
      form.querySelectorAll('[data-use-edit-field]').forEach(el=>fields[el.dataset.useEditField]=el.value.trim());
      for(const key of keys)if(title===item.title&&fields[key]!==item.fields[key]&&item.title===(label(item.category)+' · '+item.fields[key]).slice(0,180))title=(label(item.category)+' · '+fields[key]).slice(0,180);
      if(title===item.title&&JSON.stringify(fields)===JSON.stringify(item.fields)){restore();form.remove();return;}
      const payload=structuredClone(file.preparation.payload),draftItems=documentReportDraftItems(payload);
      draftItems[item.index]={...draftItems[item.index],title,fields};
      const submit=form.querySelector('[type=submit]');setButtonBusy(submit,true);form.querySelector('[data-use-edit-cancel]').disabled=true;
      try{
        const updated=await api(`/files/${file.id}/preparation`,'PATCH',{purpose:'document',revision:file.preparation.revision,review_status:file.preparation.review_status,payload:{...payload,report_items:draftItems,report_items_reviewed:true}});
        if(!form.isConnected)return;
        activity=updated;renderWorkspace();const nextFile=activity.files.find(f=>f.id===file.id),nextItems=activity.document_candidates.filter(i=>i.file_id===file.id);
        const nextSelections=[...selections.values()].map(selection=>{const previous=items.find(i=>i.key===selection.key),current=nextItems.find(i=>i.index===previous.index);return current?{...selection,key:current.key,revision:current.revision}:null;}).filter(Boolean);
        useDocumentData(nextFile,nextItems.find(i=>i.index===item.index)?.key,nextSelections);toast(t('document_report.description_saved'));
      }catch(error){if(form.isConnected){form.querySelector('.form-error').textContent=error.message;setButtonBusy(submit,false);form.querySelector('[data-use-edit-cancel]').disabled=false;}}
    };
  };
  const showPreview=(chosen,preview)=>{
    openModal(t('document_report.preview'),`<p class="helper">${t('document_report.step')}</p>${preview.previews.map(p=>`<section class="document-use-item"><h3>${esc(p.title)}</h3><p>${label(p.category)} · ${t('label.'+p.nature)}</p><p>${t('document_report.choose')}: ${esc(p.target_title)}</p><p class="helper">${documentScopeText(p.scope)}</p>${p.changes.length?`<dl class="info-grid">${p.changes.map(c=>`<div><dt>${esc(documentReportFieldLabel(c.field))}</dt><dd>${fmt(displayValue(c.field,c.before))} → <strong>${fmt(displayValue(c.field,c.after))}</strong></dd></div>`).join('')}</dl>`:`<p>${t('document_report.link')}</p>`}${p.replaced_sources?.length?`<h4>${t('document_report.replace_source')}</h4>${p.replaced_sources.map(s=>`<blockquote class="source-quote">${esc(s.quote)}</blockquote>`).join('')}`:''}<blockquote class="source-quote">${esc(p.quote)}</blockquote><small>${esc(p.file_name)} · ${t('att.page_n',{n:p.page})}</small></section>`).join('')}<p class="helper">${t('document_report.report_note')}</p><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button type="button" class="btn" id="document-use-back">${t('document_report.back')}</button><button type="button" class="btn primary" id="document-use-confirm">${t('document_report.confirm')}</button></div>`);
    modal.classList.add('document-use-dialog');$('#document-use-back').onclick=render;
    $('#document-use-confirm').onclick=async event=>{const button=event.currentTarget;setButtonBusy(button,true);try{
      const result=await api(`/files/${file.id}/report-adopt`,'POST',{selections:chosen,fingerprint:preview.fingerprint,confirmed:true});activity=result.activity;modal.close();renderWorkspace();toast(t('document_report.saved'));
      openModal(t('document_report.saved'),`<div class="actions">${result.record_ids.map(id=>`<button type="button" class="btn" data-work="detail" data-id="${id}">${esc(activity.records.find(r=>r.id===id)?.title)}</button>`).join('')}</div><div class="modal-actions"><a class="btn primary" href="#activity/${activity.id}/data" data-work="related-records">${t('document_report.open')} ${icon('arrow')}</a></div>`);
    }catch(error){if(button.isConnected)$('#form-error').textContent=error.message;}finally{if(button.isConnected)setButtonBusy(button,false);}};
  };
  render();
}
const documentReportBaseDetail=evidenceDetail;
evidenceDetail=function(file){documentReportBaseDetail(file);if(!file)return;modal.querySelector('.upload-usage')?.insertAdjacentHTML('beforebegin',documentReportUsage(file));};
const documentReportRecordDetail=detailDrawer;
detailDrawer=function(record){
  documentReportRecordDetail(record);if(!record?.source?.document_links?.length)return;
  const section=document.createElement('section');section.className='drawer-section';
  section.innerHTML=`<h3>${t('document_report.source')}</h3>${record.document_sources_stale?`<p class="upload-notice">${t('document_report.stale')}</p>`:''}${record.source.document_links.map((s,index)=>`<blockquote class="source-quote">${esc(s.quote)}</blockquote><p>${esc(s.file_name)} · ${t('att.page_n',{n:s.page})} · ${t('label.'+s.nature)}</p><button type="button" class="text-link" data-document-source="${s.file_id}">${t('proposal.source_link')} ${icon('arrow')}</button> <button type="button" class="text-link" data-document-remove="${record.id}" data-source-index="${index}">${t('document_report.remove_source')}</button>`).join('')}`;
  modal.querySelector('#modal-content').append(section);
};
async function removeDocumentSource(record,index){
  const source=record.source.document_links[index],body={file_id:source.file_id,key:source.key};
  const preview=await api(`/records/${record.id}/document-source-remove`,'POST',body);
  openModal(t('document_report.remove_source'),`<h3>${esc(record.title)}</h3><p>${t('document_report.remove_help')}</p><blockquote class="source-quote">${esc(source.quote)}</blockquote><p>${esc(source.file_name)} · ${t('att.page_n',{n:source.page})}</p><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button type="button" class="btn" data-action="close-modal">${t('common.cancel')}</button><button type="button" class="btn primary" id="document-remove-confirm">${t('common.confirm')}</button></div>`);
  $('#document-remove-confirm').onclick=async event=>{const button=event.currentTarget;setButtonBusy(button,true);try{activity=await api(`/records/${record.id}/document-source-remove`,'POST',{...body,confirmed:true,fingerprint:preview.fingerprint});renderWorkspace();detailDrawer(activity.records.find(r=>r.id===record.id));}catch(error){if(button.isConnected)$('#form-error').textContent=error.message;}finally{if(button.isConnected)setButtonBusy(button,false);}};
}
function editDocumentValue(button){
  const file=activity.files.find(f=>f.id===button.dataset.documentValueEdit),row=button.closest('.document-group-value');
  if(!file||!row||modal.querySelector('.document-inline-edit'))return;
  const payload=file.preparation?.payload||{},items=structuredClone(documentReportDraftItems(payload));
  const index=Number(button.dataset.itemIndex),key=button.dataset.valueField,item=items[index];
  if(!item||!documentReportFields[item.category]?.includes(key)||documentReportNumeric.has(key))return;
  const oldValue=item.fields[key],line=row.querySelector('p'),form=document.createElement('form');
  const buttons=[...modal.querySelectorAll('[data-document-value-edit]')];buttons.forEach(el=>el.disabled=true);
  form.className='document-inline-edit';
  form.innerHTML=`<div class="extracted-before"><strong>${t('document_report.before')}</strong><div>${esc(oldValue)}</div><strong>${t('proposal.quote')} · ${t('att.page_n',{n:item.page})}</strong><div>${esc(item.quote)}</div></div><label>${esc(documentReportFieldLabel(key))}<textarea rows="3" maxlength="10000" required aria-label="${esc(t('document_report.edit_value'))}"></textarea></label><p class="helper">${t('document_report.edit_help')}</p><p class="form-error" role="alert"></p><div class="actions"><button type="button" class="btn small" data-document-edit-cancel>${t('common.cancel')}</button><button type="submit" class="btn small primary">${t('common.save_changes')}</button></div>`;
  form.querySelector('textarea').value=oldValue;line.hidden=true;line.after(form);form.querySelector('textarea').focus();
  const cancel=()=>{form.remove();line.hidden=false;buttons.forEach(el=>el.disabled=false);button.focus();};
  form.querySelector('[data-document-edit-cancel]').onclick=cancel;
  form.onsubmit=async event=>{event.preventDefault();const value=form.querySelector('textarea').value.trim();if(value===oldValue){cancel();return;}
    const submit=form.querySelector('[type=submit]');setButtonBusy(submit,true);form.querySelector('.form-error').textContent='';form.querySelector('[data-document-edit-cancel]').disabled=true;
    try{
      item.fields[key]=value;
      if(item.title===(label(item.category)+' · '+oldValue).slice(0,180))item.title=(label(item.category)+' · '+value).slice(0,180);
      const updated=await api(`/files/${file.id}/preparation`,'PATCH',{purpose:'document',revision:file.preparation.revision,review_status:'pending_review',payload:{...payload,proposal_items:payload.proposal_items||[],report_items:items,report_items_reviewed:true}});
      if(activity?.id!==updated.id)return;
      activity=updated;renderWorkspace();evidenceDetail(activity.files.find(f=>f.id===file.id));toast(t('document_report.value_saved'));
      const group=modal.querySelector(`[data-document-category="${item.category}"] [data-document-field-group="${key}"]`);group?.scrollIntoView({block:'nearest'});
    }catch(error){if(form.isConnected)form.querySelector('.form-error').textContent=error.message;}
    finally{if(form.isConnected){setButtonBusy(submit,false);form.querySelector('[data-document-edit-cancel]').disabled=false;}}
  };
}
document.addEventListener('click',event=>{
  const edit=event.target.closest('[data-document-value-edit]');if(edit){event.preventDefault();editDocumentValue(edit);return;}
  const remove=event.target.closest('[data-document-remove]');
  if(remove){event.preventDefault();const record=activity.records.find(r=>r.id===remove.dataset.documentRemove);if(record)removeDocumentSource(record,Number(remove.dataset.sourceIndex)).catch(error=>toast(error.message));return;}
  const use=event.target.closest('[data-document-use]'),source=event.target.closest('[data-document-source]'),review=event.target.closest('[data-document-conflicts]');
  if(review){event.preventDefault();modal.close();reviewQueue='conflict';location.hash=`activity/${activity.id}/review`;renderWorkspace();return;}
  if(!use&&!source)return;event.preventDefault();const file=activity.files.find(f=>f.id===(use?use.dataset.documentUse:source.dataset.documentSource));if(!file)return;
  if(use)useDocumentData(file);else prepareDocumentFile(file);
});
