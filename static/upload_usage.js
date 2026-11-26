'use strict';
// Show actual source/citation relationships separately from possible downstream uses.
function uploadUsageSection(file){
  const p=file.preparation,purpose=filePurpose(file);
  const related=activity.records.filter(r=>r.source.file_id===file.id||r.evidence_ids.includes(file.id)||(r.citations||[]).some(c=>c.file_id===file.id));
  const hasText=!!p?.payload?.text?.trim();
  const planning=!!p?.payload?.proposal_items;
  const destinations=purpose==='attendance'?['participant_count','participant_group','organization_name','activity_date']:
    ['photo','audio','survey','evidence'].includes(purpose)?['evaluation_notes','evidence_reference']:[];
  const target=purpose==='attendance'?'outputs':'impact';
  const usage=related.map(r=>{
    const cited=(r.citations||[]).some(c=>c.file_id===file.id),imported=r.source.file_id===file.id;
    const keys=cited?['evaluation_notes','evidence_reference']:imported?Object.keys(r.fields).filter(k=>r.fields[k]!==null&&r.fields[k]!==''):[];
    return `<div class="evidence-record"><strong>${esc(r.title)}</strong>${badge(r.review_status)}<p class="helper">${t(cited?'upload_use.cited':imported?'upload_use.imported':'upload_use.linked')}</p><div class="actions">${keys.length?keys.map(key=>`<button type="button" class="btn small" data-upload-use="record" data-id="${r.id}" data-field="${key}">${esc(label(r.category))} / ${esc(label(key))}</button>`).join(''):`<button type="button" class="btn small" data-upload-use="record" data-id="${r.id}">${t('upload_use.open_record')}</button>`}</div></div>`;
  }).join('');
  return `<section class="drawer-section upload-usage"><h3>${t('upload_use.title')}</h3>${planning?`<p class="audio-next-note">${t('proposal.planned_help')}</p>`:''}${p?`<p>${t('upload_use.stored')} <button type="button" class="text-link" data-impact="prepare" data-id="${file.id}">${t(purpose==='attendance'?'att.title':purpose==='photo'?'photo.description':purpose==='audio'?'audio.transcript':planning?'proposal.title':'imp.detail.preparation')}</button> ${badge(p.review_status)}</p>${hasText?`${planning?`<details><summary>${t('proposal.text_preview')}</summary>`:''}<blockquote class="source-quote">${esc(p.payload.text.slice(0,400))}${p.payload.text.length>400?'…':''}</blockquote>${planning?'</details>':''}`:''}`:''}${planning?proposalFieldLinks(file):''}${destinations.length?`<p class="helper">${t('upload_use.possible')}</p><div class="actions">${destinations.map(key=>`<button type="button" class="btn small" data-upload-use="destination" data-target="${target}">${esc(label(target))} / ${esc(label(key))}</button>`).join('')}</div><p class="helper">${t(p?.review_status==='confirmed'?'upload_use.ready':'upload_use.pending')}</p>`:`<p class="helper">${t('upload_use.mapping')}</p>`}<h4>${t('upload_use.actual')}</h4>${Object.entries(activity.field_sources||{}).filter(([key,source])=>source.file_id===file.id&&activity[key]===source.value).map(([key,source])=>`<div class="evidence-record"><strong>${t('ws.activity_information')} / ${esc(label(key))}</strong><p>${esc(source.value)}</p>${proposalActivitySourceLink(key)}</div>`).join('')}${usage||Object.entries(activity.field_sources||{}).some(([key,source])=>source.file_id===file.id&&activity[key]===source.value)?usage:`<p class="muted">${t('upload_use.unused')}</p>`}</section>`;
}
const uploadBaseDetail=evidenceDetail;
evidenceDetail=function(file){
  uploadBaseDetail(file);if(!file)return;
  const anchor=modal.querySelector('.drawer-actions');
  if(anchor)anchor.insertAdjacentHTML('afterend',uploadUsageSection(file));
};
document.addEventListener('click',async event=>{
  const button=event.target.closest('[data-upload-use]');if(!button)return;
  event.preventDefault();
  if(button.dataset.uploadUse==='destination'){
    modal.close();location.hash=`#activity/${activity.id}/${button.dataset.target==='impact'?'impact':'data/outputs'}`;return;
  }
  const record=activity.records.find(r=>r.id===button.dataset.id);if(!record)return;
  if(record.category==='impact'){modal.close();await openImpact(record);return;}
  detailDrawer(record);
  const field=button.dataset.field;
  const item=[...modal.querySelectorAll('.info-grid>div')].find(el=>el.querySelector('dt')?.textContent===label(field||''));
  if(item){item.style.background='var(--accent-light)';item.style.borderLeft='3px solid var(--accent)';item.scrollIntoView({block:'center'});}
});
