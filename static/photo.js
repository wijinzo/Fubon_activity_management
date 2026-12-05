'use strict';
processingLabels.photo_described='photo.processing';
const photoBasePrepare=prepareFile;
prepareFile=function(file){
  if(filePurpose(file)==='photo')return preparePhotoFile(file);
  return photoBasePrepare(file);
};
function preparePhotoFile(file,automatic=false){
  const p=file.preparation,data=p?.payload||{};
  openModal(t('photo.title'),`<div class="preparation-grid"><aside><h3>${esc(file.name)}</h3>${sourcePreview(file)}${originalFileAction(file)}<p class="helper">${t('photo.notice')}</p><button type="button" class="btn" id="photo-process">${t(data.text?'photo.regenerate':'photo.generate')}</button></aside><form id="photo-form"><div id="photo-status" role="status" aria-live="polite"></div><label for="photo-text">${t('photo.description')}</label><textarea id="photo-text" maxlength="50000" rows="12">${esc(data.text||'')}</textarea><p class="helper">${t('photo.review_help')}</p>${data.photo_extraction?.raw_visible_text?`<details class="photo-raw"><summary>${t('photo.raw_text')}</summary><p class="helper">${t('photo.raw_text_help')}</p><pre>${esc(data.photo_extraction.raw_visible_text)}</pre></details>`:''}<label for="photo-location">${t('imp.prep.source_location')}</label><input id="photo-location" maxlength="300" value="${esc(data.location||'')}"><p id="form-error" class="form-error" role="alert"></p><div class="modal-actions"><button type="button" class="btn" data-impact="prep-close">${t('common.cancel')}</button><button class="btn" type="submit">${t('photo.save')}</button><button class="btn primary" type="submit" data-photo-confirm>${t('photo.confirm')}</button></div></form></div>`);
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
