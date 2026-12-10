'use strict';
processingLabels.photo_described='photo.processing';
const photoBasePrepare=prepareFile;
prepareFile=function(file){
  if(filePurpose(file)==='photo')return preparePhotoFile(file);
  return photoBasePrepare(file);
};
// People visible in the photo come back as structured data (photo_extraction.people) and are shown as a system hint,
// never written into the description. Keys are written out for the catalog check.
const PHOTO_PEOPLE_REASONS={cut_off:'photo.people.reason.cut_off',occluded:'photo.people.reason.occluded',crowd:'photo.people.reason.crowd',
  staff_included:'photo.people.reason.staff_included',unclear:'photo.people.reason.unclear'};
// Whether the note text around the photo was used. Keys are written out for the catalog check.
const PHOTO_CONTEXT={matches:'photo.context.matches',partly:'photo.context.partly',unrelated:'photo.context.unrelated'};
function photoContextNote(file){
  const info=file?.preparation?.payload?.photo_extraction;const key=PHOTO_CONTEXT[info?.context_match];if(!key)return '';
  return `<details class="photo-context ${info.context_match}"><summary>${t(key)}</summary><pre>${esc(info.context||'')}</pre></details>`;
}
function photoPeopleAdopted(file){return activity.records.find(r=>r.source?.kind==='photo_count'&&r.source.file_id===file.id&&r.review_status!=='excluded');}
// A labelled field: 照片人數 [18]. Clicking the number adopts it as a pending Outputs record; the hint below says how far to trust it.
function photoPeopleHint(file){
  const people=file?.preparation?.payload?.photo_extraction?.people;if(!people)return '';
  const reasons=people.reasons.map(r=>t(PHOTO_PEOPLE_REASONS[r])).filter(Boolean);
  const partial=!people.whole_group_visible||reasons.length,known=people.visible_count!==null,adopted=photoPeopleAdopted(file);
  // Older results have no `missing`; they count as a small gap.
  const large=people.missing==='many';
  const value=known?`${people.reasons.includes('crowd')?t('photo.people.about'):''}${people.visible_count}`:'—';
  const box=`<span class="photo-people-value static">${esc(value)}</span>`;
  const adopt=known&&!adopted?`<button type="button" class="btn small" data-photo-adopt="${file.id}" title="${esc(t('photo.people.adopt_title'))}">${t('photo.people.adopt_button')}</button>`:'';
  const hint=!known?t('photo.people.none'):adopted?`${t('photo.people.adopted')} <button type="button" class="text-link" data-work="detail" data-id="${adopted.id}">${t('photo.people.view_record')}</button>`
    :partial?t(large?'photo.people.partial_large':'photo.people.partial',{reasons:reasons.join('、')||t('photo.people.reason.cut_off')}):t('photo.people.click_to_adopt');
  const state=!known?'unknown':adopted?'adopted':partial?(large?'partial large':'partial'):'complete';
  return `${photoContextNote(file)}<div class="photo-people ${state}"><div class="photo-people-field"><span class="photo-people-label">${t('photo.people.label')}</span>${box}<span class="photo-people-unit">${t('photo.people.unit')}</span>${adopt}</div><p class="photo-people-hint">${hint}</p></div>`;
}
// Other participant counts already in this activity (sign-in sheets, tables, questionnaires), so adopting a photo's
// count says plainly when it may double count.
function photoOtherCounts(file){
  const counts=activity.records.filter(r=>r.category==='outputs'&&r.review_status!=='excluded'&&typeof r.fields.participant_count==='number'&&r.source?.file_id!==file.id);
  if(!counts.length)return '';
  const list=counts.slice(0,6).map(r=>`${r.title}：${r.fields.participant_count}`).join('、')+(counts.length>6?'…':'');
  return t('photo.people.other_counts',{list});
}
document.addEventListener('click',async e=>{
  const button=e.target.closest('[data-photo-adopt]');if(!button||button.disabled)return;
  e.preventDefault();e.stopImmediatePropagation();
  const file=activity.files.find(f=>f.id===button.dataset.photoAdopt),people=file?.preparation?.payload?.photo_extraction?.people;
  if(!people||people.visible_count===null||photoPeopleAdopted(file))return;
  const partial=!people.whole_group_visible||people.reasons.length;
  if(!(await askConfirm(t(partial?'photo.people.confirm_partial':'photo.people.confirm',{n:people.visible_count})+photoOtherCounts(file),{ok:t('photo.people.adopt_ok',{n:people.visible_count})})))return;
  setButtonBusy(button,true);
  try{
    activity=await api(`/activities/${activity.id}/records`,'POST',{category:'outputs',title:t('photo.people.record_title',{name:file.name}).slice(0,180),
      fields:{participant_count:people.visible_count,notes:t(partial?'photo.people.record_note_partial':'photo.people.record_note')},
      source:{kind:'photo_count',file_id:file.id,file_name:file.name,label:file.name,approx:!!partial,people}});
    renderWorkspace();const fresh=activity.files.find(f=>f.id===file.id);
    if(modal.open&&$('#photo-form'))preparePhotoFile(fresh);else if(modal.open)evidenceDetail(fresh);
    toast(t('photo.people.adopted_toast',{n:people.visible_count}));
  }catch(error){toast(error.message);setButtonBusy(button,false);}
},true);
function preparePhotoFile(file,automatic=false){
  const p=file.preparation,data=p?.payload||{};
  openModal(t('photo.title'),`<div class="preparation-grid"><aside><h3>${esc(file.name)}</h3>${sourcePreview(file)}${originalFileAction(file)}<p class="helper">${t('photo.notice')}</p>${photoPeopleHint(file)}<button type="button" class="btn" id="photo-process">${t(data.text?'photo.regenerate':'photo.generate')}</button></aside><form id="photo-form"><div id="photo-status" role="status" aria-live="polite"></div><label for="photo-text">${t('photo.description')}</label><textarea id="photo-text" maxlength="50000" rows="12">${esc(data.text||'')}</textarea><p class="helper">${t('photo.review_help')}</p>${data.photo_extraction?.raw_visible_text?`<details class="photo-raw"><summary>${t('photo.raw_text')}</summary><p class="helper">${t('photo.raw_text_help')}</p><pre>${esc(data.photo_extraction.raw_visible_text)}</pre></details>`:''}<label for="photo-location">${t('imp.prep.source_location')}</label><input id="photo-location" maxlength="300" value="${esc(data.location||'')}"><p id="form-error" class="form-error" role="alert"></p><div class="modal-actions"><button type="button" class="btn" data-impact="prep-close">${t('common.cancel')}</button><button class="btn" type="submit">${t('photo.save')}</button><button class="btn primary" type="submit" data-photo-confirm>${t('photo.confirm')}</button></div></form></div>`);
  modal.classList.add('preparation-dialog');preparationDirty=false;
  const form=$('#photo-form'),button=$('#photo-process'),status=$('#photo-status');
  form.oninput=()=>preparationDirty=true;
  const run=async()=>{
    if((data.text||preparationDirty)&&!confirm(t('photo.overwrite')))return;
    const controls=[...form.querySelectorAll('input,textarea,button')].map(el=>[el,el.disabled]);
    controls.forEach(([el])=>el.disabled=true);setButtonBusy(button,true);form.setAttribute('aria-busy','true');
    status.innerHTML=`<div class="audio-next-note"><strong>${t('photo.working')}</strong><progress style="width:100%" aria-label="${t('photo.working')}"></progress></div>`;
    try{
      const result=await api(`/files/${file.id}/process`,'POST',{revision:p?.revision||0,consent:true,overwrite:true});
      if(!result.available){status.textContent=result.message;status.setAttribute('role','alert');return;}
      activity=result.activity;renderWorkspace();
      if(modal.open&&modal.contains(form)){preparePhotoFile(activity.files.find(f=>f.id===file.id));$('#photo-status').textContent=result.message;}
      else toast(result.message);
    }catch(error){status.textContent=error.message;status.setAttribute('role','alert');}
    finally{if(form.isConnected){form.setAttribute('aria-busy','false');controls.forEach(([el,disabled])=>el.disabled=disabled);setButtonBusy(button,false);}}
  };
  button.onclick=run;
  form.onsubmit=async e=>{
    e.preventDefault();const confirmed=e.submitter?.hasAttribute('data-photo-confirm');
    await formSubmit(form,async()=>{
      activity=await api(`/files/${file.id}/preparation`,'PATCH',{purpose:'photo',revision:p?.revision||0,
        review_status:confirmed?'confirmed':'pending_review',payload:{text:$('#photo-text').value,location:$('#photo-location').value,attendance_rows:[],survey_rows:[]}});
      preparationDirty=false;modal.close();renderWorkspace();toast(t(confirmed?'photo.confirmed':'photo.saved'));
    });
  };
  mountFilePurpose(file,'photo');
  if(automatic)run();
}
const photoBaseDetail=evidenceDetail;
evidenceDetail=function(file){
  photoBaseDetail(file);
  const hint=filePurpose(file)==='photo'?photoPeopleHint(file):'';
  if(hint)modal.querySelector('.drawer-actions')?.insertAdjacentHTML('afterend',`<section class="drawer-section">${hint}</section>`);
};
