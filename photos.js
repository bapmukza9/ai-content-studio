'use strict';
let photoMode='commons',photoDocumentId=null,photoSelections=new Map(),addingPhotos=false;
let pastedPhoto=null;
const selectionBar=document.createElement('div');selectionBar.className='photo-selection-bar';
selectionBar.innerHTML='<span id="photoSelectionCount">선택한 사진 0장</span><button id="addSelectedPhotos" class="primary" disabled>선택한 사진 넣기</button>';
document.getElementById('photoDialog').append(selectionBar);
function selectionStatus(){const count=photoSelections.size;$('photoSelectionCount').textContent=`선택 ${count}장 · 글에 추가한 사진 ${state.doc?.images?.length||0}/8장`;$('addSelectedPhotos').disabled=addingPhotos||!count;$('addSelectedPhotos').textContent=addingPhotos?'사진을 추가하고 있어요…':`선택한 사진 ${count}장 넣기`;}
const baseRenderDoc=renderDoc;
renderDoc=function(){baseRenderDoc();state.doc.images=state.doc.images||[];state.doc.presentation={theme:state.doc.presentation?.theme||'mint',align:'left',font_size:16};renderTemplateFields();$('blogTheme').value=state.doc.presentation.theme;$('blogAlign').value=state.doc.presentation.align;$('blogSize').value=String(state.doc.presentation.font_size);$('editorForm').classList.add('hidden');$('togglePreview').textContent='본문 편집';renderPhotos();renderBlogPreview();};
const standaloneLink=document.createElement('a');standaloneLink.className='button quiet';standaloneLink.textContent='글만 보기 ↗';standaloneLink.target='_blank';standaloneLink.rel='noopener noreferrer';document.querySelector('.photo-toolbar').append(standaloneLink);
const photosZip=document.createElement('button');photosZip.className='text-button';photosZip.textContent='사진 묶음 ZIP ↓';photosZip.onclick=()=>download('zip');document.querySelector('.download-row').append(photosZip);
const photosPostingNote=document.createElement('p');photosPostingNote.className='subtle';photosPostingNote.textContent='본문 복사에는 사진 파일이 포함되지 않습니다. HTML은 사진을 포함하며, 사진 묶음 ZIP은 네이버에 첨부할 파일과 출처 기록을 함께 제공합니다.';$('step4').append(photosPostingNote);
function presentation(){state.doc.presentation={theme:$('blogTheme').value,align:$('blogAlign').value,font_size:Number($('blogSize').value)};dirty();}
function positionOptions(selected){return `<option value="-1" ${selected===-1?'selected':''}>제목 아래 · 첫 사진</option>`+state.doc.article.sections.map((s,i)=>`<option value="${i}" ${selected===i?'selected':''}>${i+1}. ${esc(s.heading||'문단')} 뒤</option>`).join('');}
function renderPhotos(){$('photoCount').textContent=state.doc.images.length+'장';$('attachedPhotos').replaceChildren();state.doc.images.forEach((image,i)=>{const row=document.createElement('div');row.className='attached-photo';row.innerHTML=`<img src="/media/${esc(image.asset_id)}" alt="${esc(image.alt)}"><div><label for="photoPosition${i}">삽입 위치</label><select id="photoPosition${i}">${positionOptions(image.after)}</select><label for="photoCaption${i}">사진 설명</label><input id="photoCaption${i}" maxlength="300" placeholder="예: 기사에 사용된 자료 사진 · 당시 현장 사진이 아님" value="${esc(image.caption)}"><label>사진 종류<select class="photo-role"><option value="direct">이 사건·장면과 직접 관련</option><option value="person">인물 자료사진</option><option value="place">실제 관련 장소</option></select></label><label class="check-label"><input class="photo-relevance" type="checkbox" ${image.relevance_confirmed?'checked':''}>본문의 인물·사건·장소와 직접 관련됨을 확인</label><p class="subtle">${esc(image.credit||'')} · ${esc(image.license||'')}</p></div><button class="quiet" aria-label="사진 ${i+1} 삭제">삭제</button>`;row.querySelector('select').onchange=e=>{image.after=Number(e.target.value);dirty();};row.querySelector('input').oninput=e=>{image.caption=e.target.value;dirty();};row.querySelector('.photo-role').value=image.role||'person';row.querySelector('.photo-role').onchange=e=>{image.role=e.target.value;dirty();};row.querySelector('.photo-relevance').onchange=e=>{image.relevance_confirmed=e.target.checked;dirty();};row.querySelector('button').onclick=()=>{state.doc.images.splice(i,1);renderPhotos();dirty();};$('attachedPhotos').append(row);});}
let previewTimer,previewSequence=0;
function renderTemplateFields(){
 $('templateFields')?.remove();const a=state.doc.article;if(!('intro' in a))return;
 const box=document.createElement('div');box.id='templateFields';
 box.innerHTML=`<label for="introInput">도입부 · 2~4문장</label><textarea id="introInput" rows="4">${esc(a.intro)}</textarea><label for="summaryInput">핵심만 보면 · 한 줄에 한 항목, 3줄</label><textarea id="summaryInput" rows="3">${esc(a.summary.map(s=>s.text).join('\n'))}</textarea><label for="conclusionInput">마무리 · 2~3문장</label><textarea id="conclusionInput" rows="3">${esc(a.conclusion)}</textarea><label for="categoryInput">주제 카테고리</label><select id="categoryInput">${['연예·방송','스포츠','생활정보','IT·테크','경제·정책','화제·이슈'].map(c=>`<option ${a.category===c?'selected':''}>${c}</option>`).join('')}</select><label for="tagsInput">관련 태그 · 쉼표로 구분, 5~8개</label><input id="tagsInput" value="${esc(a.tags.join(', '))}"><p class="subtle">도입 → 핵심 요약 → 사건·장면·배경 → 마무리 → 출처 순서로 반영됩니다.</p>`;
 box.querySelectorAll('input,textarea,select').forEach(e=>e.oninput=dirty);$('editorForm').append(box);
}
function templateFields(){
 const a=state.doc.article;if(!$('introInput'))return {};
 const lines=$('summaryInput').value.split('\n').map(s=>s.trim()).filter(Boolean);
 return {intro:$('introInput').value,conclusion:$('conclusionInput').value,
  summary:lines.map((text,i)=>({text,evidence:a.summary[i]?.evidence||[]})),category:$('categoryInput').value,
  tags:$('tagsInput').value.split(',').map(s=>s.trim()).filter(Boolean),emphasis:a.emphasis||[]};
}
function renderBlogPreview(){
 if(!state.doc)return;const d=state.doc;
 standaloneLink.href='/api/preview/'+d.id;standaloneLink.onclick=e=>{if(state.dirty){e.preventDefault();notify('수정한 내용을 먼저 저장하세요.',true);}};
 $('preview').className='article-preview post-template';$('preview').style.textAlign='left';$('preview').style.fontSize='16px';
 const stamp=++previewSequence;clearTimeout(previewTimer);
 previewTimer=setTimeout(async()=>{try{const result=await api('document/preview',currentEdit());
 if(stamp!==previewSequence||state.doc?.id!==d.id)return;
 $('preview').innerHTML=result.fragment;
 }catch(e){if(stamp===previewSequence)notify('미리보기: '+e.message,true);}},180);
}

function photoMessage(text,error=false){$('photoMessage').textContent=text;$('photoMessage').className=error?'error-text':'subtle';if(photoMode==='url'){$('urlMessage').textContent=text;$('urlMessage').className=error?'error-text':'subtle';}if(photoMode==='manual'){$('uploadMessage').textContent=text;$('uploadMessage').className=error?'error-text':'subtle';}}
let photoKeyword='';
let photoQueries={},photoViewVersion=0,photoRequestVersion=0,aiGenerating=false;
const PHOTO_MODES=['gongu','ai','commons','news','manual','url'];
const PHOTO_HELP={gongu:'✓ 공유마당에서 공공누리 제1유형(출처표시 · 상업적 이용 가능)이 확인된 사진만 보여줘요.',
 ai:'입력한 설명을 그대로 사용합니다. 비워두면 글의 키워드로 생성합니다. 원하는 사진 스타일도 함께 입력할 수 있어요.',
 commons:'✓ CC 라이선스 사진이에요. 한국어 결과가 적으면 인물·장소의 영문 이름으로 검색해 보세요.',
 news:'⚠ 저작권 위험: 기사 사진은 출처를 표시해도 허락 없이 쓰면 침해가 될 수 있어요. 가능하면 공공누리·AI 사진을 쓰세요.'};

function imagePolicy(doc){const text=doc.keyword+' '+doc.article.title;
 if(/사고|사망|숨져|숨진|화재|폭발|살해|살인|흉기|체포|구속|기소|재판|판결|성폭|폭행|실종|추락|붕괴|지진|참사|피해자|용의자|피의자|전쟁|공습|테러|투신|학대/.test(text))return {mode:'avoid',label:'사건·사고 주제 · AI 현장 이미지는 실제 장면으로 오인될 수 있어 쓰지 마세요. 공공누리 사진이나 사진 없이 게시를 권장해요.'};
 if(['연예·방송','스포츠'].includes(doc.article.category))return {mode:'real',label:'인물·현장 사진이 중요한 주제예요. AI 사진으로 대체하기 어렵고, 기사 사진은 저작권 위험이 있어요.'};
 return {mode:'ai',label:'AI 사진으로 대체 가능한 주제예요. 기사 사진 없이 AI 사진 만들기를 이용하세요.'};}
function photoTab(mode,rememberQuery=true){disarmPaid();if(rememberQuery)photoQueries[photoMode]=$('photoQuery').value;photoViewVersion++;photoMode=mode;$('photoGallery').replaceChildren();$('searchPhotos').disabled=mode==='ai'&&aiGenerating;$('galleryPane').classList.toggle('hidden',mode==='manual'||mode==='url');$('urlPane').classList.toggle('hidden',mode!=='url');$('manualPane').classList.toggle('hidden',mode!=='manual');PHOTO_MODES.forEach(m=>$(m+'Tab').classList.toggle('active',mode===m));$('photoQuery').classList.toggle('hidden',mode==='news');
 $('photoQuery').value=photoQueries[mode]??(mode==='ai'?'':photoKeyword);$('photoQuery').placeholder=mode==='ai'?'만들 이미지 설명 (비우면 키워드 사용)':'예: 소녀시대 유리 · Kwon Yuri';
 $('searchPhotos').textContent=mode==='news'?'관련 뉴스 사진 불러오기':mode==='ai'?'AI 사진 만들기':'사진 불러오기';$('aiImageOptions').classList.toggle('hidden',mode!=='ai');if(mode==='ai')updateAiImageMethod();if(PHOTO_HELP[mode])photoMessage(mode==='ai'&&aiGenerating?'이전에 요청한 AI 이미지를 생성 중입니다. 완료 후 다시 생성할 수 있어요.':PHOTO_HELP[mode]);}
function openPhotos(){if(!state.doc||addingPhotos)return;photoQueries[photoMode]=$('photoQuery').value;if(photoDocumentId!==state.doc.id){photoQueries={};$('photoQuery').value='';pastedPhoto=null;$('photoFile').value='';$('uploadMessage').textContent='';}photoDocumentId=state.doc.id;photoSelections.clear();selectionStatus();$('photoGallery').replaceChildren();const q=state.doc.article.image_plan?.person||state.doc.article.image_plan?.direct||state.doc.keyword;photoKeyword=q;$('googleImages').href='https://www.google.com/search?tbm=isch&q='+encodeURIComponent(q);$('naverImages').href='https://search.naver.com/search.naver?where=image&query='+encodeURIComponent(q);
 const policy=imagePolicy(state.doc);$('imagePolicyNote').textContent='이 글의 사진 판단 · '+policy.label;$('imagePolicyNote').className='image-policy '+policy.mode;
 photoTab(policy.mode==='ai'?'ai':'gongu',false);$('photoDialog').showModal();if(photoMode!=='ai')photoSearch();}
// 15초 내 재클릭 시 유료 생성

let paidArmedUntil=0;
function disarmPaid(){paidArmedUntil=0;}
function updateAiImageMethod(){disarmPaid();const paid=$('aiImageMethod').value==='paid';$('aiImagePaidOptions').classList.toggle('hidden',!paid);$('aiImageMethodNote').textContent=paid?'선택한 모델로 1장을 생성합니다. 쇼츠와 같은 OpenAI 키를 사용하며 자동 재시도하지 않습니다.':'쇼츠와 같은 Stable Diffusion 1.5 모델을 로컬에서 사용합니다. 이미지 생성 API 비용은 없고 GPU가 필요합니다. 입력한 설명을 그대로 모델에 전달합니다.';if(photoMode==='ai')$('searchPhotos').textContent=paid?'유료 AI 사진 만들기':'무료 AI 사진 만들기';}
$('aiImageModel').innerHTML=window.imagePricing.options;
$('aiImageCost').innerHTML=window.imagePricing.html;
$('aiImageMethod').onchange=updateAiImageMethod;
$('aiImageModel').onchange=updateAiImageMethod;
$('photoQuery').addEventListener('input',disarmPaid);
async function photoSearch(){
 if(photoMode==='ai'&&aiGenerating)return photoMessage('AI 이미지 생성 중입니다. 완료 후 다시 실행하세요.',true);
 const aiMethod=$('aiImageMethod').value;
 if(photoMode==='ai'&&aiMethod==='paid'){
  if(Date.now()>paidArmedUntil){paidArmedUntil=Date.now()+15000;$('searchPhotos').textContent='비용 확인 · 한 번 더 누르면 생성';
   photoMessage('⚠ OpenAI 유료 이미지 1장을 만듭니다. 쇼츠와 같은 API 키로 비용이 발생해요. 계속하려면 15초 안에 버튼을 한 번 더 누르세요.',true);
   setTimeout(()=>{if(paidArmedUntil&&Date.now()>paidArmedUntil){disarmPaid();updateAiImageMethod();}},15500);return;}
  disarmPaid();
 }
 const button=$('searchPhotos'),mode=photoMode,documentId=photoDocumentId,viewVersion=photoViewVersion,requestVersion=++photoRequestVersion,query=$('photoQuery').value;photoQueries[mode]=query;if(mode==='ai')aiGenerating=true;button.disabled=true;$('photoGallery').replaceChildren();photoMessage(mode==='ai'?(aiMethod==='paid'?'OpenAI 유료 이미지를 만들고 있어요…':'무료 로컬 이미지를 만들고 있어요… (처음에는 모델을 불러오느라 1분 정도 걸려요)'):'관련 사진을 불러오고 있어요…');
 const endpoint={news:'media/news',commons:'media/commons',gongu:'media/gongu',ai:'media/ai'}[mode];
 const body=mode==='news'?{id:documentId}:mode==='ai'?{id:documentId,prompt:query,method:aiMethod,image_model:$('aiImageModel').value}:{query};
 const current=()=>photoMode===mode&&photoDocumentId===documentId&&photoViewVersion===viewVersion&&photoRequestVersion===requestVersion;
 try{const data=await api(endpoint,body);
  if(!current())return;
  photoMessage(data.images.length?`${data.images.length}장 · ${data.notes}`:'찾은 사진이 없습니다. 다른 검색어를 쓰거나 검색·직접 추가를 이용하세요.');
  data.images.forEach(item=>{
   const card=document.createElement('div');card.className='photo-choice';
   card.innerHTML=`<div class="photo-thumb"><img src="/media/${esc(item.id)}" alt="${esc(item.title)}" loading="lazy"></div><div class="photo-detail"><span class="rights-badge ${esc(item.rights_level||'check')}">${esc(item.rights_label||'사용 조건 확인 필요')}</span><strong>${esc(item.title)}</strong><p>${esc(item.credit)} · ${esc(item.license)}</p>${item.source_url?`<a href="${esc(item.source_url)}" target="_blank" rel="noopener noreferrer">사진 원문 확인 ↗</a>`:''}${item.reusable||item.provider==='news'?'':`<label class="check-label"><input type="checkbox">이 사진을 사용할 권한을 확인했습니다.</label>`}<button class="quiet" aria-pressed="false">사진 선택</button></div>`;
   const b=card.querySelector('button'),rights=card.querySelector('input');
   function paint(){const selected=photoSelections.has(item.id);b.textContent=selected?'선택됨 ✓':'사진 선택';b.setAttribute('aria-pressed',String(selected));card.classList.toggle('selected',selected);}
   if(rights){rights.checked=photoSelections.has(item.id);rights.onchange=()=>{if(!rights.checked){photoSelections.delete(item.id);paint();selectionStatus();}};}
   card.querySelector('img').onerror=e=>{e.target.style.display='none';card.querySelector('.photo-thumb').textContent='미리보기를 불러올 수 없어요. 사진 원문을 확인하세요.';};
   b.onclick=()=>{if(addingPhotos)return;if(photoSelections.has(item.id))photoSelections.delete(item.id);else{
    if(state.doc.images.some(p=>p.asset_id===item.id))return photoMessage('이미 본문에 추가한 사진입니다.',true);
    if(!item.reusable&&item.provider!=='news'&&!rights.checked)return photoMessage('원문의 이용 조건 또는 별도 허가를 확인한 뒤 선택하세요.',true);
    if(photoSelections.size+state.doc.images.length>=8)return photoMessage('사진은 글당 8장까지 넣을 수 있어요.',true);
    photoSelections.set(item.id,{...item,confirmed:item.provider==='news'?false:true});
    if(item.rights_level==='risk')photoMessage('⚠ 저작권 위험 사진을 선택했어요. 언론사 허락 없이 쓰면 침해가 될 수 있습니다.',true);
   }paint();selectionStatus();};paint();$('photoGallery').append(card);
  });
 }catch(e){if(current())photoMessage(e.message,true);}finally{if(mode==='ai')aiGenerating=false;if(current()){button.disabled=false;if(mode==='ai')updateAiImageMethod();}else if(mode==='ai'&&photoMode==='ai'){button.disabled=false;updateAiImageMethod();photoMessage('이전 요청의 생성이 끝났습니다. 현재 입력한 설명으로 새로 생성하세요.');}}
}
function attachPhoto(image,{keepOpen=false,role='direct'}={}){
 if(state.doc.id!==photoDocumentId)throw Error('다른 글이 열려 있습니다. 사진 선택창을 다시 열어주세요.');
 if(state.doc.images.some(p=>p.asset_id===image.asset_id))return;
 if(state.doc.images.length>=8)throw Error('사진은 8장까지 추가할 수 있습니다.');
 image.role=role;image.relevance_confirmed=true;
 image.after=state.doc.images.length?(state.doc.images.length-1)%state.doc.article.sections.length:-1;
 state.doc.images.push(image);renderPhotos();$('photoSettings').open=true;dirty();selectionStatus();
 if(!keepOpen){$('photoDialog').close();notify('사진을 추가했습니다. 위치와 설명을 확인하고 수정 저장을 눌러주세요.');}
}
async function addSelectedPhotos(){
 if(addingPhotos)return;addingPhotos=true;selectionStatus();let added=0,failures=[];
 try{for(const item of Array.from(photoSelections.values())){
  try{if(!photoSelections.has(item.id))continue;photoMessage(`사진 ${added+1}장째 추가 중…`);const result=await api('media/import',{id:item.id,confirmed:item.confirmed});
   if(!photoSelections.has(item.id))continue;
   if(item.description)result.image.caption=item.description.replace(/^\[[^\]]+\]\s*/,'').replace(/\s*(?:[/／]\s*사진\s*[=:]|\(사진\s*[=:]|photo@|\*재판매).*$/,'').trim();
   attachPhoto(result.image,{keepOpen:true,role:item.provider==='commons'?'person':'direct'});photoSelections.delete(item.id);added++;selectionStatus();
  }catch(e){failures.push(e.message);}
 }if(!failures.length)$('photoDialog').close();else photoMessage(failures[0],true);
 notify(`${added}장 추가했어요. 본문 위치와 설명을 확인한 뒤 수정 저장을 눌러주세요.`+(failures.length?` ${failures.length}장은 추가하지 못했어요.`:''),!!failures.length);
 }finally{addingPhotos=false;selectionStatus();}
}
$('addSelectedPhotos').onclick=addSelectedPhotos;
async function uploadPhoto(){
 if(addingPhotos)return;
 const file=pastedPhoto||$('photoFile').files[0];
 if(!file)return photoMessage('사진을 붙여넣거나 파일을 선택하세요.',true);
 const name=pastedPhoto?'붙여넣은 사진':file.name;
 if(!$('uploadRights').checked)return photoMessage('「'+name+'」 선택됨 · 위의 사용 권한 체크를 하면 사진이 추가됩니다.',true);
 if(file.size>8*1024*1024)return photoMessage('사진은 8MB 이하로 추가하세요.',true);
 if(state.doc.images.length>=8)return photoMessage('사진은 글당 8장까지 넣을 수 있어요.',true);
 const controls=['photoFile','photoPaste','uploadRights','uploadPhotoButton'].map($);
 addingPhotos=true;selectionStatus();controls.forEach(control=>{control.disabled=true;});
 photoMessage('「'+name+'」 본문에 추가하고 있어요…');
 try{
  const data=await new Promise((resolve,reject)=>{
   const reader=new FileReader();
   reader.onload=()=>resolve(reader.result.split(',')[1]);
   reader.onerror=()=>reject(Error('사진 파일을 읽지 못했습니다.'));
   reader.readAsDataURL(file);
  });
  const result=await api('media/upload',{name,data,confirmed:true});
  if(state.doc.id!==photoDocumentId)throw Error('다른 글이 열려 있습니다. 사진 선택창을 다시 열어주세요.');
  const duplicate=state.doc.images.some(image=>image.asset_id===result.image.asset_id);
  if(!duplicate)attachPhoto(result.image);
  pastedPhoto=null;$('photoFile').value='';
  photoMessage(duplicate?'이미 본문에 첨부한 사진입니다.':'사진을 추가했습니다.');
 }catch(e){
  photoMessage(e.message+' 선택한 사진은 유지됩니다. 사진 본문에 넣기를 눌러 다시 시도하세요.',true);
 }finally{
  addingPhotos=false;selectionStatus();controls.forEach(control=>{control.disabled=false;});
 }
}
const uploadStatus=document.createElement('p');uploadStatus.id='uploadMessage';uploadStatus.className='subtle';uploadStatus.setAttribute('aria-live','polite');
const uploadButton=document.createElement('button');uploadButton.id='uploadPhotoButton';uploadButton.className='primary';uploadButton.textContent='사진 본문에 넣기';uploadButton.type='button';uploadButton.onclick=uploadPhoto;
document.querySelector('.upload-box').append(uploadStatus,uploadButton);
$('photoPaste').onpaste=event=>{
 event.preventDefault();
 if(addingPhotos)return;
 const files=Array.from(event.clipboardData?.files||[]);
 if(!files.length){
  for(const item of Array.from(event.clipboardData?.items||[])){
   if(item.kind==='file')files.push(item.getAsFile());
  }
 }
 const image=files.find(file=>/^image\/(jpeg|png|webp)$/i.test(file?.type||''));
 if(!image)return photoMessage('복사한 JPG, PNG 또는 WebP 이미지를 붙여넣으세요. 주소는 ‘이미지 주소로 추가’에서 입력할 수 있어요.',true);
 pastedPhoto=image;
 $('photoFile').value='';
 return uploadPhoto();
};
$('uploadRights').onchange=()=>{if($('uploadRights').checked&&(pastedPhoto||$('photoFile').files[0]))return uploadPhoto();};
$('openPhotos').onclick=openPhotos;$('closePhotos').onclick=()=>{if(!addingPhotos)$('photoDialog').close();};$('commonsTab').onclick=()=>{photoTab('commons');photoSearch();};$('gonguTab').onclick=()=>{photoTab('gongu');photoSearch();};$('aiTab').onclick=()=>photoTab('ai');$('newsTab').onclick=()=>{photoTab('news');photoSearch();};$('manualTab').onclick=()=>{photoTab('manual');$('photoPaste').focus();};$('urlTab').onclick=()=>{photoTab('url');photoMessage('이미지 주소를 붙여넣고 사용 권한을 체크하면 본문에 자동으로 추가됩니다.');};$('searchPhotos').onclick=photoSearch;$('photoFile').onchange=()=>{if($('photoFile').files[0]){pastedPhoto=null;return uploadPhoto();}};$('blogTheme').onchange=presentation;$('blogAlign').onchange=presentation;$('blogSize').onchange=presentation;
$('togglePreview').onclick=()=>{const hidden=$('editorForm').classList.toggle('hidden');$('togglePreview').textContent=hidden?'본문 편집':'본문 편집 접기';renderBlogPreview();};
async function addDirectPhoto(){
 if(addingPhotos)return;
 const address=$('imageUrl').value.trim();if(!address)return photoMessage('이미지 파일 주소를 입력하세요.',true);
 try{const u=new URL(address);if(!['http:','https:'].includes(u.protocol))throw Error();}catch{return photoMessage('http 또는 https 이미지 주소를 입력하세요.',true);}
 if(!$('directRights').checked)return photoMessage('주소가 입력됐습니다. 사용 권한 체크 후 자동으로 추가됩니다.');
 const b=$('addImageUrl');b.disabled=true;addingPhotos=true;selectionStatus();photoMessage('이미지 주소에서 사진을 다운로드하고 있어요…');
 try{const result=await api('media/direct',{image_url:address,source_url:$('imageSource').value.trim(),credit:$('imageCredit').value,confirmed:true,title:state.doc.keyword+' 관련 사진'});attachPhoto(result.image);$('imageUrl').value='';}
 catch(e){photoMessage(e.message+' 주소를 확인한 뒤 추가 버튼으로 다시 시도하세요.',true);}
 finally{b.disabled=false;addingPhotos=false;selectionStatus();}
}
$('addImageUrl').onclick=addDirectPhoto;
$('imageUrl').onchange=()=>{if($('imageUrl').value.trim())return addDirectPhoto();};
$('imageUrl').addEventListener('paste',()=>setTimeout(()=>{if($('imageUrl').value.trim())addDirectPhoto();},0));
$('directRights').onchange=()=>{if($('directRights').checked&&$('imageUrl').value.trim())return addDirectPhoto();};
$('polish').onclick=()=>action(async()=>{if(state.dirty)throw Error('사진과 수정한 내용을 먼저 저장하세요.');const id=state.doc.id;$('step3').inert=true;notify('출처에 없는 내용을 추가하지 않고 문체를 다듬고 있어요.');try{const result=await documentApi('document/polish',{id,revision:state.doc.revision});if(state.doc.id===id){state.doc=result.document;renderDoc();}await refresh();notify('문체를 다듬어 저장했습니다. 사실관계를 다시 확인하세요.');}finally{$('step3').inert=false;}});
