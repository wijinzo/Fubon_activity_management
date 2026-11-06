'use strict';
// Audio transcription in Evidence preparation. Loaded after impact.js; replaces its editor for audio files only.
// The transcript comes from Groq Whisper via POST /api/files/{id}/process and always needs human review.
processingLabels.transcribed='Transcribed automatically · review needed';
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
  return `<div class="transcript-row" data-segment data-start="${segment.start}" data-end="${segment.end}"><button type="button" class="btn small" data-audio="seek" aria-label="Play from ${audioClock(segment.start)}">${audioClock(segment.start)}–${audioClock(segment.end)}</button><textarea data-segment-text maxlength="2000" aria-label="Transcript ${audioClock(segment.start)} to ${audioClock(segment.end)}">${esc(segment.text)}</textarea><button type="button" class="btn small" data-audio="remove" aria-label="Remove segment">${icon('trash')}</button></div>`;
}
function transcriptProvenance(t){
  if(!t)return '';
  return `<p class="transcript-meta">Automatic transcript: ${esc(t.service)} ${esc(t.model)} · ${esc(new Date(t.processed_at).toLocaleString('en-GB'))} · ${t.segment_count} segments · ${audioClock(t.duration)} · ${t.elapsed_seconds} s${t.simplified_hint_count?` · <span class="warning-text">${t.simplified_hint_count} Simplified characters — check them</span>`:''}</p><details class="transcript-meta"><summary>Request details</summary>Language ${esc(t.language)} · ${esc(t.response_format)} · temperature ${esc(t.temperature)}<br>Vocabulary prompt: ${esc(t.prompt)}</details>`;
}
const basePrepareFile=prepareFile;
prepareFile=function(file){
  if(!audioPurposeFile(file))return basePrepareFile(file);
  const p=file.preparation,data=p?.payload||{text:'',location:''},segments=data.transcript_segments||[];
  openModal('Prepare evidence',`<div class="preparation-grid"><aside><h3>${esc(file.name)}</h3><audio id="transcript-audio" controls preload="metadata" src="/api/files/${file.id}/content" aria-label="${esc(file.name)}"></audio><a class="btn" href="/api/files/${file.id}" target="_blank" rel="noopener">Download original</a><label for="transcript-terms">Vocabulary hints (optional)</label><input id="transcript-terms" maxlength="800" placeholder="Names or terms, separated by 、 or commas"><p class="helper">The activity name, project and names found in this activity's records are added automatically. They guide spelling only.</p><button class="btn primary" type="button" data-audio="transcribe" data-id="${file.id}">Transcribe</button><p id="process-message" class="helper" role="status"></p><p class="helper">Sends this recording to Groq (Whisper). The result is saved for review and must be checked by a person; it is never confirmed automatically.</p>${transcriptProvenance(data.transcription)}</aside><form id="preparation-form"><label for="prep-purpose">File purpose</label><select id="prep-purpose">${purposeOptions('audio')}</select>${segments.length?`<h3>Transcript segments</h3><p class="helper">Click a time to play from there. Each segment becomes a citable Impact source after confirmation.</p><div class="transcript-rows" id="transcript-rows">${segments.map(transcriptRow).join('')}</div>`:`<label for="prep-text">Transcript</label><textarea id="prep-text" maxlength="50000" rows="9">${esc(data.text)}</textarea><p class="helper">No automatic transcript yet. Use Transcribe or type the transcript.</p>`}<label for="prep-location">Source location</label><input id="prep-location" maxlength="300" value="${esc(data.location)}" placeholder="Recording context, e.g. staff meeting"><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button type="button" class="btn" data-impact="prep-close">Cancel</button><button type="submit" class="btn">Save for review</button><button type="submit" class="btn primary" data-prep-confirm>Save and confirm source</button></div></form></div>`);
  modal.classList.add('preparation-dialog');preparationDirty=false;
  const player=$('#transcript-audio');
  player.addEventListener('timeupdate',()=>{const t=player.currentTime;for(const row of modal.querySelectorAll('[data-segment]'))row.classList.toggle('playing',t>=Number(row.dataset.start)&&t<Number(row.dataset.end));});
  $('#prep-purpose').onchange=e=>{
    if(!confirm('Changing purpose clears unsaved prepared fields. Continue?')){e.target.value='audio';return;}
    const empty={text:'',location:'',attendance_rows:[],survey_rows:[]};
    basePrepareFile({...file,preparation:{...(p||{revision:0}),purpose:e.target.value,payload:empty}});preparationDirty=true;
  };
  $('#preparation-form').oninput=()=>{preparationDirty=true;};
  $('#preparation-form').onsubmit=async e=>{
    e.preventDefault();const status=e.submitter?.hasAttribute('data-prep-confirm')?'confirmed':'pending_review';
    const rows=[...modal.querySelectorAll('[data-segment]')].map(row=>({start:Number(row.dataset.start),end:Number(row.dataset.end),text:row.querySelector('[data-segment-text]').value}));
    const payload={text:rows.length?'':$('#prep-text')?.value||'',location:$('#prep-location').value,attendance_rows:[],survey_rows:[],transcript_segments:rows};
    if(status==='confirmed'&&!confirm('Confirm that you have listened to the recording and checked the transcript?'))return;
    await formSubmit(e.target,async()=>{activity=await api(`/files/${file.id}/preparation`,'PATCH',{purpose:'audio',payload,revision:p?.revision||0,review_status:status});preparationDirty=false;modal.close();renderWorkspace();toast(status==='confirmed'?'Transcript confirmed as a source.':'Transcript saved for review.');});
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
  if(hasContent&&!confirm('Transcribing replaces the current transcript, including unsaved edits and confirmed text. Impact drafts citing the old transcript will need review. Continue?'))return;
  const message=$('#process-message');setButtonBusy(button,true);message.textContent='Transcribing… this can take up to a minute.';
  try{
    const result=await api(`/files/${file.id}/process`,'POST',{revision:p?.revision||0,overwrite:true,terms:$('#transcript-terms').value});
    if(!result.available){message.textContent=result.message;setButtonBusy(button,false);return;}
    activity=result.activity;preparationDirty=false;renderWorkspace();
    prepareFile(activity.files.find(f=>f.id===file.id));$('#process-message').textContent=result.message;toast('Transcript saved for review.');
  }catch(error){message.textContent=error.message;if(button.isConnected)setButtonBusy(button,false);}
},true);
const baseEvidenceDetailAudio=evidenceDetail;
evidenceDetail=function(file){
  baseEvidenceDetailAudio(file);
  if(!audioPurposeFile(file))return;
  const t=file.preparation?.payload?.transcription,segments=file.preparation?.payload?.transcript_segments||[];
  const note=[...modal.querySelectorAll('.drawer-section .helper')].find(n=>n.textContent.startsWith('OCR, transcription'));
  if(note)note.outerHTML=`${segments.length?`<p>${segments.length} transcript segments · ${audioClock(segments[segments.length-1].end)}</p>`:''}${transcriptProvenance(t)||'<p class="helper">Automatic transcription (Groq Whisper) is available when configured. Results always need human review.</p>'}`;
  const prepare=modal.querySelector('[data-impact="prepare"]');if(prepare)prepare.textContent=segments.length?'Review transcript':'Transcribe / add transcript';
};
