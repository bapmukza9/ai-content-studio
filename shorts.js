(() => {
 'use strict';
 const el=id=>document.getElementById(id),csrf=document.querySelector('meta[name="local-token"]').content;
 const ss={project:null,step:1,busy:false,dirty:false,job:null,polling:false,ready:null,library:[],trash:false};
 const names={script:'AI 대본 생성',tts:'음성 생성',image:'이미지 생성',video:'영상 생성',subtitle:'자막 미리보기 생성'};
 const safe=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const running=()=>ss.busy||ss.job&&['queued','running'].includes(ss.job.state);
 const url=role=>`/api/shorts/assets/${ss.project.id}/${role}?v=${ss.project.revision}`;
 async function api(path,payload){const r=await fetch('/api/shorts/'+path,payload===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Local-Token':csrf},body:JSON.stringify(payload)});const data=await r.json();if(!r.ok)throw Error(data.error||'쇼츠 작업을 완료하지 못했습니다.');return data;}
 function message(text,error=false){el('shortsFlash').textContent=text;el('shortsFlash').className='flash'+(error?' error':'');}
 function lock(){const busy=!!running();document.querySelectorAll('#shortsApp [data-shorts-action],#shortsSave,#shortsNew,#shortsManualScript,#shortsReference,#shortsName,#shortsDescription,#shortsScript,#shortsTrashToggle,[data-delete]').forEach(x=>x.disabled=busy);}
 async function action(fn){if(running())return message('생성 중입니다. 완료 후 다음 작업을 진행하세요.');ss.busy=true;lock();try{await fn();}catch(e){message(e.message,true);}finally{ss.busy=false;lock();}}
 function showStep(n){ss.step=n;document.querySelectorAll('[data-shorts-panel]').forEach(x=>x.classList.toggle('hidden',Number(x.dataset.shortsPanel)!==n));document.querySelectorAll('#shortsSteps [data-shorts-step]').forEach(x=>x.classList.toggle('active',Number(x.dataset.shortsStep)===n));renderAssets();}
 function changed(){ss.dirty=true;el('shortsSaveState').textContent='수정 중 · 저장하면 보관함에 반영됩니다.';el('shortsScriptCount').textContent=el('shortsScript').value.length+'자';el('shortsPreviewName').textContent=el('shortsName').value||'새로운 상품 이야기';el('shortsCanvasCaption').textContent=el('shortsScript').value.slice(0,50);}
 function remember(){try{localStorage.setItem('studioShortsProject',ss.project.id);}catch{}}
 async function save(){const payload={name:el('shortsName').value,description:el('shortsDescription').value,script:el('shortsScript').value};if(ss.project)Object.assign(payload,{id:ss.project.id,revision:ss.project.revision});ss.project=(await api('save',payload)).project;ss.dirty=false;remember();renderAssets();return ss.project;}
 function fill(p){ss.project=p;ss.dirty=false;el('shortsName').value=p.name;el('shortsDescription').value=p.description;el('shortsScript').value=p.script;remember();renderAssets();}
 function media(id,role){const node=el(id),present=!!ss.project?.assets[role];node.classList.toggle('hidden',!present);if(present){const source=url(role);if(node.getAttribute('src')!==source)node.src=source;}else{node.removeAttribute('src');if(node.tagName==='AUDIO'||node.tagName==='VIDEO')node.load();}}
 function renderAssets(){
  const p=ss.project,a=p?.assets||{};el('shortsProjectName').textContent=p?.name||'새 쇼츠 프로젝트';
  if(!ss.dirty)el('shortsSaveState').textContent=p?'저장됨': '상품을 입력하고 작업을 시작하세요.';
  if(!ss.dirty&&p)el('shortsSaveState').textContent='저장됨 · '+new Date(p.updated_at).toLocaleString('ko-KR');
  el('shortsScriptCount').textContent=el('shortsScript').value.length+'자';el('shortsPreviewName').textContent=el('shortsName').value||'새로운 상품 이야기';
  el('shortsCanvasCaption').textContent=el('shortsScript').value.slice(0,50);
  media('shortsAudio','audio');media('shortsImage','image');media('shortsSubtitle','subtitle');media('shortsVideo','video');
  el('shortsImageResult').classList.toggle('hidden',!a.image);
  const canvas=el('shortsCanvasImage'),role=a.image?'image':a.reference?'reference':null;canvas.classList.toggle('hidden',!role);el('shortsCanvasPlaceholder').classList.toggle('hidden',!!role);if(role)canvas.src=url(role);else canvas.removeAttribute('src');
  el('shortsChecklist').innerHTML=[['상품 정보',!!p],['영상 대본',!!p?.script],['성우 음성',!!a.audio],['장면 이미지',!!a.image],['완성 영상',!!a.video]].map(([label,done])=>`<div><span>${label}</span><span class="${done?'done':''}">${done?'✓ 준비됨':'준비 전'}</span></div>`).join('');
  el('shortsCompletion').textContent=a.video?'음성·영상·자막이 합쳐진 결과입니다. 재생해서 확인한 뒤 다운로드하세요.':'영상 생성이 완료되면 이곳에서 재생하고 다운로드할 수 있습니다.';
  el('shortsDownloads').replaceChildren();for(const [role,label] of [['video','완성 영상 MP4 ↓'],['subtitle','자막 미리보기 MP4 ↓'],['audio','음성 MP3 ↓'],['image','이미지 ↓']])if(a[role]){const link=document.createElement('a');link.className=role==='video'?'button primary':'button quiet';link.href=`/api/shorts/assets/${p.id}/${role}?download=1`;link.textContent=label;el('shortsDownloads').append(link);}
 }
 async function start(stage,method='paid'){
  await save();ss.job=(await api('start',{id:ss.project.id,revision:ss.project.revision,stage,method,image_model:el('shortsImageModel').value})).job;renderJob();message(names[stage]+'을 시작했습니다. 플랫폼을 전환해도 작업은 이어집니다.');
 }
 function renderJob(){const j=ss.job;el('shortsJobPanel').classList.toggle('hidden',!j);if(!j)return;el('shortsJobTitle').textContent=names[j.stage]+' · '+({queued:'대기 중',running:'생성 중',completed:'완료',failed:'실패',interrupted:'중단됨'}[j.state]||j.state);el('shortsJobMotion').classList.toggle('done',!['queued','running'].includes(j.state));el('shortsJobDetail').textContent=['queued','running'].includes(j.state)?'완료될 때까지 서버를 열어두세요. 작업 결과는 쇼츠 보관함에 저장됩니다.':'작업 결과와 입력 자료는 쇼츠 보관함에서 이어서 확인할 수 있습니다.';el('shortsJobError').textContent=j.error||'';lock();}
 async function poll(){
  if(ss.polling)return;ss.polling=true;
  try{const [jlist,ready]=await Promise.all([api('jobs'),api('status')]);ss.ready=ready;const previous=ss.job,latest=ready.active||jlist.jobs.find(j=>j.project_id===ss.project?.id);
   if(latest){ss.job=latest;renderJob();if(latest.state==='completed'&&latest.project_id===ss.project?.id&&(previous?.state!=='completed'||previous.id!==latest.id)){fill((await api('project/'+ss.project.id)).project);showStep({script:2,tts:2,image:3,video:5,subtitle:4}[latest.stage]);message(names[latest.stage]+'이 완료됐습니다. 결과를 확인하세요.');}}
   if(!ready.runtime_ready)message('쇼츠 실행 환경을 준비해야 합니다. setup-shorts.ps1을 실행하세요.',true);
  }catch(e){if(document.body.dataset.studio==='shorts')message(e.message,true);}finally{ss.polling=false;}
 }
 async function library(){ss.library=(await api(ss.trash?'trash':'projects')).projects;el('shortsTrashToggle').textContent=ss.trash?'← 보관함':'휴지통';el('shortsLibrary').replaceChildren();if(!ss.library.length){el('shortsLibrary').innerHTML=ss.trash?'<div class="empty"><h3>휴지통이 비어 있습니다.</h3></div>':'<div class="empty"><h3>첫 쇼츠를 만들어 보세요.</h3><p>상품을 입력하고 저장하면 이곳에서 이어갈 수 있습니다.</p></div>';return;}
  for(const p of ss.library){const row=document.createElement('div');row.className='shorts-history-row';const thumb=!ss.trash&&(p.assets.image||p.assets.reference);row.innerHTML=`<span class="thumb">${thumb?`<img src="/api/shorts/assets/${p.id}/${p.assets.image?'image':'reference'}?v=${p.revision}" alt="">`:'▶'}</span><div><strong>${safe(p.name)}</strong><p>${safe(new Date(p.updated_at).toLocaleString('ko-KR'))} · ${p.assets.video?'영상 완성':p.script?'대본 저장됨':'상품 입력됨'}</p></div><button class="quiet" data-open>이어 만들기 →</button><button class="quiet" data-delete>${ss.trash?'복원':'삭제'}</button>`;row.querySelector('[data-open]').classList.toggle('hidden',ss.trash);row.querySelector('[data-delete]').onclick=()=>action(async()=>{if(!ss.trash&&!confirm('「'+p.name+'」 쇼츠를 휴지통으로 옮길까요? 생성한 파일도 보관되며 복원할 수 있습니다.'))return;await api(ss.trash?'restore':'trash',{id:p.id,revision:p.revision});if(!ss.trash&&ss.project?.id===p.id)resetProject();await library();message(ss.trash?'쇼츠를 복원했습니다. 보관함에서 이어 만들 수 있습니다.':'쇼츠를 휴지통으로 옮겼습니다.');});row.querySelector('[data-open]').onclick=()=>action(async()=>{if(ss.dirty)await save();fill((await api('project/'+p.id)).project);ss.job=null;renderJob();showView(false);showStep(p.assets.video?5:p.assets.image?4:p.script?2:1);await poll();});el('shortsLibrary').append(row);}
 }
 function resetProject(){ss.project=null;ss.job=null;ss.dirty=false;for(const id of ['shortsName','shortsDescription','shortsScript','shortsReference'])el(id).value='';try{localStorage.removeItem('studioShortsProject');}catch{}renderAssets();renderJob();showStep(1);}
 function showView(isLibrary){el('shortsCreateView').classList.toggle('hidden',isLibrary);el('shortsLibraryView').classList.toggle('hidden',!isLibrary);el('shortsLibraryNav').classList.toggle('active',isLibrary);el('shortsCreateNav').classList.toggle('active',!isLibrary);}
 document.querySelectorAll('[data-shorts-step]').forEach(b=>b.onclick=()=>showStep(Number(b.dataset.shortsStep)));
 document.querySelectorAll('[data-shorts-action]').forEach(b=>b.onclick=()=>action(()=>start(b.dataset.shortsAction,b.dataset.method||'paid')));
 for(const id of ['shortsName','shortsDescription','shortsScript'])el(id).addEventListener('input',changed);
 el('shortsSave').onclick=()=>action(async()=>{await save();message('쇼츠 프로젝트를 저장했습니다.');});
 el('shortsManualScript').onclick=()=>action(async()=>{await save();showStep(2);el('shortsScript').focus();});
 el('shortsReference').onchange=()=>action(async()=>{const file=el('shortsReference').files[0];if(!file)return;if(file.size>8_000_000)throw Error('8MB 이하의 사진을 선택하세요.');await save();const data=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=()=>reject(Error('사진을 읽지 못했습니다.'));reader.readAsDataURL(file);});ss.project=(await api('upload',{id:ss.project.id,revision:ss.project.revision,data})).project;renderAssets();el('shortsReference').value='';message('상품 사진을 저장했습니다.');});
 el('shortsNew').onclick=()=>action(async()=>{if(ss.dirty)await save();resetProject();});
 el('shortsLibraryNav').onclick=()=>{showView(true);library().catch(e=>message(e.message,true));};el('shortsCreateNav').onclick=()=>showView(false);el('shortsTrashToggle').onclick=()=>{ss.trash=!ss.trash;library().catch(e=>message(e.message,true));};el('shortsLibraryRefresh').onclick=()=>library().catch(e=>message(e.message,true));
 window.addEventListener('shorts:open',()=>poll());
 window.addEventListener('beforeunload',e=>{if(ss.dirty){e.preventDefault();e.returnValue='';}});
 async function init(){try{let id;try{id=localStorage.getItem('studioShortsProject');}catch{}if(id&&/^[a-f0-9]{16}$/.test(id)){fill((await api('project/'+id)).project);showStep(ss.project.assets.video?5:ss.project.script?2:1);}else renderAssets();await poll();}catch(e){message(e.message,true);}}
 el('shortsImageModel').innerHTML=window.imagePricing.options;
 el('shortsImageCost').innerHTML=window.imagePricing.html;
 init();setInterval(()=>{if(document.body.dataset.studio==='shorts'||ss.job&&['queued','running'].includes(ss.job.state))poll();},2500);
})();
