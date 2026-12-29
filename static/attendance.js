'use strict';
processingLabels.attendance_recognized='att.recognized';
// Sign-in marks are judged in the browser. Only header crops and optional name crops go to local OCR.
// Uncertain sign-in cells stay pending review.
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
// Only explicit calendar dates and ordinal day labels identify a session.
function attDateHeader(value){
  const text=value.normalize('NFKC').replace(/\s/g,'');
  const ordinal=text.match(/第([一二三四五六七八九十\d]+)[天日]/);
  if(ordinal)return {label:ordinal[0],date:''};
  const matches=[...text.matchAll(/(?:^|[^\d])(?:(\d{4})[年/.-])?(\d{1,2})[月/.-](\d{1,2})日?(?!\d)/g)];
  if(matches.length!==1)return null;
  const [,year,m,d]=matches[0],month=Number(m),day=Number(d);
  if(month<1||month>12||day<1||day>new Date(Date.UTC(Number(year||2000),month,0)).getUTCDate())return null;
  const date=year?`${year}-${m.padStart(2,'0')}-${d.padStart(2,'0')}`:'';
  return {label:date||`${month}/${day}`,date};
}

async function attReadHeaders(local,fileId,page,header){
  const {xs,ys,w,h}=local.grid;
  if(!header||header>=ys.length-1||xs.length>51)return null;
  const boxes=xs.slice(0,-1).map((x,i)=>[x/w,ys[header-1]/h,xs[i+1]/w,ys[header]/h]);
  let values=Array(boxes.length).fill('');
  try{
    if(fileId)values=(await api(`/files/${fileId}/attendance-names/${page}`,'POST',{boxes})).names;
  }catch(_){}
  const findName=labels=>{
    const normalized=labels.map(v=>v.normalize('NFKC').replace(/[\s:：*]/gu,'').toLowerCase());
    const exact=normalized.findIndex(v=>['姓名','name','fullname'].includes(v));
    return exact>=0?exact:normalized.findIndex(v=>v.includes('姓名')||v==='名字');
  };
  local.nameIndex=findName(values);
  const dates=values.map(attDateHeader);
  if(local.nameIndex<0||!dates.some(Boolean)||[...local.selected].some(i=>!dates[i])){
    const canvas=document.createElement('canvas');canvas.width=400;canvas.height=80*boxes.length;
    const ctx=canvas.getContext('2d');ctx.fillStyle='white';ctx.fillRect(0,0,400,canvas.height);
    boxes.forEach((_,i)=>{
      const width=xs[i+1]-xs[i]-10,height=ys[header]-ys[header-1]-10;
      if(width<=0||height<=0||dates[i])return;
      const scale=Math.min(370/width,64/height);
      ctx.drawImage(local.canvas,xs[i]+5,ys[header-1]+5,width,height,10,i*80+8,width*scale,height*scale);
    });
    const pixels=ctx.getImageData(0,0,400,canvas.height).data;
    let bytes='';
    for(let i=0;i<pixels.length;i+=4)bytes+=String.fromCharCode(pixels[i+1]);
    try{
      const result=await api('/attendance/read-names','POST',{pixels:btoa(bytes)});
      if(local.nameIndex<0)local.nameIndex=findName(result.names);
      result.names.forEach((v,i)=>{dates[i]??=attDateHeader(v);});
    }catch(_){/* The text layer and editable column selection still work without OCR. */}
  }
  const columns=dates.flatMap((date,i)=>date?[i]:[]);
  if(!columns.length||columns.length>20||[...local.selected].some(i=>!dates[i]&&i>columns[0]))return null;
  const sessions=columns.map(i=>dates[i]);
  if(new Set(sessions.map(s=>s.label)).size!==sessions.length)return null;
  return {columns,sessions};
}

// Attendance is a source of participation statistics; names never become report items.
const attendanceBasePrepare=prepareFile;
prepareFile=function(file){
  if(filePurpose(file)!=='attendance')return attendanceBasePrepare(file);
  const p=file.preparation,data=p?.payload||{},legacy=data.attendance_rows||[];
  let revision=p?.revision||0;
  const table=structuredClone(data.attendance_table||{sessions:[{label:t('att.session'),date:''}],columns_verified:false,identities_verified:false,
    rows:legacy.map(r=>({name:r.name,name_unclear:r.name_unclear,person_ref:'',participant_group:'',organization:'',cells:[{state:r.signature,bbox:[]}]}))});
  table.identity_basis??=table.rows.some(r=>r.person_ref)||table.identities_verified?'identifier':'row';
  table.page_layout??={};
  table.estimate_unique=true;
  const updating=activity.records.some(r=>r.source.kind==='attendance'&&r.source.file_id===file.id);
  let totalEntered=table.total_count!=null;
  const byRow=()=>table.identity_basis==='row';
  const fieldTitles={participant_group:'att.participant_group',organization:'att.organization',person_ref:'att.person_ref'};
  const rowFields=()=>['participant_group','organization',...(byRow()?[]:['person_ref'])];
  const pageOf=r=>r.cells.find(c=>c.state!=='not_applicable')?.page||r.cells[0]?.page||1;
  const image=/\.(png|jpe?g|webp|heic|heif)$/i.test(file.name),pdf=/\.pdf$/i.test(file.name),visual=image||pdf;
  let pageCount=data.attendance_extraction?.page_count||1;
  const pageUrl=n=>pdf?`/api/files/${file.id}/attendance-pages/${n}`:`/api/files/${file.id}/content`;
  openModal(t('att.title'),`<div class="attendance-workspace"><aside><h3>${esc(file.name)}</h3>${pdf?`<label for="attendance-page">${t('att.pdf_page')}</label><select id="attendance-page"></select><p class="helper">${t('att.pdf_help')}</p>`:''}${visual?`<div class="attendance-image-scroll"><div id="attendance-preview-status" class="attendance-preview-status" role="status"><progress aria-label="${t('att.preview_loading')}"></progress><span>${t('att.preview_loading')}</span></div><div class="attendance-image"><img id="attendance-preview" hidden alt="${esc(file.name)}"><div id="attendance-overlay" class="att-overlay" hidden></div><span id="attendance-highlight" hidden></span></div></div>`:sourcePreview(file)}${originalFileAction(file)}<p class="helper">${t(visual?'att.local_notice':'att.image_only')}</p><button type="button" class="btn" id="attendance-detect" ${visual?'':'disabled'}>${t('att.detect')}</button><div id="attendance-result" class="att-result" role="status" aria-live="polite" hidden></div><div id="attendance-local" class="attendance-local" hidden><p class="helper">${t('att.pick_columns')}</p><label class="att-header-rows">${t('att.header_rows')}<input type="number" id="attendance-header" min="0" max="5" value="1"></label></div><p id="attendance-message" role="status" aria-live="polite"></p></aside><form id="attendance-form"><p class="helper">${t('att.intro')}</p><section id="attendance-summary" aria-live="polite"></section>
  <div id="att-layout"></div><section class="att-basis"><label>${t('att.basis')}<select id="attendance-identity-basis"><option value="row" ${byRow()?'selected':''}>${t('att.by_row')}</option><option value="identifier" ${byRow()?'':'selected'}>${t('att.by_id')}</option></select></label>
  <p id="att-basis-help" class="helper"></p><div id="att-rosters"></div><div id="att-names"></div><label class="inline-check"><input type="checkbox" id="attendance-identities"><span id="att-identity-label"></span></label></section><details class="attendance-settings" open><summary>${t('att.sessions')}</summary><div id="attendance-sessions"></div><button type="button" class="btn small" id="attendance-add-session">${t('att.add_session')}</button><p class="helper">${t('att.date_help')}</p></details><label class="inline-check"><input type="checkbox" id="attendance-columns" ${table.columns_verified?'checked':''}>${t('att.columns_verified')}</label><details class="attendance-settings" ${table.rows.length?'':'open'}><summary>${t('att.review_rows')}</summary><label class="inline-check"><input type="checkbox" id="attendance-only-unclear">${t('att.only_unclear')}</label><div class="table-scroll"><table class="dense-table attendance-grid"><thead id="attendance-head"></thead><tbody id="attendance-body"></tbody></table></div><button type="button" class="btn small" id="attendance-add-row">${t('att.add_row')}</button></details><p class="helper">${t('att.output_help')}</p><p class="form-error" id="form-error" role="alert"></p><div class="modal-actions"><button type="button" class="btn" data-impact="prep-close">${t('common.cancel')}</button><button type="submit" class="btn">${t('att.save')}</button><button type="submit" class="btn primary" data-attendance-export>${t(updating?'att.update':'att.create')}</button></div></form></div>`);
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
  const input=(r,key,i)=>`<input data-att-row="${i}" data-att-key="${key}" aria-label="${esc(t(fieldTitles[key]))}" maxlength="160" value="${esc(r[key])}">`;
  const renderResult=(uniqueText,per,pending,adjusted,total)=>{
    const box=$('#attendance-result');if(!box)return;
    if(!table.rows.length&&!adjusted){box.hidden=true;return;}
    // Every page adds up: the count of each page, from the cells judged or edited on it.
    const byPage=new Map();
    table.rows.forEach(r=>r.cells.forEach(c=>{if(c.state==='present'){const p=c.page||1;byPage.set(p,(byPage.get(p)||0)+1);}}));
    const pageList=!adjusted&&pdf&&(pageCount>1||byPage.size>1)?`<p class="att-pages">${[...Array(Math.max(pageCount,...byPage.keys())).keys()].map(i=>t('att.page_people',{page:i+1,n:byPage.get(i+1)||0})).join('・')}</p>`:'';
    box.innerHTML=(per.length===1
      ?`<div class="att-big"><strong>${total}</strong> ${t('att.people_signed')}</div>`
      :`<div class="att-big"><strong>${total}</strong> ${t('att.attendances')}</div><ul>${per.map(s=>`<li>${esc(s.label)}：${t('att.n_people',{n:s.present})}</li>`).join('')}</ul>`)
      +`<strong>${uniqueText}</strong>`+pageList+(pending?`<p class="warning-text">${t('att.result_pending',{n:pending})}</p>`:'');
    box.hidden=false;
  };
  const renderSummary=(typing=false)=>{
    const per=table.sessions.map((s,i)=>({
      label:s.date||s.label,
      present:s.count??table.rows.filter(r=>r.cells[i].state==='present').length,
      pending:s.count==null?table.rows.filter(r=>r.cells[i].state==='unclear').length:0
    }));
    const computed=per.reduce((n,s)=>n+s.present,0);
    const total=table.total_count??computed;
    const overridden=total!==computed;
    const unclear=per.reduce((n,s)=>n+s.pending,0);
    const adjusted=table.sessions.some(s=>s.count!=null);
    const highest=overridden?0:Math.max(...per.map(s=>s.present));
    const seen=new Map(),keys=new Set();
    const useRows=byRow()||table.rows.some(r=>!r.person_ref.trim()&&r.cells.some(c=>c.state==='present'));
    for(const r of table.rows){
      const p=pageOf(r),index=seen.get(p)||0;seen.set(p,index+1);
      if(r.cells.some(c=>c.state==='present'))keys.add(useRows?`${table.page_layout[p]?.roster||p}:${index}`:r.person_ref.trim());
    }
    const identityValid=byRow()||table.sessions.every((_,i)=>{
      const refs=table.rows.filter(r=>['present','unclear'].includes(r.cells[i].state)).map(r=>r.person_ref.trim());
      return refs.every(Boolean)&&new Set(refs).size===refs.length;
    });
    const verified=table.identities_verified&&identityValid&&!unclear&&!adjusted;
    const estimate=!adjusted&&keys.size>0&&keys.size>=Math.max(...per.map(s=>s.present))&&keys.size<=total?keys.size:null;
    const unique=table.unique_count??estimate;
    const needsUnique=table.unique_count==null&&!verified;
    const uniqueText=unique==null?t('att.unique_unknown'):t('att.unique',{n:unique});
    renderResult(uniqueText+(needsUnique&&unique!=null?' · '+t('att.needs_check'):''),per,unclear,adjusted||overridden,total);
    $('#attendance-identities').checked=table.identities_verified;
    $('#att-identity-label').textContent=t(byRow()?'att.row_check':'att.identities_verified');
    $('#att-basis-help').textContent=t(byRow()?'att.row_help':'att.identity_help');
    const summary=$('#attendance-summary');
    if(!typing){
      const entries=per.map((s,i)=>`<div><strong>${esc(s.label)}</strong><span>${table.sessions[i].count==null?t('att.session_count',{n:s.present,pending:s.pending}):t('att.n_people',{n:s.present})}</span></div>`).join('');
      summary.innerHTML=`<div class="attendance-total att-edit-totals">
        <label><span>${t('att.total_label')}<small id="att-total-hint">${t('att.needs_check')}</small></span><input type="number" id="att-total-count" min="0" max="10000000" step="1" required inputmode="numeric" value="${total}"></label>
        <label><span>${t('att.unique_label')}<small id="att-unique-hint">${t('att.needs_check')}</small></span><input type="number" id="att-unique-count" step="1" inputmode="numeric" value="${unique??''}" placeholder="${t('att.optional')}"></label>
        </div><div class="attendance-session-counts">${entries}</div><div class="att-count-message"></div>`;
    }
    $('#att-total-hint').hidden=totalEntered||(!unclear&&table.columns_verified);
    $('#att-unique-hint').hidden=!needsUnique;
    const field=$('#att-unique-count');
    field.min=highest;field.max=Math.min(total,10000000);
    if(typing&&document.activeElement!==field&&table.unique_count==null)field.value=unique??'';
    const invalid=unique!=null&&(unique<highest||unique>total);
    summary.querySelector('.att-count-message').innerHTML=`${overridden?`<p class="helper">${t('att.aggregate_note')}</p>`:''}${invalid?`<p class="warning-text">${t('att.range',{min:highest,max:total})}</p>`:''}${useRows&&needsUnique&&estimate!=null&&groupedPages().length>1?`<p class="helper">${t('att.row_preview',{n:keys.size})}</p>`:''}${!identityValid&&table.unique_count==null?`<p class="warning-text">${t('att.invalid_refs')}</p>`:''}${unclear?`<p class="warning-text">${t('att.pending',{n:unclear})}</p>`:''}`;
    const ready=table.rows.length>0||overridden||table.sessions.every(s=>s.count!=null);
    $('#attendance-form [data-attendance-export]').disabled=!ready;
    if(!ready)summary.querySelector('.att-count-message').insertAdjacentHTML('beforeend',`<p class="helper">${t('att.enter_total')}</p>`);
    if(!identityValid){table.identities_verified=false;$('#attendance-identities').checked=false;}
  };
  $('#attendance-summary').addEventListener('input',e=>{
    const el=e.target;
    if(el.id==='att-unique-count'){
      if(el.value==='')delete table.unique_count;
      else table.unique_count=el.valueAsNumber;
    }else if(el.id==='att-total-count'){
      if(!el.validity.valid)return;
      totalEntered=true;
      const computed=table.sessions.reduce((sum,s,i)=>sum+(s.count??table.rows.filter(r=>r.cells[i].state==='present').length),0);
      if(el.valueAsNumber===computed)delete table.total_count;
      else table.total_count=el.valueAsNumber;
    }else return;
    preparationDirty=true;renderSummary(true);
  });
  const groupedPages=()=>{
    const groups=new Map();
    for(const r of table.rows){
      const p=pageOf(r);
      if(!groups.has(p))groups.set(p,[]);
      groups.get(p).push(r);
    }
    return [...groups].sort(([a],[b])=>a-b);
  };
  const mapped=()=>Object.values(table.page_layout).some(v=>v.start>0);
  const startAt=p=>table.page_layout[p]?.start||0;
  const rosterOf=p=>table.page_layout[p]?.roster||p;
  const span=(p,rows)=>Math.max(startAt(p)+1,...rows.map(r=>r.cells.reduce((n,c,i)=>c.state!=='not_applicable'?i+1:n,0)))-startAt(p);
  const layoutView=()=>{
    const groups=groupedPages();
    const panel=$('#att-layout');
    const dateRange=(p,rows)=>table.sessions.slice(startAt(p),startAt(p)+span(p,rows)).map(s=>s.date||s.label).join('、');
    panel.innerHTML=groups.length<2?'':`<strong>${t('att.page_dates')}</strong>`+groups.map(([p,rows],i)=>{
      const previous=groups.slice(0,i),end=Math.max(0,...previous.map(([q,list])=>startAt(q)+span(q,list)));
      const options=new Map();
      for(const [q] of previous){
        if(!options.has(startAt(q)))options.set(startAt(q),t('att.more_rows',{n:q}));
      }
      options.set(end,t('att.more_dates'));
      const current=startAt(p);
      if(!options.has(current))options.set(current,t('att.from_session',{n:current+1}));
      return `<label>${t('att.page_n',{n:p})} · ${esc(dateRange(p,rows))}${i?`<select data-layout-page="${p}">${[...options].map(([key,text])=>`<option value="${key}" ${key===current?'selected':''}>${esc(text)}</option>`).join('')}</select>`:''}</label>`;
    }).join('');
    if(mapped())panel.insertAdjacentHTML('beforeend',`<button type="button" class="btn small" id="att-reset">${t('att.reset_pages')}</button>`);
    const selectors=byRow()?groups.map(([p,rows],i)=>{
      if(!startAt(p))return '';
      const candidates=groups.slice(0,i).filter(([q,list])=>rosterOf(q)===q&&list.length===rows.length&&
        groups.every(([other,others])=>other===p||rosterOf(other)!==q||startAt(other)+span(other,others)<=startAt(p)||startAt(other)>=startAt(p)+span(p,rows)));
      return `<label>${t('att.page_n',{n:p})} · ${esc(dateRange(p,rows))}<select data-roster-page="${p}"><option value="${p}">${t('att.new_roster')}</option>${candidates.map(([q])=>`<option value="${q}" ${rosterOf(p)===q?'selected':''}>${t('att.same_list',{n:q})}</option>`).join('')}</select></label>`;
    }).join(''):'';
    $('#att-rosters').innerHTML=selectors?`<p class="helper">${t('att.layout_help')}</p>${selectors}`:'';
  };
  $('#att-rosters').onchange=e=>{
    const p=Number(e.target.dataset.rosterPage);
    table.page_layout[p].roster=Number(e.target.value);
    table.identities_verified=false;preparationDirty=true;layoutView();renderSummary();
  };
  const arrange=(reset=false)=>{
    const groups=groupedPages(), layout={}, moves=[];
    let end=0;
    for(const [p,rows] of groups){
      const choice=reset?'0':modal.querySelector(`[data-layout-page="${p}"]`)?.value||'0';
      const start=Math.min(Number(choice),end),width=Math.max(1,span(p,rows));
      layout[p]={start,roster:p};
      for(const row of rows)moves.push({row,p,start,cells:row.cells.slice(startAt(p),startAt(p)+width)});
      end=Math.max(end,start+width);
    }
    if(end>20){toast(t('att.layout_limit'));layoutView();return;}
    if(end<table.sessions.length&&!confirm(t('att.overwrite'))){layoutView();return;}
    for(const {row,p,start,cells} of moves)row.cells=Array.from({length:end},(_,i)=>cells[i-start]||{state:'not_applicable',bbox:[],page:p});
    fitSessions(end);table.page_layout=layout;
    table.columns_verified=false;$('#attendance-columns').checked=false;
    table.identities_verified=false;preparationDirty=true;render();
  };
  $('#att-layout').onchange=()=>arrange();
  $('#att-layout').onclick=e=>{if(e.target.id==='att-reset')arrange(true);};
  const nameColumns=new Map();
  const defaultNameColumn=p=>nameColumns.get(p)??(Math.max(0,pages.get(p)?.nameIndex??0)+1);
  const namePanel=$('#att-names');
  const nameKey=value=>value.normalize('NFC').replace(/\s+/gu,'');
  // Compare whole date groups, including rosters split over several pages.
  const reviewNames=(status,locations,onMatch)=>{
    const inputs=[...status.querySelectorAll('.att-names-list input')];
    const warning=status.querySelector('.att-name-warning');
    const undo=document.createElement('div'),history=[];
    warning.after(undo);
    const showUndo=()=>{
      undo.replaceChildren();
      if(!history.length)return;
      const last=history.at(-1);
      const button=document.createElement('button');
      button.type='button';button.className='btn small';button.textContent=t('common.undo');
      button.onclick=()=>{history.pop();inputs[last.index].value=last.before;showUndo();update();};
      undo.append(t('att.merged',{a:last.before||t('att.no_name'),b:last.after})+' ',button);
    };
    const update=()=>{
      const lists=new Map(), flagged=new Set(), problems=[];
      inputs.forEach((input,i)=>{
        const group=startAt(locations[i].page);
        if(!lists.has(group))lists.set(group,[]);
        lists.get(group).push({name:nameKey(input.value),index:i});
      });
      const link=i=>{
        flagged.add(i);
        const {page,row}=locations[i];
        return `<button type="button" class="cell-link" data-name-index="${i}">${t('att.name_at',{page,row})} · ${esc(inputs[i].value.trim()||t('att.no_name'))}</button>`;
      };
      const groups=[...lists.values()];
      for(const group of groups){
        const seen=new Map();
        for(const {name,index} of group){
          if(!name)continue;
          if(seen.has(name))problems.push(`<div>${t('att.same_name')} ${link(seen.get(name))}、${link(index)}</div>`);
          else seen.set(name,index);
        }
      }
      for(let j=1;j<groups.length;j++){
        const current=groups[j];
        let best=null;
        for(const previous of groups.slice(0,j)){
          const remaining=new Set(previous);
          const extra=current.filter(item=>{
            const match=item.name&&previous.find(r=>r.name===item.name&&remaining.has(r));
            if(!match)return true;
            remaining.delete(match);
            return false;
          });
          const matched=current.length-extra.length,size=Math.max(previous.length,current.length);
          if(matched>size/2&&matched<size&&(!best||matched/size>best.matched/best.size))
            best={matched,size,missing:[...remaining],extra};
        }
        if(!best)continue;
        const side=rows=>rows.map(r=>link(r.index)).join('、');
        const pairs=best.extra.map(({index})=>{
          const options=best.missing.filter(m=>m.name||nameKey(inputs[index].value));
          if(!options.length)return link(index);
          const similarity=m=>{
            const a=Array.from(m.name),b=Array.from(nameKey(inputs[index].value));
            return a.filter((c,k)=>b[k]===c).length*2-Math.abs(a.length-b.length)
              +Number(locations[m.index].row===locations[index].row);
          };
          options.sort((a,b)=>similarity(b)-similarity(a));
          const first=options[0].index;
          const source=options.length===1?link(first):`<select form="att-temp" aria-label="${t('att.previous_names')}">${options.map(m=>{
            flagged.add(m.index);
            const loc=locations[m.index];
            return `<option value="${m.index}">${t('att.name_at',loc)} · ${esc(inputs[m.index].value||t('att.no_name'))}</option>`;
          }).join('')}</select>`;
          return `<div class="att-pair"><div>${t('att.previous_names')} ${source}</div>
            <div>${t('att.current_names')} ${link(index)}</div>
            <button type="button" class="btn small" data-same-person="${index}" data-source="${first}">${t('att.same_person')}</button></div>`;
        }).join('');
        problems.push(`<div>${t('att.partial_names',{n:best.matched,total:best.size})}
          ${!best.extra.length||!best.missing.length?side([...best.missing,...best.extra]):pairs}</div>`);
      }
      onMatch(inputs);
      inputs.forEach((input,i)=>input.closest('label').classList.toggle('att-unmatched',flagged.has(i)));
      warning.hidden=!problems.length;
      warning.innerHTML=problems.length?`<strong>${t('att.check_names')}</strong>${problems.join('')}<p>${t('att.distinct_names')}</p>`:'';
    };
    warning.onclick=e=>{
      const same=e.target.closest('[data-same-person]');
      if(same){
        const prior=Number(same.closest('.att-pair').querySelector('select')?.value??same.dataset.source);
        const current=Number(same.dataset.samePerson);
        const [source,index]=nameKey(inputs[prior].value)?[prior,current]:[current,prior];
        const after=inputs[source].value;
        history.push({index,before:inputs[index].value,after});
        inputs[index].value=after;
        update();showUndo();return;
      }
      const b=e.target.closest('[data-name-index]');
      if(b){const input=inputs[Number(b.dataset.nameIndex)];input.focus();input.select();}
    };
    status.querySelector('.att-names-list').oninput=()=>{history.length=0;showUndo();update();};
    update();
  };
  let readAutomatically=null;
  const namesView=()=>{
    readAutomatically=null;
    namePanel.innerHTML='';
    if(byRow()||!visual||!table.rows.length)return;
    namePanel.innerHTML=`<details><summary>${t('att.ocr')}</summary><p class="helper">${t('att.ocr_help')}</p>
      ${groupedPages().map(([p])=>`<label>${t('att.page_n',{n:p})} · ${t('att.ocr_pick')}<input form="att-temp" data-name-col="${p}" type="number" min="1" max="100" value="${defaultNameColumn(p)}" /></label>`).join('')}
      <button type="button" class="btn small" id="att-read">${t('att.ocr')}</button><div id="att-read-status" role="status"></div></details>`;
    const button=$('#att-read'),status=$('#att-read-status');
    const details=button.closest('details'),fields=[...details.querySelectorAll('[data-name-col]')];
    for(const field of fields)field.oninput=()=>{
      if(field.value&&field.validity.valid)nameColumns.set(Number(field.dataset.nameCol),field.valueAsNumber);
      status.replaceChildren();
    };
    const detectColumns=async(auto=false)=>{
      if((!auto&&!details.open)||button.disabled)return;
      button.disabled=true;
      try{
        for(const field of fields){
          const p=Number(field.dataset.nameCol);
          if(!details.isConnected||(!auto&&!details.open))return;
          if(nameColumns.has(p)||pages.get(p)?.nameIndex!=null)continue;
          const original=field.value;
          try{
            const local=analyse(await loadImage(pageUrl(p)));
            if(!local)continue;
            await attReadHeaders(local,pdf?file.id:null,p,headerRows());
            if(!field.isConnected||nameColumns.has(p)||field.value!==original)continue;
            field.value=Math.max(0,local.nameIndex??0)+1;
            nameColumns.set(p,field.valueAsNumber);
          }catch(_){/* Leave the editable first-column default in place. */}
        }
      }finally{button.disabled=false;}
    };
    details.ontoggle=()=>detectColumns();
    const read=async(auto=false)=>{
      const names=new Map(),scans=new Map();let text=0,ocr=0,warning='';
      const recognize=async crops=>{
        const canvas=document.createElement('canvas');canvas.width=400;canvas.height=80*crops.length;
        const ctx=canvas.getContext('2d');ctx.fillStyle='white';ctx.fillRect(0,0,400,canvas.height);
        crops.forEach(({img,box,size=62},j)=>{
          const [x,y,right,bottom]=box,width=(right-x)*img.width,height=(bottom-y)*img.height;
          const scale=Math.min(360/width,size/height);
          ctx.drawImage(img,x*img.width+width*.04,y*img.height+height*.08,width*.92,height*.84,16,j*80+(size===62?10:(80-size*.84)/2),width*.92*scale,height*.84*scale);
        });
        const pixels=ctx.getImageData(0,0,400,canvas.height).data;
        let bytes='';
        for(let i=0;i<pixels.length;i+=4)bytes+=String.fromCharCode(pixels[i+1]);
        return (await api('/attendance/read-names','POST',{pixels:btoa(bytes)})).names;
      };
      button.disabled=true;fields.forEach(field=>field.disabled=true);status.textContent=t('att.ocr_busy');
      try{
        for(const [p,rows] of groupedPages()){
          if(!status.isConnected)return;
          const col=Number(namePanel.querySelector(`[data-name-col="${p}"]`).value)-1;
          const local=pages.get(p)||analyse(await loadImage(pageUrl(p)));
          if(!local||!Number.isInteger(col)||col<0||col>=local.grid.xs.length-1)throw Error(t('att.ocr_fail'));
          const {xs,w}=local.grid;
          const boxes=rows.map(r=>{
            const box=r.cells.find(c=>c.bbox?.length===4)?.bbox;
            if(!box)throw Error(t('att.ocr_fail'));
            const left=xs[col]/w,right=Math.min(1,xs[col+1]/w);
            if(r.cells.some(c=>c.bbox?.length===4&&Math.abs(c.bbox[0]-left)<.002))throw Error(t('att.name_overlap'));
            return [left,box[1],right,box[3]];
          });
          const values=pdf?(await api(`/files/${file.id}/attendance-names/${p}`,'POST',{boxes})).names:rows.map(()=>'');
          const missing=[];
          rows.forEach((r,i)=>{if(values[i]){names.set(r,values[i]);text++;}else missing.push(i);});
          if(!missing.length)continue;
          const img=await loadImage(local.url||pageUrl(p));
          for(let offset=0;offset<missing.length;offset+=50){
            const indices=missing.slice(offset,offset+50);
            const crops=indices.map(i=>({img,box:boxes[i]}));
            try{
              const result=await recognize(crops);
              indices.forEach((i,j)=>{
                scans.set(rows[i],crops[j]);
                if(result[j])names.set(rows[i],result[j]);
              });
            }catch(error){warning=error.message;}
          }
        }
        if(!status.isConnected)return;
        // Retry only unmatched scans. Change a reading only on a majority of independent sizes.
        const starts=new Set(groupedPages().map(([p])=>startAt(p)));
        const seenNames=new Map();
        for(const [r,value] of names){
          const key=nameKey(value);
          if(!seenNames.has(key))seenNames.set(key,new Set());
          seenNames.get(key).add(startAt(pageOf(r)));
        }
        const retry=[...scans.keys()].filter(r=>!names.has(r)||seenNames.get(nameKey(names.get(r))).size<starts.size);
        if(starts.size>1&&retry.length&&retry.length<=24){
          const sizes=[46,54,70,78];
          for(let offset=0;offset<retry.length;offset+=12){
            const batch=retry.slice(offset,offset+12);
            try{
              const readings=await recognize(batch.flatMap(r=>sizes.map(size=>({...scans.get(r),size}))));
              batch.forEach((r,i)=>{
                const votes=new Map();
                for(const value of [names.get(r)||'',...readings.slice(i*4,i*4+4)]){
                  const key=nameKey(value);
                  if(key.length>=2)votes.set(key,(votes.get(key)||0)+1);
                }
                for(const [key,n] of votes)if(n>=3)names.set(r,key);
              });
            }catch(error){warning=error.message;}
          }
        }
        if(!status.isConnected)return;
        ocr=names.size-text;
        const numbers=new Map();
        const locations=table.rows.map(r=>{
          const page=pageOf(r),row=(numbers.get(page)||0)+1;
          numbers.set(page,row);return {page,row};
        });
        const fields=table.rows.map((r,i)=>`<label>${t('att.name_at',locations[i])}<input form="att-temp" autocomplete="off" maxlength="80" value="${esc(names.get(r)||'')}"></label>`);
        status.innerHTML=`<p>${t('att.read_stats',{text,ocr,empty:fields.length-names.size})}</p><p class="warning-text">${esc(warning)} ${t('att.ocr_check')}</p><div class="att-name-warning" role="alert" hidden></div><div class="att-names-list">${fields.join('')}</div><button type="button" class="btn small" id="att-apply">${t('att.ocr_apply')}</button>`;
        const applyCodes=inputs=>{
          const codes=new Map();
          const occurrences=new Map();
          inputs.forEach((input,i)=>{
            const name=nameKey(input.value);
            // Preserve two separate participants with identical names on one roster.
            const key=JSON.stringify([startAt(locations[i].page),name]);
            const occurrence=occurrences.get(key)||0;
            occurrences.set(key,occurrence+1);
            const identity=name?JSON.stringify([name,occurrence]):'unread-'+i;
            if(!codes.has(identity))codes.set(identity,'P'+String(codes.size+1).padStart(3,'0'));
            table.rows[i].person_ref=codes.get(identity);
            editedPages.add(pageOf(table.rows[i]));
          });
          table.identities_verified=false;preparationDirty=true;
          modal.querySelectorAll('[data-att-key="person_ref"]').forEach(field=>{
            field.value=table.rows[Number(field.dataset.attRow)].person_ref;
          });
          renderSummary();
        };
        if(auto&&!names.size)throw Error(t('att.ocr_fail'));
        reviewNames(status,locations,inputs=>{if(auto)applyCodes(inputs);});
        if(auto){
          details.open=!!warning||names.size<locations.length||!status.querySelector('.att-name-warning').hidden;
          details.querySelector('summary').textContent=t('att.auto_names');
          $('#att-apply').hidden=true;
          status.querySelector('p.warning-text').textContent=[warning,t('att.auto_check')].filter(Boolean).join(' ');
        }else{
          $('#att-apply').onclick=()=>{
            applyCodes([...status.querySelectorAll('.att-names-list input')]);
            render();
            $('#attendance-body').closest('details').open=true;
          };
        }
      }catch(error){status.textContent=error.message;if(auto)details.open=true;}
      finally{button.disabled=false;fields.forEach(field=>field.disabled=false);}
    };
    button.onclick=()=>read();
    readAutomatically=async()=>{
      await detectColumns(true);
      if(status.isConnected)await read(true);
    };
  };
  const matchDateGroups=async()=>{
    if(!pdf||table.unique_count!=null||table.identities_verified||table.rows.some(r=>r.person_ref)||
       new Set(groupedPages().map(([page])=>startAt(page))).size<2||
       groupedPages().some(([page])=>rosterOf(page)!==page))return;
    table.identity_basis='identifier';
    $('#attendance-identity-basis').value='identifier';
    render();
    const panel=$('#attendance-form'),hint=$('#att-unique-hint');
    const controls=[...panel.querySelectorAll('input,select,button[type=submit],button[data-remove-row],button[data-remove-session],#attendance-add-row,#attendance-add-session,#att-reset')].filter(el=>!el.disabled);
    controls.forEach(el=>el.disabled=true);
    hint.textContent=t('att.ocr_busy');
    $('#att-unique-count').value='';
    try{await readAutomatically();}
    finally{
      if(panel.isConnected){
        controls.forEach(el=>el.disabled=false);
        hint.textContent=t('att.needs_check');
        renderSummary();
      }
    }
  };
  const render=()=>{
    layoutView();namesView();
    $('#attendance-sessions').innerHTML=table.sessions.map((s,i)=>`<div class="attendance-session"><label>${t('att.session')}<input data-session="${i}" data-session-key="label" maxlength="160" required value="${esc(s.label)}"></label><label>${t('att.date')}<input type="date" data-session="${i}" data-session-key="date" value="${esc(s.date)}"></label><button type="button" class="btn small" data-remove-session="${i}" aria-label="${t('att.remove_session')}" ${table.sessions.length===1?'disabled':''}>${icon('trash')}</button></div>`).join('');
    $('#attendance-head').innerHTML=`<tr><th>${t('att.row')}</th>${rowFields().map(k=>`<th>${t(fieldTitles[k])}</th>`).join('')}${table.sessions.map(s=>`<th>${esc(s.label)}</th>`).join('')}<th>${t('common.actions')}</th></tr>`;
    $('#attendance-body').innerHTML=table.rows.map((r,i)=>`<tr data-attendance-row-index="${i}" ${$('#attendance-only-unclear').checked&&!r.cells.some(c=>c.state==='unclear')?'hidden':''}><td>${i+1}${pdf?`<span class="subtext">${t('att.page_n',{n:r.cells.find(c=>c.state!=='not_applicable')?.page||1})}</span>`:''}</td>${rowFields().map(key=>`<td>${input(r,key,i)}</td>`).join('')}${r.cells.map((c,j)=>`<td><select ${mapped()&&c.state==='not_applicable'?'disabled':''} data-att-cell="${i}" data-session-index="${j}" aria-label="${esc(table.sessions[j].label)} · ${i+1}">${stateOptions(c.state)}</select></td>`).join('')}<td><button type="button" class="btn small" data-remove-row="${i}" aria-label="${t('att.remove_row')}">${icon('trash')}</button></td></tr>`).join('');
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
    if(el.id==='attendance-identity-basis'){
      if(el.value==='identifier')for(const [p,item] of Object.entries(table.page_layout))item.roster=Number(p);
      table.identity_basis=el.value;table.identities_verified=false;preparationDirty=true;render();return;
    }
    if(el.matches('[data-att-row],[data-att-cell],[data-session]')){
      table.identities_verified=false;
      if(el.matches('[data-att-row]'))editedPages.add(pageOf(table.rows[el.dataset.attRow]));
    }
    if(el.matches('[data-att-row]')){table.rows[el.dataset.attRow][el.dataset.attKey]=el.value;}
    else if(el.matches('[data-att-cell]')){editedPages.add(table.rows[el.dataset.attCell].cells[el.dataset.sessionIndex].page||1);table.rows[el.dataset.attCell].cells[el.dataset.sessionIndex].state=el.value;highlight(Number(el.dataset.attCell),Number(el.dataset.sessionIndex));}
    else if(el.matches('[data-session]')){table.sessions[el.dataset.session][el.dataset.sessionKey]=el.value;layoutView();table.columns_verified=false;$('#attendance-columns').checked=false;}
    else if(el.id==='attendance-columns')table.columns_verified=el.checked;
    else if(el.id==='attendance-identities')table.identities_verified=el.checked;
    else return;
    changed();
  });
  $('#attendance-only-unclear').onchange=render;
  const allowStructure=()=>{
    if(mapped()){toast(t('att.reset_layout'));return false;}
    table.identities_verified=false;table.page_layout={};return true;
  };
  $('#attendance-add-row').onclick=()=>{if(table.rows.length>=500||!allowStructure())return;table.rows.push({name:'',name_unclear:false,person_ref:'',participant_group:'',organization:'',cells:table.sessions.map(()=>({state:'unclear',bbox:[]}))});changed();render();};
  $('#attendance-add-session').onclick=()=>{if(table.sessions.length>=20||!allowStructure())return;table.sessions.push({label:t('att.session')+' '+(table.sessions.length+1),date:''});table.rows.forEach(r=>r.cells.push({state:'unclear',bbox:[]}));table.columns_verified=false;$('#attendance-columns').checked=false;changed();render();};
  $('#attendance-form').addEventListener('click',e=>{
    const b=e.target.closest('[data-remove-row],[data-remove-session]');if(!b)return;
    if(!allowStructure())return;
    if(b.hasAttribute('data-remove-row'))table.rows.splice(Number(b.dataset.removeRow),1);
    else{const i=Number(b.dataset.removeSession);table.sessions.splice(i,1);table.rows.forEach(r=>r.cells.splice(i,1));table.columns_verified=false;$('#attendance-columns').checked=false;}
    changed();render();
  });
  const headerRows=()=>Math.max(0,Math.min(5,Number($('#attendance-header')?.value)||0));
  const currentPage=()=>pdf?Number($('#attendance-page').value)||1:1;
  const onPage=(r,page)=>pageOf(r)===page;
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
    table.identities_verified=false;
    judgedPages.add(page);editedPages.delete(page);
    const used=r=>r.cells.reduce((n,c,i)=>c.state!=='not_applicable'?i+1:n,0);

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
    return grid?{grid,dark,canvas:pixels.canvas,selected:new Set(attPickColumns(grid,dark,headerRows())),url:angle?pixels.canvas.toDataURL('image/png'):null}:null;
  };
  // Group equal header sequences, independent of participant identity and page order.
  const applyHeaders=()=>{
    const groups=groupedPages(),sessions=[],layout={},offsets=new Map();
    for(const [p,rows] of groups){
      const headers=pages.get(p)?.headers;
      if(!headers||headers.length!==span(p,rows))return false;
      const key=JSON.stringify(headers.map(s=>s.label));
      if(!offsets.has(key)){
        if(sessions.some(s=>headers.some(h=>h.label===s.label))||sessions.length+headers.length>20)return false;
        offsets.set(key,sessions.length);sessions.push(...headers);
      }
      layout[p]={start:offsets.get(key),roster:p};
    }
    if(!sessions.length)return false;
    for(const [p,rows] of groups){
      const width=span(p,rows);
      for(const r of rows){
        const cells=r.cells.slice(0,width);
        r.cells=sessions.map((_,i)=>cells[i-layout[p].start]||{state:'not_applicable',bbox:[],page:p});
      }
    }
    table.sessions=sessions;table.page_layout=layout;
    return true;
  };
  // Judge every page (or only pages without rows), one after another, then show the total of all pages.
  let running=false;
  const judgeAll=async onlyEmpty=>{
    if(running||!visual)return;
    const previous=table.rows.length?structuredClone(table):null;
    const message=$('#attendance-message'),button=$('#attendance-detect');message.removeAttribute('role');
    if(previous&&!confirm(t('att.overwrite_all')))return;
    const oldPages=new Map(pages);
    pages.clear();judgedPages.clear();editedPages.clear();
    totalEntered=false;delete table.total_count;delete table.unique_count;table.page_layout={};table.rows=[];table.sessions=[{label:t('att.session'),date:''}];
    running=true;setButtonBusy(button,true);
    const failed=[];let done=0,datesRead=false;
    const controls=[...$('#attendance-form').querySelectorAll('button,input,select')].filter(el=>!el.disabled);
    controls.forEach(el=>el.disabled=true);
    try{
      if(pdf){try{pageCount=(await api(`/files/${file.id}/attendance-pages`)).page_count;}catch(_){}}
      for(let page=1;page<=pageCount;page++){
        if(onlyEmpty&&table.rows.some(r=>onPage(r,page)))continue;
        message.textContent=t('att.judging_page',{page,n:pageCount});
        let analysis=null;
        try{analysis=analyse(await loadImage(pageUrl(page)));}catch(_){}
        if(analysis&&pdf){
          try{
            const detected=await attReadHeaders(analysis,file.id,page,headerRows());
            if(detected){
              analysis.headers=detected.sessions;
              analysis.selected=new Set(detected.columns);
            }
          }catch(_){/* Keep manual column selection available without OCR. */}
          delete analysis.canvas;
        }
        if(!modal.contains(button))return;
        if(!analysis||!analysis.selected.size){failed.push(page);if(analysis)pages.set(page,analysis);continue;}
        pages.set(page,analysis);
        if(judgePage(page,false))done++;else failed.push(page);
        if(!modal.contains(button))return;
      }
      if(pdf&&done)datesRead=applyHeaders();
      if(previous&&(!done||failed.length||(pdf&&Object.values(previous.page_layout).some(v=>v.start>0)&&!datesRead))){
        Object.assign(table,previous);pages.clear();oldPages.forEach((v,k)=>pages.set(k,v));
        message.textContent=t('att.preserved');render();return;
      }
    }finally{
      running=false;controls.forEach(el=>el.disabled=false);
      if(button.isConnected)setButtonBusy(button,false);
    }
    changed();render();
    const rowList=$('#attendance-body').closest('details');if(rowList&&done)rowList.open=false;
    loadPage(currentPage());
    await matchDateGroups();
    if(!message.isConnected)return;
    message.textContent=[t('att.judged_pages',{n:done}),pdf&&!datesRead?t('att.check_headers'):'',failed.length?t('att.failed_pages',{pages:failed.join(', ')}):''].filter(Boolean).join(' ');
  };
  const rejudgeCurrent=()=>{
    if(running)return;
    if(mapped()){toast(t('att.reset_layout'));return;}
    const page=currentPage();
    if(!judgePage(page))return;
    changed();render();drawOverlay();
    $('#attendance-message').textContent=t('att.judged_page',{page});
  };
  $('#attendance-overlay')?.addEventListener('click',e=>{
    const b=e.target.closest('[data-att-col]'),local=pages.get(currentPage());if(!b||!local)return;
    const c=Number(b.dataset.attCol);
    if(mapped()){toast(t('att.reset_layout'));return;}
    if(running)return;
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

  $('#attendance-form').onsubmit=async e=>{
    e.preventDefault();const exporting=e.submitter?.hasAttribute('data-attendance-export');
    await formSubmit(e.target,async()=>{

      activity=await api(`/files/${file.id}/preparation`,'PATCH',{purpose:'attendance',revision,publish_attendance:!!exporting,review_status:exporting?'confirmed':'pending_review',
        payload:{text:data.text||'',location:data.location||'',attendance_rows:[],survey_rows:[],attendance_table:table}});
      revision=activity.files.find(f=>f.id===file.id).preparation.revision;preparationDirty=false;
      modal.close();renderWorkspace();toast(t(exporting?(updating?'att.updated':'att.created'):'att.saved'));
    });
  };
  render();
  mountFilePurpose(file,'attendance');
  if(visual&&!table.rows.length)judgeAll(true);
  else matchDateGroups();
};
const attendanceBaseDetail=evidenceDetail;
evidenceDetail=function(file){
  attendanceBaseDetail(file);
  if(filePurpose(file)!=='attendance')return;
  const stats=file.preparation?.participation_summary;
  const button=modal.querySelector('[data-impact="prepare"]');if(button)button.textContent=t('common.edit');
  if(!stats)return;
  modal.querySelector('.drawer-status').insertAdjacentHTML('afterend',`<section class="attendance-total"><strong>${t('att.total',{n:stats.participant_attendances})}</strong><span>${stats.unique_participants===null?t('att.unique_unknown'):t('att.unique',{n:stats.unique_participants})}</span>${stats.unique_needs_review?`<span>${t('att.needs_check')}</span>`:''}${stats.needs_review?`<span>${t('att.pending',{n:stats.needs_review})}</span>`:''}</section>`);
};
