'use strict';

(()=>{
 const banner=document.querySelector('.auto-banner');
 if(!banner)return;
 const box=document.createElement('section');box.id='autopilot';box.className='source-item';
 box.innerHTML=`<h3>자동 실행</h3>
 <p class="subtle">정한 간격마다 이슈 키워드 선정 → 초안 작성·출처 대조 → 사진 → 네이버 편집기 입력 → <b>선택한 공개 범위로 발행</b>까지 자동으로 진행합니다. API 사용 한도에 도달하면 기다렸다 자동 재개합니다. 그 밖의 실패는 단계와 이유를 기록하고 정지합니다. 전용 Chrome에서 네이버 로그인을 먼저 해 두세요.</p>
 <label for="autopilotVisibility">공개 범위</label>
 <select id="autopilotVisibility"><option value="public">전체공개</option></select>
 <label for="autopilotPhotoSource">사진 수집처</label><select id="autopilotPhotoSource"><option value="news">관련 기사 사진</option><option value="reusable">공공누리·CC 사진</option></select><p class="subtle">기사 사진은 출처 표시만으로 사용 권한이 생기지 않습니다. 이용 조건을 확인하세요.</p>
 <label for="autopilotInterval">실행 간격</label><select id="autopilotInterval"><option value="30">30분</option><option value="1">1분 (테스트용)</option></select>
 <p class="subtle">간격은 한 회차(초안 작성·입력·발행, 보통 수 분)가 끝난 뒤부터 계산합니다. 사용 한도에 걸리면 현재 응답이 안내한 시간만 기다리며, 회복 후에는 설정한 간격으로 돌아갑니다. 1분은 테스트용입니다.</p>
 <p id="autopilotWarning" class="subtle"></p>
 <p id="autopilotChrome"><strong>전용 Chrome</strong> 확인 중…</p>
 <div class="auto-action"><button id="autopilotConnect" class="quiet">① 전용 Chrome 열기·로그인</button><button id="autopilotStart" class="primary">② 자동 실행 시작</button><button id="autopilotStop" class="quiet">멈춤</button></div>
 <p id="autopilotStatus"><strong>상태</strong> 확인 중…</p>
 <p id="autopilotReason" class="warning-item hidden"></p>
 <details open><summary>실행 기록</summary><ol id="autopilotLog" class="subtle"></ol></details>`;
 banner.after(box);
 const warn={private:'⚠ 기사 사진은 언론사 저작권이 있습니다. 비공개 글에만 넣습니다. 공개로 바꿀 때는 기사 사진을 빼세요.',
  public:'사람 확인 없이 전체공개로 발행합니다. 사진은 선택한 수집처에서 가져오며, 사건·사고 주제도 포함합니다.'};
 const icon={ready:'🟢',failed:'🔴',skipped:'⏭',info:'ℹ',waiting:'⏳'};
 const time=value=>value?new Date(value).toLocaleTimeString('ko-KR',{hour:'2-digit',minute:'2-digit'}):'';
 const sel=$('autopilotVisibility');
 sel.onchange=()=>{$('autopilotWarning').textContent=warn[sel.value];};sel.onchange();
 let settingsLoaded=false,wasRunning=false;
 function render(s){
  // 상태를 새로 읽는 동안 사용자가 고른 설정을 유지
  if(!settingsLoaded||s.running||wasRunning){sel.value=!settingsLoaded&&!s.running?'public':s.visibility;$('autopilotInterval').value=String(s.interval_minutes);$('autopilotPhotoSource').value=s.photo_source||'news';}
  settingsLoaded=true;wasRunning=s.running;
  sel.disabled=s.running;$('autopilotPhotoSource').disabled=s.running;$('autopilotInterval').disabled=s.running;$('autopilotWarning').textContent=warn[sel.value];
  $('autopilotStart').disabled=s.running;$('autopilotStop').disabled=!s.running||s.stop_requested;
  $('autopilotStatus').innerHTML=`<strong>상태</strong> ${s.running?'켜짐':'꺼짐'} · ${esc(s.phase)}${s.next_run_at?' · 다음 실행 '+time(s.next_run_at):''}`
   +(s.groq_quota?`<br>Groq 최근 응답 ${new Date(s.groq_quota.observed_at*1000).toLocaleTimeString('ko-KR')} 기준 · 분당 잔여 토큰 ${s.groq_quota.remaining_tokens??'확인 불가'} · 일일 잔여 요청 ${s.groq_quota.remaining_requests??'확인 불가'} (일일 토큰 잔여량은 제공되지 않음)`:'<br>Groq 잔여 한도: 첫 작성 응답을 받은 뒤 확인합니다.')
   +(s.quota_reason?`<br>현재 대기 이유: ${esc(s.quota_reason)}`:'')
   +(s.effective_interval_seconds>Number(s.interval_minutes)*60?`<br>이번 한도 대기: 약 ${Math.ceil(s.effective_interval_seconds/60)}분 · 회복 후 ${s.interval_minutes}분 간격`:'')
   +(s.pending?`<br><strong>발행 대기</strong> 「${esc(s.pending.title)}」 — 전용 Chrome에서 발행 후 글 보관함의 ‘발행 완료 기록’을 누르면 다음 회차가 진행됩니다.`:'');
  const reason=$('autopilotReason');reason.classList.toggle('hidden',s.running||!s.stopped_reason);reason.textContent=s.stopped_reason?'멈춘 이유: '+s.stopped_reason:'';
  const link=row=>/^https:\/\/blog\.naver\.com\/your_blog_id\/\d+$/.test(row.url||'')?` <a href="${row.url}" target="_blank" rel="noopener">글 열기</a>`:'';
  $('autopilotLog').innerHTML=s.log.slice(0,20).map(row=>`<li>${icon[row.result]||''} ${time(row.at)} ${esc(row.message)}${link(row)}</li>`).join('')||'<li>기록 없음</li>';
 }

 const chromeLabel={connected:'연결됨 · 네이버 로그인 상태면 바로 시작할 수 있습니다',login_required:'네이버 로그인 필요 · 열린 Chrome에서 로그인하세요',closed:'연결 전 · ①을 눌러 Chrome을 열고 네이버에 로그인하세요'};
 async function refreshChrome(){
  try{const s=await api('naver/status');$('autopilotChrome').innerHTML='<strong>전용 Chrome</strong> '+esc(chromeLabel[s.browser]||s.browser);}
  catch(e){$('autopilotChrome').textContent='전용 Chrome 상태를 불러오지 못했습니다: '+e.message;}
 }
 async function refresh(){refreshChrome();try{render(await api('autopilot'));}catch(e){$('autopilotStatus').textContent='자동 실행 상태를 불러오지 못했습니다: '+e.message;}}
 $('autopilotConnect').onclick=async()=>{
  const button=$('autopilotConnect');button.disabled=true;button.textContent='Chrome 여는 중…';
  try{const r=await api('naver/connect',{});notify(r.note||'전용 Chrome을 열었습니다. 네이버에 로그인하세요.');}
  catch(e){notify(e.message,true);}
  finally{button.disabled=false;button.textContent='① 전용 Chrome 열기·로그인';refreshChrome();}
 };
 $('autopilotStart').onclick=async()=>{try{render(await api('autopilot/start',{visibility:'public',photo_source:$('autopilotPhotoSource').value,interval_minutes:Number($('autopilotInterval').value)}));notify($('autopilotInterval').value+'분 간격 · 전체공개 자동 실행을 시작했습니다.');}catch(e){notify(e.message,true);}};
 $('autopilotStop').onclick=async()=>{try{render(await api('autopilot/stop',{}));notify('현재 단계가 끝나면 자동 실행을 멈춥니다.');}catch(e){notify(e.message,true);}};
 refresh();setInterval(()=>{if(!document.hidden)refresh();},5000);
})();
