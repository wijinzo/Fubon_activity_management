'use strict';
// Audio transcription in Evidence preparation. Loaded after impact.js; replaces its editor for audio files only.
// The transcript comes from Groq Whisper via POST /api/files/{id}/process and always needs human review.
// Holds a catalog key; impact.js resolves processingLabels with t() at render time.
processingLabels.transcribed='audio.processing.transcribed';
(()=>{
  const style=document.createElement('style');
  style.textContent=`.transcript-rows{display:flex;flex-direction:column;gap:8px;max-height:58vh;overflow-y:auto;padding-right:6px}
.transcript-row{display:grid;grid-template-columns:118px minmax(0,1fr) 40px;gap:8px;align-items:start;padding:6px;border-radius:6px}
.transcript-row.playing{background:var(--accent-light)}.transcript-row textarea{min-height:52px!important;line-height:1.6}
.transcript-row .btn{min-height:32px;font-variant-numeric:tabular-nums;white-space:nowrap}
.transcript-meta{font-size:13px;color:var(--muted);overflow-wrap:anywhere}
@media(max-width:700px){.transcript-row{grid-template-columns:1fr 40px}.transcript-row textarea{grid-column:1/-1;grid-row:2}}`;
  document.head.appendChild(style);
})();
const audioPurposeFile=file=>file&&(file.preparation?file.preparation.purpose==='audio':/\.(mp3|wav|m4a)$/i.test(file.name)&&!filePurpose(file));
const audioClock=s=>{s=Math.floor(Number(s)||0);const h=Math.floor(s/3600),m=Math.floor(s%3600/60),sec=s%60;return `${h?h+':':''}${String(m).padStart(2,'0')}:${String(sec).padStart(2,'0')}`;};
function transcriptRow(segment){
  return `<div class="transcript-row" data-segment data-start="${segment.start}" data-end="${segment.end}"><button type="button" class="btn small" data-audio="seek" aria-label="${esc(t('audio.play_from',{time:audioClock(segment.start)}))}">${audioClock(segment.start)}–${audioClock(segment.end)}</button><textarea data-segment-text maxlength="2000" aria-label="${esc(t('audio.segment_aria',{start:audioClock(segment.start),end:audioClock(segment.end)}))}">${esc(segment.text)}</textarea><button type="button" class="btn small" data-audio="remove" aria-label="${esc(t('audio.remove_segment'))}">${icon('trash')}</button></div>`;
}
function transcriptProvenance(info){
  if(!info)return '';
  return `<p class="transcript-meta">${esc(t('audio.provenance',{service:info.service,model:info.model,time:fmtDateTime(info.processed_at),n:info.segment_count,duration:audioClock(info.duration),elapsed:info.elapsed_seconds}))}${info.simplified_hint_count?`${uiLang==='en'?' · ':'・'}<span class="warning-text">${esc(t('audio.simplified_hint',{n:info.simplified_hint_count}))}</span>`:''}</p><details class="transcript-meta"><summary>${t('audio.request_details')}</summary>${esc(t('audio.request_line',{language:info.language,format:info.response_format,temperature:info.temperature}))}<br>${esc(t('audio.vocabulary_prompt',{prompt:info.prompt}))}</details>`;
}
const basePrepareFile=prepareFile;
prepareFile=function(file){
  if(!audioPurposeFile(file))return basePrepareFile(file);
  const p=file.preparation,data=p?.payload||{text:'',location:''},segments=data.transcript_segments||[];
  openModal(t('audio.prepare_evidence'),`<div class="preparation-grid"><aside><h3>${esc(file.name)}</h3><audio id="transcript-audio" controls preload="metadata" src="/api/files/${file.id}/content" aria-label="${esc(file.name)}"></audio><a class="btn" href="/api/files/${file.id}" target="_blank" rel="noopener">${t('common.download_original')}</a><label for="transcript-terms">${t('audio.vocabulary_hints')}</label><input id="transcript-terms" maxlength="800" placeholder="${esc(t('audio.vocabulary_placeholder'))}"><p class="helper">${t('audio.vocabulary_helper')}</p><button class="btn primary" type="button" data-audio="transcribe" data-id="${file.id}">${t('audio.transcribe')}</button><p id="process-message" class="helper" role="status"></p><p class="helper">${t('audio.groq_notice')}</p>${transcriptProvenance(data.transcription)}</aside><form id="preparation-form"><label for="prep-purpose">${t('audio.file_purpose')}</label><select id="prep-purpose">${purposeOptions('audio')}</select>${segments.length?`<h3>${t('audio.transcript_segments')}</h3><p class="helper">${t('audio.segments_helper')}</p><div class="transcript-rows" id="transcript-rows">${segments.map(transcriptRow).join('')}</div>`:`<label for="prep-text">${t('audio.transcript')}</label><textarea id="prep-text" maxlength="50000" rows="9">${esc(data.text)}</textarea><p class="helper">${t('audio.no_transcript')}</p>`}<label for="prep-location">${t('audio.source_location')}</label><input id="prep-location" maxlength="300" value="${esc(data.location)}" placeholder="${esc(t('audio.location_placeholder'))}"><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button type="button" class="btn" data-impact="prep-close">${t('common.cancel')}</button><button type="submit" class="btn">${t('audio.save_for_review')}</button><button type="submit" class="btn primary" data-prep-confirm>${t('audio.save_and_confirm')}</button></div></form></div>`);
  modal.classList.add('preparation-dialog');preparationDirty=false;
  const player=$('#transcript-audio');
  player.addEventListener('timeupdate',()=>{const time=player.currentTime;for(const row of modal.querySelectorAll('[data-segment]'))row.classList.toggle('playing',time>=Number(row.dataset.start)&&time<Number(row.dataset.end));});
  $('#prep-purpose').onchange=e=>{
    if(!confirm(t('audio.confirm_purpose_change'))){e.target.value='audio';return;}
    const empty={text:'',location:'',attendance_rows:[],survey_rows:[]};
    basePrepareFile({...file,preparation:{...(p||{revision:0}),purpose:e.target.value,payload:empty}});preparationDirty=true;
  };
  $('#preparation-form').oninput=()=>{preparationDirty=true;};
  $('#preparation-form').onsubmit=async e=>{
    e.preventDefault();const status=e.submitter?.hasAttribute('data-prep-confirm')?'confirmed':'pending_review';
    const rows=[...modal.querySelectorAll('[data-segment]')].map(row=>({start:Number(row.dataset.start),end:Number(row.dataset.end),text:row.querySelector('[data-segment-text]').value}));
    const payload={text:rows.length?'':$('#prep-text')?.value||'',location:$('#prep-location').value,attendance_rows:[],survey_rows:[],transcript_segments:rows};
    if(status==='confirmed'&&!confirm(t('audio.confirm_listened')))return;
    await formSubmit(e.target,async()=>{activity=await api(`/files/${file.id}/preparation`,'PATCH',{purpose:'audio',payload,revision:p?.revision||0,review_status:status});preparationDirty=false;modal.close();renderWorkspace();toast(status==='confirmed'?t('audio.transcript_confirmed'):t('audio.transcript_saved'));if(status==='confirmed')extractClues(file.id,true);});
  };
};
document.addEventListener('click',async e=>{
  const button=e.target.closest('[data-audio]');if(!button||button.disabled)return;
  e.preventDefault();
  const action=button.dataset.audio;
  if(action==='seek'){const player=$('#transcript-audio'),row=button.closest('[data-segment]');player.currentTime=Number(row.dataset.start);player.play().catch(()=>{});return;}
  if(action==='remove'){button.closest('[data-segment]').remove();preparationDirty=true;return;}
  if(action!=='transcribe')return;
  const file=activity.files.find(f=>f.id===button.dataset.id),p=file?.preparation,data=p?.payload||{};
  const hasContent=preparationDirty||data.text||data.transcript_segments?.length;
  if(hasContent&&!confirm(t('audio.confirm_retranscribe')))return;
  const message=$('#process-message');setButtonBusy(button,true);message.textContent=t('audio.transcribing');
  try{
    const result=await api(`/files/${file.id}/process`,'POST',{revision:p?.revision||0,overwrite:true,terms:$('#transcript-terms').value});
    if(!result.available){message.textContent=result.message;setButtonBusy(button,false);return;}
    activity=result.activity;preparationDirty=false;renderWorkspace();
    prepareFile(activity.files.find(f=>f.id===file.id));$('#process-message').textContent=result.message;toast(t('audio.transcript_saved'));
  }catch(error){message.textContent=error.message;if(button.isConnected)setButtonBusy(button,false);}
},true);
const baseEvidenceDetailAudio=evidenceDetail;
evidenceDetail=function(file){
  baseEvidenceDetailAudio(file);
  if(!audioPurposeFile(file))return;
  const info=file.preparation?.payload?.transcription,segments=file.preparation?.payload?.transcript_segments||[];
  const note=modal.querySelector('.drawer-section [data-note="extraction"]');
  if(note)note.outerHTML=`${segments.length?`<p>${esc(t('audio.segments_summary',{n:segments.length,duration:audioClock(segments[segments.length-1].end)}))}</p>`:''}${transcriptProvenance(info)||`<p class="helper">${t('audio.not_configured')}</p>`}`;
  const prepare=modal.querySelector('[data-impact="prepare"]');if(prepare)prepare.textContent=segments.length?t('audio.review_transcript'):t('audio.transcribe_or_add');
};
