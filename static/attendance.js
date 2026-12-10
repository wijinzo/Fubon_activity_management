'use strict';
processingLabels.attendance_recognized='att.recognized';
// Local sign-in judging: the page image never leaves the browser and nothing is read as text. Grid lines are found
// from long dark runs, then each sign-in cell is judged by how much ink it holds. Unsure cells stay 「待確認」.
const ATT_LOCAL={max:1600,blank:.006,present:.02};
function attGray(img,angle=0){
  const scale=Math.min(1,ATT_LOCAL.max/Math.max(img.naturalWidth,img.naturalHeight));
  const w=Math.max(1,Math.round(img.naturalWidth*scale)),h=Math.max(1,Math.round(img.naturalHeight*scale));
  const canvas=document.createElement('canvas');canvas.width=w;canvas.height=h;
  const ctx=canvas.getContext('2d',{willReadFrequently:true});ctx.fillStyle='#fff';ctx.fillRect(0,0,w,h);
  if(angle){ctx.translate(w/2,h/2);ctx.rotate(-angle*Math.PI/180);ctx.translate(-w/2,-h/2);}
  ctx.drawImage(img,0,0,w,h);
  const data=ctx.getImageData(0,0,w,h).data,gray=new Uint8Array(w*h);
  for(let i=0;i<w*h;i++)gray[i]=(data[i*4]*299+data[i*4+1]*587+data[i*4+2]*114)/1000;
  return {gray,w,h,canvas};
}
function attDark(gray){
  // Otsu threshold, capped so light paper texture and shadows are not taken for ink.
  const hist=new Array(256).fill(0);for(const v of gray)hist[v]++;
  let sum=0;for(let i=0;i<256;i++)sum+=i*hist[i];
  let sumB=0,weightB=0,best=0,threshold=128;
  for(let i=0;i<256;i++){weightB+=hist[i];if(!weightB)continue;const weightF=gray.length-weightB;if(!weightF)break;
    sumB+=i*hist[i];const between=weightB*weightF*(sumB/weightB-(sum-sumB)/weightF)**2;if(between>best){best=between;threshold=i;}}
  threshold=Math.min(threshold,170);
  const dark=new Uint8Array(gray.length);for(let i=0;i<gray.length;i++)dark[i]=gray[i]<=threshold?1:0;
  return dark;
}
function attSkew(dark,w,h){
  // Angle (degrees) whose row projection is sharpest: printed table lines line up when the page is level.
  const points=[];for(let y=0;y<h;y+=2)for(let x=0;x<w;x+=2)if(dark[y*w+x])points.push(x,y);
  if(points.length<200)return 0;
  let bestAngle=0,bestScore=-1;
  for(let a=-4;a<=4.001;a+=.25){
    const tan=Math.tan(a*Math.PI/180),bins=new Float64Array(h+w);let score=0;
    for(let i=0;i<points.length;i+=2){const b=Math.round(points[i+1]-points[i]*tan+w*.08);if(b>=0&&b<bins.length)bins[b]++;}
    for(const v of bins)score+=v*v;
    if(score>bestScore){bestScore=score;bestAngle=a;}
  }
  return bestAngle;
}
function attLines(dark,w,h,horizontal){
  // Positions of long straight dark runs (gaps up to 2px), thin enough to be a ruled line rather than text.
  const length=horizontal?w:h,count=horizontal?h:w,min=Math.max(40,length*.2),hits=[];
  for(let p=0;p<count;p++){
    let run=0,gap=0,best=0,start=0,bestStart=0;
    for(let q=0;q<length;q++){
      const on=horizontal?dark[p*w+q]:dark[q*w+p];
      if(on){if(!run)start=q;run+=gap+1;gap=0;if(run>best){best=run;bestStart=start;}}
      else if(run&&++gap>2){run=0;gap=0;}
    }
    if(best>=min)hits.push({p,start:bestStart,end:bestStart+best});
  }
  const lines=[],thick=Math.max(6,length*.006);
  for(let i=0;i<hits.length;){
    let j=i;while(j+1<hits.length&&hits[j+1].p-hits[j].p<=2)j++;
    const group=hits.slice(i,j+1);
    if(group[group.length-1].p-group[0].p+1<=thick)
      lines.push({pos:(group[0].p+group[group.length-1].p)/2,start:Math.min(...group.map(g=>g.start)),end:Math.max(...group.map(g=>g.end))});
    i=j+1;
  }
  return lines;
}
function attGrid(dark,w,h){
  const cols=attLines(dark,w,h,false),rowsAll=attLines(dark,w,h,true);
  if(cols.length<2||rowsAll.length<2)return null;
  const left=cols[0].pos,right=cols[cols.length-1].pos;
  // Keep ruled rows that span most of the table; drop lines outside it (titles, footers).
  const rows=rowsAll.filter(r=>Math.min(r.end,right)-Math.max(r.start,left)>=(right-left)*.6).map(r=>r.pos);
  const xs=cols.map(c=>c.pos).filter((x,i,a)=>!i||x-a[i-1]>=10),ys=rows.filter((y,i,a)=>!i||y-a[i-1]>=10);
  return xs.length>=2&&ys.length>=2?{xs,ys,w,h}:null;
}
function attInk(dark,w,x0,y0,x1,y1){
  const mx=Math.max(3,(x1-x0)*.12),my=Math.max(3,(y1-y0)*.15);
  const a=Math.round(x0+mx),b=Math.round(x1-mx),c=Math.round(y0+my),d=Math.round(y1-my);
  if(b<=a||d<=c)return 0;
  let ink=0;for(let y=c;y<d;y++)for(let x=a;x<b;x++)ink+=dark[y*w+x];
  return ink/((b-a)*(d-c));
}
function attState(ink){return ink<ATT_LOCAL.blank?'blank':ink>=ATT_LOCAL.present?'present':'unclear';}
function attJudge(grid,dark,signCols,headerRows,page){
  // One row per ruled data row; rows with no ink anywhere are unused lines of the form and are skipped.
  const {xs,ys,w,h}=grid,rows=[];
  for(let r=headerRows;r<ys.length-1;r++){
    const y0=ys[r],y1=ys[r+1];
    const used=xs.slice(0,-1).some((x,c)=>attInk(dark,w,x,y0,xs[c+1],y1)>=ATT_LOCAL.blank);
    if(!used)continue;
    rows.push({name:'',name_unclear:false,person_ref:'',participant_group:'',organization:'',cells:signCols.map(c=>{
      const x0=xs[c],x1=xs[c+1];
      return {state:attState(attInk(dark,w,x0,y0,x1,y1)),bbox:[x0/w,y0/h,x1/w,y1/h].map(n=>Math.round(Math.min(1,Math.max(0,n))*10000)/10000),page};})});
  }
  return rows;
}
function attCellShape(dark,w,x0,y0,x1,y1){
  // Vertical extent of the ink in a cell (0..1 of the cell height): printed text repeats it, handwriting doesn't.
  const mx=Math.max(3,(x1-x0)*.12),my=Math.max(3,(y1-y0)*.15);
  const a=Math.round(x0+mx),b=Math.round(x1-mx),c=Math.round(y0+my),d=Math.round(y1-my);
  let top=-1,bottom=-1;
  for(let y=c;y<d;y++){let n=0;for(let x=a;x<b;x++)n+=dark[y*w+x];if(n>=2){if(top<0)top=y;bottom=y;}}
  return top<0?null:{top:(top-c)/(d-c),height:(bottom-top+1)/(d-c)};
}
// Per column: share of used rows with ink, and how irregular the ink is (handwriting varies, print does not).
function attColumnStats(grid,dark,header){
  const {xs,ys,w}=grid,n=xs.length-1,used=[];
  for(let r=header;r<ys.length-1;r++)if(xs.slice(0,-1).some((x,c)=>attInk(dark,w,x,ys[r],xs[c+1],ys[r+1])>=ATT_LOCAL.blank))used.push(r);
  if(!used.length)return [];
  const sd=v=>{const m=v.reduce((a,b)=>a+b,0)/v.length;return Math.sqrt(v.reduce((a,b)=>a+(b-m)**2,0)/v.length);};
  const cols=[];
  for(let c=0;c<n;c++){
    const shapes=[];let filled=0;
    for(const r of used){if(attInk(dark,w,xs[c],ys[r],xs[c+1],ys[r+1])<ATT_LOCAL.blank)continue;filled++;const shape=attCellShape(dark,w,xs[c],ys[r],xs[c+1],ys[r+1]);if(shape)shapes.push(shape);}
    const fill=filled/used.length,irregular=shapes.length>=2?sd(shapes.map(s=>s.height))+sd(shapes.map(s=>s.top)):0;
    cols.push({c,width:xs[c+1]-xs[c],fill,irregular,sign:fill>=.05&&(irregular>=.08||fill<.9)});
  }
  return cols;
}
function attPickColumns(grid,dark,header){
  // Sign-in columns without reading text: handwriting (irregular ink shape) or partly empty, near the right edge.
  const cols=attColumnStats(grid,dark,header);
  if(!cols.length)return [];
  let picked=cols.filter(col=>col.sign);
  if(!picked.length){const last=[...cols].reverse().find(col=>col.fill>=.05);return last?[last.c]:[];}
  // Keep the contiguous run ending at the rightmost candidate, and drop leading columns of a clearly different width
  // (names or units are usually wider than the sign-in / date columns).
  const run=[picked[picked.length-1]];
  for(let i=picked.length-2;i>=0&&picked[i].c===run[0].c-1;i--)run.unshift(picked[i]);
  const ref=run[run.length-1].width;
  while(run.length>1&&Math.abs(run[0].width-ref)/ref>.35)run.shift();
  // A handwritten name column is filled on every used row; sign-in columns usually have some gaps.
  while(run.length>1&&run[0].fill>=.98&&run.slice(1).every(col=>col.fill<=run[0].fill-.15))run.shift();
  return run.map(col=>col.c);
}
// Attendance is a source of participation statistics; names never become report items.
const attendanceBasePrepare=prepareFile;
prepareFile=function(file){
  if(filePurpose(file)!=='attendance')return attendanceBasePrepare(file);
  const p=file.preparation,data=p?.payload||{},legacy=data.attendance_rows||[];
  let revision=p?.revision||0;
  const table=structuredClone(data.attendance_table||{sessions:[{label:t('att.session'),date:''}],columns_verified:false,identities_verified:false,
    rows:legacy.map(r=>({name:r.name,name_unclear:r.name_unclear,person_ref:'',participant_group:'',organization:'',cells:[{state:r.signature,bbox:[]}]}))});
  const image=/\.(png|jpe?g|webp|heic|heif)$/i.test(file.name),pdf=/\.pdf$/i.test(file.name),visual=image||pdf;
  let pageCount=data.attendance_extraction?.page_count||1;
  const pageUrl=n=>pdf?`/api/files/${file.id}/attendance-pages/${n}`:`/api/files/${file.id}/content`;
  openModal(t('att.title'),`<div class="attendance-workspace"><aside><h3>${esc(file.name)}</h3>${pdf?`<label for="attendance-page">${t('att.pdf_page')}</label><select id="attendance-page"></select><p class="helper">${t('att.pdf_help')}</p>`:''}${visual?`<div class="attendance-image-scroll"><div id="attendance-preview-status" class="attendance-preview-status" role="status"><progress aria-label="${t('att.preview_loading')}"></progress><span>${t('att.preview_loading')}</span></div><div class="attendance-image"><img id="attendance-preview" hidden alt="${esc(file.name)}"><div id="attendance-overlay" class="att-overlay" hidden></div><span id="attendance-highlight" hidden></span></div></div>`:sourcePreview(file)}${originalFileAction(file)}<p class="helper">${t(visual?'att.local_notice':'att.image_only')}</p><button type="button" class="btn" id="attendance-detect" ${visual?'':'disabled'}>${t('att.detect')}</button><div id="attendance-result" class="att-result" role="status" aria-live="polite" hidden></div><div id="attendance-local" class="attendance-local" hidden><p class="helper">${t('att.pick_columns')}</p><label class="att-header-rows">${t('att.header_rows')}<input type="number" id="attendance-header" min="0" max="5" value="1"></label></div><p id="attendance-message" role="status" aria-live="polite"></p></aside><form id="attendance-form"><p class="helper">${t('att.intro')}</p><section id="attendance-summary" aria-live="polite"></section><details class="attendance-settings" open><summary>${t('att.sessions')}</summary><div id="attendance-sessions"></div><button type="button" class="btn small" id="attendance-add-session">${t('att.add_session')}</button><p class="helper">${t('att.date_help')}</p></details><label class="inline-check"><input type="checkbox" id="attendance-columns" ${table.columns_verified?'checked':''}>${t('att.columns_verified')}</label><details class="attendance-settings" ${table.rows.length?'':'open'}><summary>${t('att.review_rows')}</summary><label class="inline-check"><input type="checkbox" id="attendance-only-unclear">${t('att.only_unclear')}</label><div class="table-scroll"><table class="dense-table attendance-grid"><thead id="attendance-head"></thead><tbody id="attendance-body"></tbody></table></div><button type="button" class="btn small" id="attendance-add-row">${t('att.add_row')}</button><p class="helper">${t('att.identity_help')}</p><label class="inline-check"><input type="checkbox" id="attendance-identities" ${table.identities_verified?'checked':''}>${t('att.identities_verified')}</label></details><p class="helper">${t('att.output_help')}</p><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button type="button" class="btn" data-impact="prep-close">${t('common.cancel')}</button><button type="submit" class="btn">${t('att.save')}</button><button type="submit" class="btn primary" data-attendance-export>${t('att.create')}</button></div></form></div>`);
  modal.classList.add('preparation-dialog');preparationDirty=false;
  const preview=$('#attendance-preview'),previewStatus=$('#attendance-preview-status');
  // Automatic judging per page: page → {grid, dark, selected:Set, url (straightened image or null)}.
  const pages=new Map(),judgedPages=new Set(),editedPages=new Set();
  const loadPage=page=>{
    if(!preview)return;
    const overlay=$('#attendance-overlay');if(overlay){overlay.hidden=true;overlay.innerHTML='';}const panel=$('#attendance-local');if(panel)panel.hidden=true;
    preview.hidden=true;previewStatus.hidden=false;
    previewStatus.innerHTML=`<progress aria-label="${t('att.preview_loading')}"></progress><span>${t(pdf?'att.pdf_converting':'att.preview_loading',{n:page})}</span>`;
    previewStatus.setAttribute('role','status');
    preview.closest('.attendance-image-scroll').setAttribute('aria-busy','true');
    preview.onload=()=>{preview.hidden=false;previewStatus.hidden=true;preview.closest('.attendance-image-scroll').setAttribute('aria-busy','false');drawOverlay();};
    preview.onerror=()=>{preview.hidden=true;previewStatus.innerHTML=`<span>${t('att.preview_failed')}</span>`;previewStatus.setAttribute('role','alert');preview.closest('.attendance-image-scroll').setAttribute('aria-busy','false');};
    preview.src=pages.get(page)?.url||pageUrl(page);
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
  const renderResult=()=>{
    const box=$('#attendance-result');if(!box)return;
    if(!table.rows.length){box.hidden=true;return;}
    const cellsOf=i=>table.rows.map(r=>r.cells[i]).filter(Boolean);
    const per=table.sessions.map((s,i)=>({label:s.label,present:cellsOf(i).filter(c=>c.state==='present').length}));
    const pending=table.rows.reduce((n,r)=>n+r.cells.filter(c=>c.state==='unclear').length,0);
    const total=per.reduce((n,s)=>n+s.present,0);
    // Every page adds up: the count of each page, from the cells judged or edited on it.
    const byPage=new Map();
    table.rows.forEach(r=>r.cells.forEach(c=>{if(c.state==='present'){const p=c.page||1;byPage.set(p,(byPage.get(p)||0)+1);}}));
    const pageList=pdf&&(pageCount>1||byPage.size>1)?`<p class="att-pages">${[...Array(Math.max(pageCount,...byPage.keys())).keys()].map(i=>t('att.page_people',{page:i+1,n:byPage.get(i+1)||0})).join('・')}</p>`:'';
    box.innerHTML=(per.length===1
      ?`<div class="att-big"><strong>${total}</strong> ${t('att.people_signed')}</div>`
      :`<div class="att-big"><strong>${total}</strong> ${t('att.attendances')}</div><ul>${per.map(s=>`<li>${esc(s.label)}：${t('att.n_people',{n:s.present})}</li>`).join('')}</ul>`)
      +pageList+(pending?`<p class="warning-text">${t('att.result_pending',{n:pending})}</p>`:'');
    box.hidden=false;
  };
  const renderSummary=()=>{
    renderResult();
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
    $('#attendance-head').innerHTML=`<tr><th>${t('att.row')}</th>${['att.participant_group','att.organization','att.person_ref'].map(k=>`<th>${t(k)}</th>`).join('')}${table.sessions.map(s=>`<th>${esc(s.label)}</th>`).join('')}<th>${t('common.actions')}</th></tr>`;
    $('#attendance-body').innerHTML=table.rows.map((r,i)=>`<tr data-attendance-row-index="${i}" ${$('#attendance-only-unclear').checked&&!r.cells.some(c=>c.state==='unclear')?'hidden':''}><td>${i+1}${pdf?`<span class="subtext">${t('att.page_n',{n:r.cells.find(c=>c.state!=='not_applicable')?.page||1})}</span>`:''}</td>${['participant_group','organization','person_ref'].map(key=>`<td>${input(r,key,i)}</td>`).join('')}${r.cells.map((c,j)=>`<td><select data-att-cell="${i}" data-session-index="${j}" aria-label="${esc(table.sessions[j].label)} · ${i+1}">${stateOptions(c.state)}</select></td>`).join('')}<td><button type="button" class="btn small" data-remove-row="${i}" aria-label="${t('att.remove_row')}">${icon('trash')}</button></td></tr>`).join('');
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
    if(el.matches('[data-att-row]')){table.rows[el.dataset.attRow][el.dataset.attKey]=el.value;}
    else if(el.matches('[data-att-cell]')){editedPages.add(table.rows[el.dataset.attCell].cells[el.dataset.sessionIndex].page||1);table.rows[el.dataset.attCell].cells[el.dataset.sessionIndex].state=el.value;highlight(Number(el.dataset.attCell),Number(el.dataset.sessionIndex));}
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
  const headerRows=()=>Math.max(0,Math.min(5,Number($('#attendance-header')?.value)||0));
  const currentPage=()=>pdf?Number($('#attendance-page').value)||1:1;
  const onPage=(r,page)=>r.cells.some(c=>c.state!=='not_applicable'&&(c.page||1)===page);
  const drawOverlay=()=>{
    const el=$('#attendance-overlay');if(!el)return;
    const local=pages.get(currentPage());
    $('#attendance-local').hidden=!local;
    if(!local){el.hidden=true;el.innerHTML='';return;}
    const {xs,ys,w,h}=local.grid,header=headerRows();
    const pct=(v,total)=>`${(v/total*100).toFixed(3)}%`,top=pct(ys[0],h),height=pct(ys[ys.length-1]-ys[0],h);
    const headEnd=ys[Math.min(header,ys.length-1)];
    el.innerHTML=(header?`<span class="att-head" style="left:${pct(xs[0],w)};width:${pct(xs[xs.length-1]-xs[0],w)};top:${top};height:${pct(headEnd-ys[0],h)}"></span>`:'')
      +ys.map(y=>`<span class="att-hline" style="top:${pct(y,h)};left:${pct(xs[0],w)};width:${pct(xs[xs.length-1]-xs[0],w)}"></span>`).join('')
      +xs.slice(0,-1).map((x,c)=>`<button type="button" class="att-col${local.selected.has(c)?' on':''}" data-att-col="${c}" aria-pressed="${local.selected.has(c)}" aria-label="${esc(t('att.column_n',{n:c+1}))}" style="left:${pct(x,w)};width:${pct(xs[c+1]-x,w)};top:${top};height:${height}"></button>`).join('');
    el.hidden=false;
  };
  // Resize every row to the number of sessions; cells a page doesn't have are 不適用.
  const fitSessions=count=>{
    count=Math.max(1,Math.min(20,count));
    while(table.sessions.length<count)table.sessions.push({label:`${t('att.session')} ${table.sessions.length+1}`,date:''});
    table.sessions.length=count;
    table.rows.forEach(r=>{const page=r.cells.find(c=>c.state!=='not_applicable')?.page||1;while(r.cells.length<count)r.cells.push({state:'not_applicable',bbox:[],page});r.cells.length=count;});
  };
  // Judge the chosen columns of one page; that page's rows are replaced, the other pages stay and all pages add up.
  // Returns false when nothing was changed.
  const judgePage=(page,ask=true)=>{
    const local=pages.get(page);if(!local)return false;
    const cols=[...local.selected].sort((a,b)=>a-b);
    if(!cols.length||cols.length>20)return false;
    const rows=attJudge(local.grid,local.dark,cols,headerRows(),page);
    if(!rows.length)return false;
    const others=table.rows.filter(r=>!onPage(r,page));
    if(others.length+rows.length>500)return false;
    if(ask&&table.rows.some(r=>onPage(r,page))&&(!judgedPages.has(page)||editedPages.has(page))&&!confirm(t('att.overwrite')))return false;
    judgedPages.add(page);editedPages.delete(page);
    const used=r=>r.cells.reduce((n,c,i)=>c.state!=='not_applicable'?i+1:n,0);
    const pageOf=r=>r.cells.find(c=>c.state!=='not_applicable')?.page||1;
    table.rows=[...others,...rows].sort((a,b)=>pageOf(a)-pageOf(b));
    fitSessions(Math.max(cols.length,...others.map(used),...[...pages.values()].map(p=>p.selected.size)));
    table.columns_verified=false;$('#attendance-columns').checked=false;
    return true;
  };
  const loadImage=url=>new Promise((resolve,reject)=>{const img=new Image();img.onload=()=>resolve(img);img.onerror=reject;img.src=url;});
  const analyse=img=>{
    let pixels=attGray(img),dark=attDark(pixels.gray);
    const angle=attSkew(dark,pixels.w,pixels.h);
    if(angle){pixels=attGray(img,angle);dark=attDark(pixels.gray);}
    const grid=attGrid(dark,pixels.w,pixels.h);
    return grid?{grid,dark,selected:new Set(attPickColumns(grid,dark,headerRows())),url:angle?pixels.canvas.toDataURL('image/png'):null}:null;
  };
  // Judge every page (or only pages without rows), one after another, then show the total of all pages.
  let running=false;
  const judgeAll=async onlyEmpty=>{
    if(running||!visual)return;
    const message=$('#attendance-message'),button=$('#attendance-detect');message.removeAttribute('role');
    if(!onlyEmpty&&table.rows.length&&(editedPages.size||[...new Set(table.rows.map(r=>r.cells.find(c=>c.state!=='not_applicable')?.page||1))].some(p=>!judgedPages.has(p)))&&!confirm(t('att.overwrite_all')))return;
    running=true;setButtonBusy(button,true);
    const failed=[];let done=0;
    try{
      if(pdf){try{pageCount=(await api(`/files/${file.id}/attendance-pages`)).page_count;}catch(_){}}
      for(let page=1;page<=pageCount;page++){
        if(onlyEmpty&&table.rows.some(r=>onPage(r,page)))continue;
        message.textContent=t('att.judging_page',{page,n:pageCount});
        let analysis=null;
        try{analysis=analyse(await loadImage(pageUrl(page)));}catch(_){}
        if(!analysis||!analysis.selected.size){failed.push(page);if(analysis)pages.set(page,analysis);continue;}
        pages.set(page,analysis);
        if(judgePage(page,false))done++;else failed.push(page);
        if(!modal.contains(button))return;
      }
    }finally{running=false;if(button.isConnected)setButtonBusy(button,false);}
    changed();render();
    const rowList=$('#attendance-body').closest('details');if(rowList&&done)rowList.open=false;
    loadPage(currentPage());
    message.textContent=[t('att.judged_pages',{n:done}),failed.length?t('att.failed_pages',{pages:failed.join(', ')}):''].filter(Boolean).join(' ');
  };
  const rejudgeCurrent=()=>{
    const page=currentPage();
    if(!judgePage(page))return;
    changed();render();drawOverlay();
    $('#attendance-message').textContent=t('att.judged_page',{page});
  };
  $('#attendance-overlay')?.addEventListener('click',e=>{
    const b=e.target.closest('[data-att-col]'),local=pages.get(currentPage());if(!b||!local)return;
    const c=Number(b.dataset.attCol);
    if(e.ctrlKey||e.metaKey||e.shiftKey)local.selected.has(c)?local.selected.delete(c):local.selected.add(c);
    else{if(local.selected.size===1&&local.selected.has(c))return;local.selected=new Set([c]);}
    drawOverlay();
    if(!local.selected.size){$('#attendance-message').textContent=t('att.pick_one');return;}
    rejudgeCurrent();
    // Filled on every row with even, print-like ink: probably a printed column (unit, name list), not signatures.
    const col=attColumnStats(local.grid,local.dark,headerRows())[c];
    if(local.selected.has(c)&&col&&!col.sign&&col.fill>=.9)toast(t('att.not_signature_column',{n:c+1}));
  });
  $('#attendance-header')?.addEventListener('change',()=>{drawOverlay();rejudgeCurrent();});
  $('#attendance-detect').onclick=()=>judgeAll(false);
  if(visual&&!table.rows.length)judgeAll(true);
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
