'use strict';
let naverConnection=null,naverPolling=false,naverConnecting=false;
// 외부에서 접속한 경우에는 해당 컴퓨터의 도우미가 전송 작업을 받아 간다



const naverRemote=typeof location!=='undefined'&&!['127.0.0.1','localhost'].includes(location.hostname);


let naverUseServer=false;
try{naverUseServer=naverRemote&&localStorage.getItem('naverUseServer')==='1';}catch{}
const naverViaAgent=()=>naverRemote&&!naverUseServer;
const naverAgentCode=(()=>{
 if(!naverRemote)return '';
 try{const saved=localStorage.getItem('naverAgentCode');if(/^[0-9a-f]{32}$/.test(saved||''))return saved;}catch{}
 const code=[...crypto.getRandomValues(new Uint8Array(16))].map(b=>b.toString(16).padStart(2,'0')).join('');
 try{localStorage.setItem('naverAgentCode',code);}catch{}
 return code;
})();
async function naverAgent(command,extra={}){
 const {command:id}=await api('naver/agent/command',{code:naverAgentCode,command,...extra});
 for(const started=Date.now();Date.now()-started<180000;await new Promise(r=>setTimeout(r,1000))){
  const status=await api('naver/agent/status',{code:naverAgentCode});
  const result=status.results?.[id];
  if(result){if(!result.ok)throw Error(result.error||'입력 도우미 작업에 실패했습니다.');return result;}
  if(!status.agent)throw Error('이 컴퓨터의 입력 도우미 연결이 끊겼습니다. 도우미 창을 확인하세요.');
 }
 throw Error('입력 도우미 응답이 늦습니다. 이 컴퓨터의 Chrome과 도우미 창을 확인하세요.');
}
function renderNaver(){
 if(!naverConnection)return;
 const connectionLabel=naverConnection.agent_missing?'이 컴퓨터의 입력 도우미 실행 필요':naverConnection.active?'글·사진 옮기는 중':naverConnection.browser==='connected'?'전용 Chrome 연결됨':naverConnection.browser==='login_required'?'Chrome에서 로그인 필요':'전용 Chrome 연결 전';
 $('naverState').textContent=connectionLabel;
 $('naverState').className='pill '+(naverConnection.browser==='connected'?'green':'amber');
 $('naverConnectionText').textContent=connectionLabel+' · 블로그 your_blog_id';
 let help=$('naverAgentHelp');
 if(naverRemote&&!help){help=document.createElement('p');help.id='naverAgentHelp';help.className='subtle';$('naverConnectionText').after(help);}
 if(help)help.innerHTML=naverUseServer?'<b>서버 컴퓨터의 Chrome</b>을 사용합니다. 지금 이 화면이 서버 컴퓨터일 때만 쓰세요. <a href="#" data-naver-mode="agent">노트북 입력 도우미로 전환</a>'
  :naverConnection.agent_missing?`외부 주소에서는 <b>지금 이 컴퓨터의 Chrome</b>으로 네이버에 입력합니다. <a href="/naver-agent.zip?code=${naverAgentCode}&amp;server=${encodeURIComponent(location.origin)}">입력 도우미 내려받기</a> → 압축 해제 → ‘입력 도우미 실행.cmd’ 실행 → 몇 초 뒤 자동 연결.<br>이 컴퓨터가 서버 컴퓨터라면 <a href="#" data-naver-mode="server">서버 Chrome 사용</a>`
  :'이 컴퓨터의 입력 도우미가 연결됐습니다. Chrome은 이 컴퓨터에서 열립니다.';
 if(help&&!help.onclick)help.onclick=event=>{
  const mode=event.target.closest?.('[data-naver-mode]')?.dataset.naverMode;if(!mode)return;event.preventDefault();
  naverUseServer=mode==='server';try{localStorage.setItem('naverUseServer',naverUseServer?'1':'0');}catch{}
  refreshNaver().catch(e=>notify(e.message,true));
 };
 $('naverConnect').disabled=naverConnecting||!!naverConnection.active||!!naverConnection.agent_missing;
 $('naverConnect').textContent=naverConnecting?'Chrome 여는 중…':'① 전용 Chrome 열기·로그인';
 $('transferToNaver').disabled=state.busy||!state.doc||!!naverConnection.active||naverConnecting||!!naverConnection.agent_missing;
 $('transferToNaver').textContent=state.dirty?'② 수정 저장 후 글·사진 옮기기 →':'② 글·사진 옮기기 →';
 const current=naverConnection.active||(naverConnection.latest?.document_id===state.doc?.id?naverConnection.latest:null);
 const box=$('naverTransferProgress');box.classList.toggle('hidden',!current);
 if(!current)return;
 $('naverTransferStage').textContent=current.stage;
 $('naverTransferDetail').textContent=`${current.title} · 사진 ${current.images_done}/${current.images_total}장`;
 $('naverTransferError').textContent=current.error||'';
 let note=current.note||'';
 if(current.warnings?.length)note=current.warnings.join(' ')+' '+note;
 if(current.state==='ready_older_revision')note='옮기는 동안 사이트 글이 수정됐습니다. Chrome에는 이전 수정본이 입력돼 있습니다.';
 if(['failed','interrupted'].includes(current.state))note='Chrome에 입력된 글을 먼저 확인하세요. 연결 확인은 글을 재전송하지 않습니다. 옮기기를 다시 누르면 새 편집기에서 시작하므로 중복 입력에 주의하세요.';
 if(current.state==='waiting_user')note='기존 작성 중인 글을 보관하거나 새 글로 전환한 후 옮기기를 다시 실행하세요.';
 if(current.document_id!==state.doc?.id)note='다른 글의 최근 옮기기 기록입니다. '+note;
 $('naverTransferNote').textContent=note;
}
async function refreshNaver(){
 if(naverViaAgent()){const status=await api('naver/agent/status',{code:naverAgentCode});naverConnection=status.agent?status:{...status,agent_missing:true};}
 else naverConnection=await api('naver/status');
 renderNaver();
}
const publishBeforeNaver=renderPublish;
renderPublish=function(){
 publishBeforeNaver();renderNaver();$('postMetadata')?.remove();
 const a=state.doc?.article;if(!a?.category)return;
 const tags=[...new Set((a.tags||[]).filter(t=>typeof t==='string').map(t=>t.normalize('NFKC').replace(/[\s\u200B-\u200D\uFEFF]+/g,'').replace(/^#+/,'')).filter(t=>t.length>0&&t.length<=30))].slice(0,8);
 const box=document.createElement('div');box.id='postMetadata';box.className='source-item';
 box.innerHTML=`<p><strong>카테고리</strong> ${esc(a.category)}</p><p><strong>관련 태그</strong> ${esc(tags.join(' · '))}</p><button class="quiet">태그 복사</button><p class="subtle">글·사진 옮기기가 끝나면 주제에 맞는 카테고리를 자동 선택하고 관련 태그도 입력합니다. 네이버에 같은 이름의 카테고리가 있어야 합니다. 카테고리·태그와 공개 설정을 확인한 뒤 발행하세요.</p>`;
 const tagText=tags.join(',');
 const tagField=document.createElement('textarea');tagField.rows=2;tagField.readOnly=true;
 tagField.value=tagText;tagField.setAttribute('aria-label','복사할 관련 태그');tagField.className='hidden';box.append(tagField);
 box.querySelector('button').onclick=async()=>{
  if(!tagText){notify('복사할 태그가 없습니다.',true);return;}
  // 클릭 중에 먼저 복사하고 실패하면 클립보드 API를 사용

  tagField.classList.remove('hidden');tagField.focus();tagField.select();
  let copied=false;try{copied=document.execCommand('copy');}catch{}
  if(!copied&&navigator.clipboard?.writeText)try{
   await Promise.race([navigator.clipboard.writeText(tagText),new Promise((_,reject)=>setTimeout(()=>reject(Error('clipboard timeout')),1500))]);copied=true;
  }catch{}
  if(copied){tagField.classList.add('hidden');notify('관련 태그를 복사했습니다.');}
  else{tagField.focus();tagField.select();notify('태그를 선택해 두었습니다. Ctrl+C로 복사하세요.');}
 };
 $('publication').append(box);
};
$('naverConnect').onclick=async()=>{
 if(naverConnecting)return;naverConnecting=true;renderNaver();
 try {const result=naverViaAgent()?await naverAgent('open'):await api('naver/connect',{});notify(result.note);await refreshNaver();}
 catch(error){notify(error.message,true);}
 finally{naverConnecting=false;renderNaver();}
};
$('transferToNaver').onclick=()=>action(async()=>{
 if(!state.doc)throw Error('옮길 글을 열어주세요.');
 if(state.dirty){notify('수정한 글과 사진을 먼저 저장하고 있어요.');await saveEdit();}
 if(naverViaAgent()){
  notify('글과 사진 묶음을 이 컴퓨터의 입력 도우미로 보내고 있어요.');
  await naverAgent('transfer',{id:state.doc.id,revision:state.doc.revision});
 } else await api('naver/transfer',{id:state.doc.id,revision:state.doc.revision});
 notify('글과 사진을 옮기기 시작했습니다. 전용 Chrome 편집기에서 완료된 내용을 확인하세요.');
 await refreshNaver();
});
$('refreshNaver').onclick=async()=>{try{await refreshNaver();notify('옮기기 상태를 확인했습니다.');}catch(e){notify(e.message,true);}};
setInterval(async()=>{
 if(naverPolling||document.hidden)return;naverPolling=true;
 try {const previous=naverConnection?.active;await refreshNaver();if(previous&&!naverConnection.active){const last=naverConnection.latest;notify(last.state.startsWith('ready')?'네이버 편집기에 글과 사진을 옮겼습니다. Chrome에서 확인 후 직접 발행하세요.':last.error||last.stage,!last.state.startsWith('ready'));}}
 catch{}finally{naverPolling=false;}
},2500);
refreshNaver().catch(e=>notify(e.message,true));

'use strict';
const beforeFinishPublish=renderPublish;
renderPublish=function(){
 beforeFinishPublish();
 $('publishedUrl').value=state.doc?.publication?.url||'';
 $('publishedConfirm').checked=false;
 $('publicationRecordNote').textContent=state.doc?.publication?.state==='posted_manual'?'발행 완료를 기록한 글입니다. 새 글 작성으로 다음 주제를 시작하세요.':'네이버에서 직접 발행한 뒤 완료를 기록하세요. 사이트에서 발행 버튼을 누르지는 않습니다.';
};
$('recordPublication').onclick=()=>{
 const message=$('publicationRecordResult');
 if(state.busy){message.textContent='진행 중인 작업이 끝난 뒤 다시 눌러주세요.';return;}
 return action(async()=>{
  const button=$('recordPublication');button.disabled=true;button.textContent='기록 저장 중…';
  message.textContent='발행 완료 기록을 저장하고 있어요.';message.className='subtle';
  try {
   if(!state.doc)throw Error('기록할 글을 먼저 열어주세요.');
   if(state.dirty)throw Error('수정사항을 저장한 뒤, 네이버에 발행한 수정본과 같은지 확인하세요.');
   if(!$('publishedConfirm').checked)throw Error('‘네이버에서 발행 완료한 글입니다’에 체크해 주세요.');
   state.doc=(await signalApi('document/publication',{id:state.doc.id,revision:state.doc.revision,url:$('publishedUrl').value.trim(),confirmed:true})).document;
   renderPublish();message.textContent='발행 완료를 기록했습니다. ‘새 글 작성 →’을 눌러 다음 글을 시작하세요.';
   message.className='source-ready';await refresh();notify('발행 완료를 기록했습니다.');
  }catch(error){message.textContent=error.message;message.className='error-text';}
  finally{button.disabled=false;button.textContent='발행 완료 기록';}
 });
};
$('newBlogPost').onclick=()=>action(async()=>{
 if(naverConnection?.active)throw Error('네이버로 옮기는 작업이 끝난 뒤 새 글을 시작하세요.');
 if(state.dirty)await saveEdit();
 state.doc=null;state.candidate=null;state.materialStatus=null;state.autoOpenJob=null;state.job=null;
 $('sources').replaceChildren();$('refUrl').value='';$('refText').value='';$('preview').replaceChildren();
 $('jobPanel').classList.add('hidden');$('naverTransferProgress').classList.add('hidden');
 view('workspace');step(1);lock();notify('새 글을 시작하세요. 이전 글은 글 보관함에 저장돼 있습니다.');
 $('discover').focus();
});
