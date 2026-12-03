'use strict';
const $=id=>document.getElementById(id), token=document.querySelector('meta[name="local-token"]').content;
const state={run:null,candidate:null,doc:null,history:[],trashed:[],jobs:[],job:null,step:1,dirty:false,busy:false,polling:false,category:'all',providerFilter:'all',manualRun:null,materialStatus:null,autoOpenJob:null};
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const date=v=>v?new Date(v).toLocaleString('ko-KR',{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}):'';
const active=j=>j&&['queued','running'].includes(j.state);
function notify(text,error=false){$('flash').textContent=text;$('flash').className='flash'+(error?' error':'');}
async function api(path,data,base=''){const response=await fetch(base+'/api/'+path,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Local-Token':token},body:JSON.stringify(data)});const result=await response.json();if(!response.ok){const error=Error(result.error||'서버 요청에 실패했습니다.');error.status=response.status;throw error;}return result;}
let signalsBase=null;
async function signalApi(path,data){
 if(signalsBase===null){try{const s=await api('signals/status');signalsBase=s.version>=3?'':'http://127.0.0.1:8766';}catch(e){if(e.status!==404)throw e;signalsBase='http://127.0.0.1:8766';}}
 try{return await api(path,data,signalsBase);}catch(e){if(!e.status)throw Error('화제 수집 연결이 꺼져 있습니다. 사이트 실행 파일로 서버를 다시 시작하세요.');throw e;}
}
async function documentApi(path,data){return state.doc?.source_scope==='single_article'?signalApi(path,data):api(path,data);}
function providers(){const value=$('signalSource').value;return value==='all'?undefined:value==='community'?['dcinside','geeknews','ruliweb','theqoo']:value==='news'?['newsis','yna','naver_news','blog_interest']:['google','signal'];}
function renderSignalStatus(data){
 const states={ok:'수집됨',waiting:'대기',restricted:'자동 수집 제한',error:'수집 실패',unavailable:'목록 확인 필요',needs_key:'API 키 필요',manual:'직접 추가'};
 $('signalStatuses').innerHTML=(data.sources||[]).map(s=>`<div class="signal-status"><div><strong>${esc(s.name)}</strong><span class="pill ${s.state==='ok'?'green':'amber'}">${esc(states[s.state]||s.state)}</span></div><p>${esc(s.note)}</p><small>수집 목록 ${s.count||0}개${s.checked_at?' · '+esc(date(s.checked_at)):''}</small></div>`).join('');
 $('signalSummary').textContent=`수집처 ${data.sources?.length||0}곳 · 서버 실행 중 5분마다 확인`;
 $('naverSearchState').textContent=data.naver_configured?'키 저장됨':'API 키 필요';
}
function sourceReady(){return !!state.materialStatus?.ready||(/^https?:\/\//.test($('refUrl').value.trim())&&$('refText').value.trim().length>=80);}
function lock(){const running=active(state.job);$('autoStart').disabled=state.busy||running;$('generate').disabled=state.busy||running||!state.candidate||!sourceReady();$('retrySources').disabled=state.busy||running||!state.candidate;$('discover').disabled=state.busy;$('searchKeyword').disabled=state.busy;$('trendWindow').disabled=state.busy;$('signalSource').disabled=state.busy;$('newsFilter').disabled=state.busy;$('statState').textContent=running?'실행 중':'준비됨';if(typeof renderNaver==='function')renderNaver();}
async function action(fn){if(state.busy)return;state.busy=true;lock();try{await fn();}catch(e){notify(e.message,true);}finally{state.busy=false;lock();}}
function view(name){document.querySelectorAll('.view').forEach(e=>e.classList.toggle('hidden',e.id!==name));document.querySelectorAll('[data-view]').forEach(e=>e.classList.toggle('active',e.dataset.view===name));$('viewName').textContent={workspace:'글 만들기',library:'글 보관함',activity:'실행 기록',connections:'연결 관리'}[name];}
function step(n){if(n===2&&!state.candidate)return notify('먼저 키워드를 선택하세요.',true);if(n>=3&&!state.doc)return notify('초안을 만들거나 보관함에서 글을 열어주세요.',true);state.step=n;document.querySelectorAll('.step-content').forEach(e=>e.classList.toggle('hidden',e.id!=='step'+n));document.querySelectorAll('[data-step]').forEach(e=>e.classList.toggle('active',Number(e.dataset.step)===n));if(n===4)renderPublish();}
function links(sources,target){target.replaceChildren();sources.forEach(source=>{const div=document.createElement('div');div.className='source-item';const a=document.createElement('a');a.href=source.url;a.target='_blank';a.rel='noopener noreferrer';a.textContent=source.title;const p=document.createElement('p');p.textContent=source.type==='news_headline'?'관련 기사 제목 · '+source.publisher+' · 원문 미확인':source.type==='news_article'?'기사 본문 확인 · '+source.publisher:'배경 자료 · '+(source.license||'추가 원문');div.append(a,p);if(target.id==='sources'){const excerpt=document.createElement('p');const text=source.text||'';excerpt.textContent=text.slice(0,270)+(text.length>270?'…':'');div.append(excerpt);}target.append(div);});}
function windowMinutes(){return Number($('trendWindow').value);}
function windowLabel(){return $('trendWindow').selectedOptions[0].textContent;}
function recentCandidates(){
 const now=Date.now();return (state.run?.candidates||[]).filter(c=>{const age=now-new Date(c.trend_date).getTime();return Number.isFinite(age)&&age>=0&&age<=windowMinutes()*60000;});
}
function newsState(c){const check=c.news_check;if(!check)return 'unmatched';const age=Date.now()-new Date(check.latest_published).getTime();return check.state==='recent_news'&&age>windowMinutes()*60000?'older_news':check.state;}
function screenedCandidates(){const value=$('newsFilter').value;return recentCandidates().filter(c=>value==='all'||newsState(c)===value);}
function renderNewsCheck(c){
 $('keywordNewsCheck').classList.toggle('hidden',c.origin!=='multi');
 if(c.origin!=='multi')return;
 const check=c.news_check||{};$('keywordNewsReason').textContent=`${check.label||'아직 대조하지 않았습니다'} · ${check.reason||'뉴스 대조를 실행해 보세요.'}`;
 $('keywordNewsScope').textContent=(check.error?check.error+' ':'')+(check.basis||'기사 제목 대조는 동일 사건과 본문 사실 확인을 대신하지 않습니다.');
 $('keywordNewsArticles').innerHTML=(check.articles||[]).map(s=>`<div class="source-item"><a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.title)}</a><p>${esc(s.publisher)} · 발행 ${esc(date(s.published))} · ${s.within_window?'선택 기간 안':'기간 밖'}${s.matched_terms?.length?' · 일치 단어: '+esc(s.matched_terms.join(', ')):''}</p></div>`).join('');
 $('checkKeywordNews').disabled=state.busy;
 $('checkKeywordNews').onclick=()=>action(async()=>{
  $('checkKeywordNews').disabled=true;$('keywordNewsReason').textContent='관련 뉴스의 발행 시각과 사건 단어를 대조하고 있어요…';
  try{const result=await signalApi('signals/check-news',{candidate:{keyword:c.keyword},window_minutes:windowMinutes()});c.news_check=result.news_check;renderCandidates();renderNewsCheck(c);notify(result.news_check.error||'뉴스 대조를 마쳤습니다. 일치 단어와 발행 시각을 확인하세요.',!!result.news_check.error);}
  catch(e){$('keywordNewsReason').textContent='추가 뉴스 대조를 완료하지 못했습니다. 기존 결과는 유지했습니다.';throw e;}
  finally{$('checkKeywordNews').disabled=false;}
 });
}
function balancedCandidates(candidates){
 const queues=new Map(),result=[];
 for(const c of [...candidates].sort((a,b)=>((b.score||0)+($('blogRankMode').value==='performance'?(b.blog_interest?.score||0):0))-((a.score||0)+($('blogRankMode').value==='performance'?(a.blog_interest?.score||0):0))||new Date(b.trend_date)-new Date(a.trend_date))){if(!queues.has(c.source_id))queues.set(c.source_id,[]);queues.get(c.source_id).push(c);}
 const length=Math.max(0,...[...queues.values()].map(q=>q.length));
 for(let i=0;i<length;i++)for(const queue of queues.values())if(i<queue.length)result.push(queue[i]);
 return result;
}
function renderProviderTabs(candidates){
 const selected=providers(),sources=(state.run?.sources||[]).filter(s=>!selected||selected.includes(s.id));
 if(!sources.some(s=>s.id===state.providerFilter))state.providerFilter='all';
 $('providerTabs').replaceChildren();
 for(const source of [{id:'all',name:'전체 수집처'},...sources]){
  const count=source.id==='all'?candidates.length:candidates.filter(c=>c.source_id===source.id).length;
  const button=document.createElement('button');button.type='button';button.className='provider-tab'+(state.providerFilter===source.id?' active':'');button.setAttribute('aria-pressed',String(state.providerFilter===source.id));
  button.innerHTML=`${esc(source.name)} <span>${count}</span>`;button.onclick=()=>{state.providerFilter=source.id;renderCandidates();};$('providerTabs').append(button);
 }
}
function elapsed(value){const minutes=Math.max(0,Math.floor((Date.now()-new Date(value).getTime())/60000));return minutes<60?`${minutes}분 전`:`${Math.floor(minutes/60)}시간 ${minutes%60}분 전`;}
function renderCategoryTabs(){
 const candidates=screenedCandidates(),categories=[{id:'all',label:'전체'},...(state.run?.categories||[])];
 $('categoryTabs').replaceChildren();
 for(const c of categories){const b=document.createElement('button'),count=c.id==='all'?candidates.length:candidates.filter(k=>k.category?.id===c.id).length;
  b.type='button';b.className='category-tab'+(c.id===state.category?' active':'');b.setAttribute('aria-pressed',String(c.id===state.category));
  b.innerHTML=`${esc(c.label)} <span>${count}</span>`;b.onclick=()=>{state.category=c.id;renderCandidates();};$('categoryTabs').append(b);}
}
function renderCandidates(){
 const candidates=screenedCandidates(),filter=$('filter').value.trim().toLocaleLowerCase();
 const all=recentCandidates(),newsCount=all.filter(c=>newsState(c)==='recent_news').length;
 const coverage=state.run?.news_coverage;
 $('newsScreenCount').textContent=state.run?`전체 ${all.length}개 중 최근 보도 연결 ${newsCount}개${coverage?.searched_topics?' · 추가 뉴스 검색 '+coverage.searched_topics+'개 주제':''}${coverage?.search_failures?' · 검색 실패 '+coverage.search_failures+'개':''}`:'';
 renderCategoryTabs();$('candidates').className='';$('candidates').replaceChildren();
 const matching=candidates.filter(c=>(state.category==='all'||c.category?.id===state.category)&&(!filter||c.keyword.toLocaleLowerCase().includes(filter)));
 renderProviderTabs(matching);
 const visible=balancedCandidates(matching.filter(c=>state.providerFilter==='all'||c.source_id===state.providerFilter));
 const category=state.category==='all'?'전체':state.run?.categories?.find(c=>c.id===state.category)?.label||'전체';
 const sourceName=state.providerFilter==='all'?'수집처 골고루 보기':state.run?.sources?.find(s=>s.id===state.providerFilter)?.name||'';
 $('keywordCount').textContent=`${windowLabel()} · 수집 ${all.length}개 / 현재 표시 ${visible.length}개 · ${category} · ${sourceName}`;
 visible.forEach((c,i)=>{const row=document.createElement('div');row.className='candidate';
  const counters=Object.entries(c.metrics||{}).map(([k,v])=>`${({views:'조회',comments:'댓글',votes:'추천'})[k]} ${v.toLocaleString()}`).join(' · ')+(c.source_id==='signal'&&c.rank?`시그널 ${c.rank}위`:'');
  const check=c.news_check,newsBadge=check?`<small class="news-match ${newsState(c)==='recent_news'?'matched':''}">${esc(newsState(c)==='older_news'?'기간 밖 보도만 연결':check.label)}${check.latest_published?' · 기사 발행 '+esc(elapsed(check.latest_published)):''}${newsState(c)==='recent_news'?' · '+check.publisher_count+'개 매체':''}</small>`:'';
  const interest=c.blog_interest?.labels?.length?`<small class="blog-interest">내 블로그 반응 · ${esc(c.blog_interest.labels.join(' · '))}</small>`:'';
  row.innerHTML=`<span class="rank">${String(i+1).padStart(2,'0')}</span><div class="candidate-main"><strong>${esc(c.keyword)}</strong><small><span class="keyword-category">${esc(c.category?.label||'기타·미분류')}</span>${c.category?.image?`<span class="image-badge ${esc(c.category.image.mode)}">${c.category.image.mode==='ai'?'🖼 ':''}${esc(c.category.image.label)}</span>`:''} ${esc(c.source_name||'Google Trends')} · ${esc(c.signal||'검색 급상승 시작')} · ${esc(elapsed(c.trend_date))}</small>${newsBadge}${interest}${counters?`<small class="signal-metrics">${esc(counters)} · ${c.source_id==='signal'?'자체 순위':'누적값'}</small>`:''}${c.mentions?.length?`<small class="signal-metrics">같은 키워드 언급 ${c.mentions.length}건 · 정보 보기에서 확인</small>`:''}</div><span class="traffic">${esc(c.traffic_label)}</span><div class="candidate-actions"><button class="quiet keyword-info">정보 보기</button><button class="quiet keyword-choose">선택 →</button></div>`;
  row.querySelector('.keyword-info').onclick=()=>showKeywordInfo(c);row.querySelector('.keyword-choose').onclick=()=>action(()=>choose(c));$('candidates').append(row);});
 if(!visible.length){
  const coverage=state.run?.coverage;
  if(all.length&&$('newsFilter').value!=='all'){
   const box=document.createElement('div');box.className='empty';
   const heading=document.createElement('h3');heading.textContent=`${windowLabel()} 후보 ${all.length}개가 있지만 현재 선별 조건에 맞지 않아요`;
   const note=document.createElement('p');note.textContent='키워드의 최근 반응 시각과 기사 발행 시각은 다릅니다. 보도 연결 필터가 후보를 숨길 수 있어요. 전체 후보에서 정보 보기를 눌러 보도 내용을 확인하세요.';
   const button=document.createElement('button');button.type='button';button.className='quiet';button.textContent=`${windowLabel()} 모든 화제 후보 보기 →`;
   button.onclick=()=>{$('newsFilter').value='all';state.category='all';state.providerFilter='all';$('filter').value='';renderCandidates();notify('보도 연결 필터를 해제했습니다. 글을 작성하기 전에는 기사 원문 확인이 필요합니다.');};
   box.append(heading,note,button);$('candidates').append(box);
  }else if(!candidates.length&&coverage){
   const newest=coverage.latest?`${date(coverage.latest)} (${elapsed(coverage.latest)})`:'표시 시각 없음';
   $('candidates').innerHTML=`<div class="empty"><h3>${esc(windowLabel())}에 새로 집계된 RSS 후보가 없어요</h3><p>최근 하루 범위에서 받은 후보 ${Number(coverage.count)||0}개 · 가장 최근 시작 ${esc(newest)}</p><p class="subtle">사람들이 검색하지 않는다는 뜻은 아닙니다. 이 목록은 RSS의 집계 시작 시각으로 필터링하며, 선택한 기간의 검색량 순위를 제공하지 않습니다.</p></div>`;
   const button=document.createElement('button');button.type='button';button.className='quiet';button.textContent='최근 하루 후보 보기 →';
   button.onclick=()=>action(async()=>{$('trendWindow').value='1440';state.manualRun=null;$('manualResults').replaceChildren();await discover();});
   $('candidates').firstElementChild.append(button);
  }else $('candidates').innerHTML='<div class="empty"><p>선택한 기간과 선별 조건에 맞는 화제 후보가 없습니다. ‘모든 화제 후보’로 바꾸거나 시간 범위를 늘려 보세요.</p><p class="subtle">뉴스 연결 미확인은 수집 범위 안에서의 결과입니다. 정보 보기에서 관련 최신 뉴스를 더 찾을 수 있습니다.</p></div>';
 }
}
function showKeywordInfo(c){
 renderNewsCheck(c);
 $('keywordInfoReasonTitle').textContent=c.origin==='manual'?'검색한 주제의 최근 소식':'왜 관심이 모였을까?';
 $('keywordInfoNote').textContent=c.origin==='manual'?'직접 검색은 인기 순위·검색량을 제공하지 않습니다. 기사 원문을 확인한 뒤 사용하세요. 이 화면은 AI를 호출하지 않습니다.':'검색량 구간은 Google 제공 값입니다. 분류와 인기 이유는 참고 정보이며, 이 화면은 AI를 호출하지 않습니다.';
 $('keywordInfoTitle').textContent=c.keyword;
 $('keywordInfoCategory').textContent=c.category?.label||'기타·미분류';
 $('keywordInfoBasis').textContent='분류 기준: '+(c.category?.basis||'키워드·관련 기사 제목의 자체 규칙');
 $('keywordInfoTraffic').textContent=c.traffic_label;
 $('keywordInfoObserved').textContent=c.trend_date?date(c.trend_date):'직접 입력 · 트렌드 시각 미제공';
 $('keywordInfoChecked').textContent='탐색 시각 '+date(c.origin==='manual'?state.manualRun?.checked_at:state.run?.checked_at);
 $('keywordInfoReason').textContent=c.context?.summary||'관련 기사 정보가 부족해 검색 증가 이유를 확인하기 어렵습니다.';
 $('keywordInfoScope').textContent=c.context?.scope||'인기 원인을 확정한 결과는 아닙니다.';
 if(c.origin==='multi'){
  $('keywordInfoReasonTitle').textContent='어디에서 어떤 반응이 확인됐나요?';
  $('keywordInfoNote').textContent='커뮤니티 조회·댓글은 누적값이며 검색량과 다릅니다.';
  $('keywordInfoObserved').textContent=(c.signal||'발견')+' · '+date(c.trend_date);
  const metrics=Object.entries(c.metrics||{}).map(([k,v])=>`${({views:'조회',comments:'댓글',votes:'추천'})[k]} ${v.toLocaleString()}`).join(' · ');
  if(metrics)$('keywordInfoScope').textContent+=` 누적 반응: ${metrics}.`;
  if(c.source_id==='signal')$('keywordInfoTraffic').textContent=`시그널 자체 ${c.rank}위 · 검색량 미제공`;
 }
 const origin=$('keywordInfoOrigin');origin.href=c.origin==='manual'?state.manualRun.search_url:'https://trends.google.com/trending?geo=KR';origin.textContent=c.origin==='manual'?'관련 뉴스 검색 ↗':'Google Trends 원본 ↗';
 if(c.origin==='multi'){origin.href=c.source_url;origin.textContent=c.source_name+' 원본 ↗';}
 const stories=c.origin==='multi'?[...(c.observations||[]).map(s=>({...s,publisher:s.source,discovery:true})),...(c.mentions||[]).map(s=>({...s,publisher:s.source,discovery:true,mention:true})),...(c.related_articles||[])]:c.related_articles||[];$('keywordInfoArticles').replaceChildren();
 stories.forEach(s=>{const div=document.createElement('div');div.className='source-item';const a=document.createElement('a');a.href=s.url;a.target='_blank';a.rel='noopener noreferrer';a.textContent=s.title;
  const p=document.createElement('p');p.textContent=(s.publisher||'관련 보도')+(s.published?' · 발행 '+date(s.published):'')+(s.mention?' · 같은 키워드 언급 / 동일 사건 여부 확인 필요':s.discovery?' · 주제 발견용 / 사실 확인 전':s.title.toLocaleLowerCase().includes(c.keyword.toLocaleLowerCase())?' · 키워드 직접 언급':' · 연결된 기사 / 동일 주제인지 확인 필요');div.append(a,p);$('keywordInfoArticles').append(div);});
 if(!stories.length)$('keywordInfoArticles').innerHTML='<p class="subtle">연결된 관련 기사가 없습니다.</p>';
 if(c.blog_interest?.examples?.length){$('keywordInfoReason').textContent+='\n\n내 블로그에서 반응이 좋았던 비슷한 주제: '+c.blog_interest.examples.map(e=>e.title+' ('+e.period+' · '+e.views+'회)').join(' / ');$('keywordInfoScope').textContent+=' 과거 주제의 상대 성과이며, 이 키워드의 예상 조회수나 인물 간 관련성을 뜻하지 않습니다.';}
 $('keywordInfoChoose').disabled=state.busy;
 $('keywordInfoChoose').onclick=()=>{if(state.busy)return;$('keywordDialog').close();action(()=>choose(c));};
 if(!$('keywordDialog').open)$('keywordDialog').showModal();
}
async function discover(){
 notify(`${windowLabel()} 뉴스·커뮤니티 화제를 확인하고 있어요.`);
 state.run=await signalApi('signals/discover',{seeds:[],window_minutes:windowMinutes(),providers:providers()});
 renderSignalStatus({...state.run,naver_configured:!state.run.sources.some(s=>s.id==='naver_news'&&s.state==='needs_key')});
 if(state.run.blog_performance){const p=state.run.blog_performance;$('blogPerformanceSummary').textContent=`네이버 통계 ${p.periods.length}개 기간 · ${p.posts}개 글 · 중복 제외 ${p.records}개 기록 반영. ${p.note}`;}
 $('trendTime').textContent='최근 탐색 '+date(state.run.checked_at);renderCandidates();
 const count=recentCandidates().length;
 notify(count?`${windowLabel()} 화제 후보 ${count}개를 찾았습니다. 정보 보기에서 발견 근거를 확인하세요.`:`${windowLabel()} 조건에 맞는 후보가 없습니다. 수집처 상태와 비교 기록을 확인하세요.`);
}
async function searchKeyword(){
 const keyword=$('manualKeyword').value.trim();if(!keyword)throw Error('검색할 키워드를 입력하세요.');
 state.manualRun=null;$('manualResults').innerHTML='<p class="subtle">관련 뉴스를 찾고 있어요…</p>';
 try {
  state.manualRun=await api('keywords/search',{keyword,window_minutes:windowMinutes()});const c=state.manualRun.candidate;
  const row=document.createElement('div');row.className='candidate manual-candidate';
  row.innerHTML=`<span class="rank">직접</span><div class="candidate-main"><strong>${esc(c.keyword)}</strong><small>${esc(windowLabel())} 관련 뉴스 ${(c.related_articles||[]).length}건 · ${esc(c.category?.label||'기타')}</small></div><span class="traffic">검색량 미제공</span><div class="candidate-actions"><button class="quiet keyword-info">정보 보기</button><button class="quiet keyword-choose">선택 →</button></div>`;
  row.querySelector('.keyword-info').onclick=()=>showKeywordInfo(c);row.querySelector('.keyword-choose').onclick=()=>action(()=>choose(c));$('manualResults').replaceChildren(row);
  const note=document.createElement('p');note.className='subtle';note.textContent='인기 순위와 별개인 직접 검색 결과입니다. 기사가 없더라도 선택 후 배경 자료를 찾거나 직접 원문을 추가할 수 있습니다.';$('manualResults').append(note);
  notify(`${c.keyword} 관련 뉴스 ${(c.related_articles||[]).length}건을 찾았습니다. 정보 보기에서 확인하세요.`);
 }catch(error){$('manualResults').innerHTML='<p class="subtle">검색을 완료하지 못했습니다. 다시 시도하세요.</p>';throw error;}
}
async function loadSelectedSources(){
 const candidate=state.candidate;state.materialStatus=null;lock();$('sourceReadiness').textContent='기사 원문을 확인하고 있어요…';$('sources').innerHTML='<p class="subtle">자료 확인 중…</p>';
 const result=candidate.origin==='multi'?await signalApi('signals/sources',{candidate}):await api('sources',{keyword:candidate.keyword,origin:candidate.origin,window_minutes:candidate.window_minutes||windowMinutes()});
 links(result.sources,$('sources'));
 const articles=result.sources.filter(s=>s.type==='news_article');
 state.materialStatus=result.availability||{ready:result.sources.some(s=>s.type!=='news_headline'),article_count:articles.length,reason:articles.length?'기사 원문을 확인했습니다. 이 자료 범위 안에서 초안을 작성합니다.':'관련 기사 제목만 확인됐습니다. 확인한 원문 주소와 내용 80자 이상을 추가해주세요.'};
 $('sourceReadiness').textContent=state.materialStatus.reason;$('sourceReadiness').className=state.materialStatus.ready?'source-ready':'warning-item';
 notify(state.materialStatus.reason,!state.materialStatus.ready);
}
async function choose(candidate){if(state.dirty)return notify('수정 중인 글을 먼저 저장해 주세요.',true);state.autoOpenJob=null;state.candidate=candidate;state.doc=null;state.dirty=false;$('selectedKeyword').textContent=candidate.keyword;$('refUrl').value='';$('refText').value='';step(2);await loadSelectedSources();}
async function startJob(mode){if(state.dirty)return notify('수정 중인 글을 먼저 저장해 주세요.',true);if(mode==='selected'&&!sourceReady())throw Error(state.materialStatus?.reason||'먼저 원문 자료를 확인하세요.');const payload=mode==='selected'?{mode,candidate:state.candidate,reference:{url:$('refUrl').value,text:$('refText').value}}:{mode,limit:Number($('limit').value),seeds:[],window_minutes:windowMinutes(),discovery_mode:'multi',providers:providers()};const result=mode==='automatic'||state.candidate?.origin==='multi'?await signalApi('jobs/start',payload):await api('jobs/start',payload);state.job=result.job;state.autoOpenJob=mode==='selected'?result.job.id:null;renderJob();notify('초안 작성을 시작했습니다. 선택한 주제는 완료되면 글 검토 화면이 열립니다.');await refresh();}
function label(doc){return doc.review?.state==='reviewed'&&doc.review.revision===(doc.revision||0)?'검토 완료':'검토 필요';}
async function openDoc(id){if(state.dirty)return notify('수정 중인 글을 먼저 저장해 주세요.',true);state.doc=(await api('document/'+id)).document;state.dirty=false;renderDoc();view('workspace');step(3);}
function renderDoc(){const d=state.doc;if(!d)return;$('titleInput').value=d.article.title;$('sections').replaceChildren();d.article.sections.forEach((s,i)=>{const div=document.createElement('div');div.innerHTML=`<label for="heading${i}">소제목 ${i+1}</label><input id="heading${i}" maxlength="150" value="${esc(s.heading)}"><label for="text${i}">본문</label><textarea id="text${i}" rows="6">${esc(s.text)}</textarea>`;div.querySelectorAll('input,textarea').forEach(input=>input.oninput=dirty);$('sections').append(div);});$('docState').textContent=label(d);$('docState').className='pill '+(label(d)==='검토 완료'?'green':'amber');$('docMeta').textContent=`${d.keyword} · ${date(d.created_at)} · ${d.manual_edited?'수정본':'AI 초안'} · 사용 토큰 ${(d.usage?.totalTokenCount||0).toLocaleString()}`;$('warnings').innerHTML=(d.warnings||[]).map(w=>`<div class="warning-item">${esc(w)}</div>`).join('');links(d.sources,$('docSources'));$('editNote').textContent=d.review_note+(d.license_note?' '+d.license_note:'');$('preview').classList.add('hidden');$('preview').replaceChildren();$('saveEdit').disabled=true;}
function dirty(){state.dirty=true;$('saveEdit').disabled=false;if(typeof renderBlogPreview==='function')renderBlogPreview();lock();}
function currentEdit(){return{id:state.doc.id,revision:state.doc.revision,title:$('titleInput').value,sections:state.doc.article.sections.map((_,i)=>({heading:$('heading'+i).value,text:$('text'+i).value})),images:state.doc.images||[],presentation:state.doc.presentation||{},article_fields:typeof templateFields==='function'?templateFields():{}};}
async function saveEdit(){if(!state.doc||!state.dirty)return;state.doc=(await documentApi('document/edit',currentEdit())).document;state.dirty=false;renderDoc();await refresh();notify('수정본을 저장했습니다. 내용 확인 후 다시 검토 완료로 표시하세요.');}
async function markReviewed(){if(!state.doc)throw Error('검토할 글을 열어주세요.');if(state.dirty){notify('수정한 글과 사진을 먼저 저장하고 있어요.');await saveEdit();}state.doc=(await api('document/review',{id:state.doc.id,revision:state.doc.revision,confirmed:true})).document;renderDoc();await refresh();notify('현재 수정본을 검토 완료로 표시했습니다.');}
function renderPublish(){const d=state.doc;$('publishTitle').textContent=d.article.title;$('publication').replaceChildren();if(d.publication){const div=document.createElement('div');div.className='source-item';const a=document.createElement('a');a.href=d.publication.url;a.target='_blank';a.rel='noopener noreferrer';a.textContent=d.publication.state==='posted_manual'?'발행한 네이버 글 보기 ↗':'기존 비공개 게시 글 보기 ↗';const p=document.createElement('p');p.textContent=d.publication.state==='posted_manual'?'사용자가 발행 완료를 확인한 기록입니다.':d.revision>0?'기존 게시 글은 저장된 수정본과 다를 수 있습니다. 사이트 수정은 네이버에 반영되지 않습니다.':'로그인된 본인만 열람할 수 있는 테스트 게시 기록입니다.';if(d.publication.url)div.append(a);div.append(p);$('publication').append(div);}if(d.publish_request?.state==='waiting_connector'){const p=document.createElement('p');p.className='warning-item';p.textContent='비공개 게시 요청 대기 중 · 연결이 없어 실제 게시되지 않았습니다.';$('publication').append(p);}}
function renderHistory(){const rows=state.history;$('libraryCount').textContent=rows.length;$('statDrafts').textContent=rows.length;$('statReview').textContent=rows.filter(d=>label(d)==='검토 완료').length;$('statPublished').textContent=rows.filter(d=>['posted_private','posted_manual'].includes(d.publication?.state)).length;$('history').replaceChildren();if(!rows.length)$('history').innerHTML='<div class="empty">아직 저장한 글이 없습니다.</div>';rows.forEach(d=>{const row=document.createElement('div');row.className='history-row';row.innerHTML=`<div class="history-main"><strong>${esc(d.title)}</strong><span class="pill ${label(d)==='검토 완료'?'green':'amber'}">${label(d)}</span>${['posted_private','posted_manual'].includes(d.publication?.state)?'<span class="pill green">발행 기록</span>':''}${d.publish_request?.state==='waiting_connector'?'<span class="pill violet">게시 연결 대기</span>':''}<small>${esc(d.keyword)} · ${esc(date(d.created_at))} · 사용 토큰 ${(d.usage?.totalTokenCount||0).toLocaleString()}</small></div><button class="quiet">글 열기 →</button>`;row.querySelector('button').onclick=()=>action(()=>openDoc(d.id));const remove=document.createElement('button');remove.className='quiet';remove.textContent='삭제';remove.setAttribute('aria-label',d.title+' 삭제');remove.onclick=()=>action(()=>trashBlogPost(d));row.append(remove);$('history').append(row);});renderTrash();}
const jobLabels={completed:'완료',running:'실행 중',queued:'대기',failed:'실패',cancelled:'중단',no_material:'자료 부족',interrupted:'재시작으로 중단'};
function renderJob(){
 const j=state.job;if(!j)return;
 $('jobPanel').classList.remove('hidden');
 $('jobStage').textContent=j.state==='no_material'?(j.mode==='selected'?'선택한 주제 작성 보류':'현재 후보 작성 보류'):j.stage;
 $('jobInfo').textContent=`초안 ${j.documents.length}/${j.limit}개 · 건너뛴 주제 ${j.skipped.length}개`+(j.cancel_requested&&active(j)?' · 진행 중인 API 호출 이후 중단합니다.':'');
 $('cancelJob').classList.toggle('hidden',!active(j));$('cancelJob').disabled=j.cancel_requested;
 $('jobMotion').classList.toggle('done',!active(j));
 $('jobError').textContent=j.error||(j.state==='no_material'?(j.mode==='automatic'?'확인한 후보가 원문·근거 기준을 통과하지 못했습니다. 아래 보류 이유를 확인하거나 시간 범위를 넓혀 다시 탐색하세요.':j.skipped[0]?.reason):'')||'';
 $('jobResults').replaceChildren();
 j.documents.forEach(id=>{const b=document.createElement('button');b.className='quiet';b.textContent=(state.history.find(d=>d.id===id)?.title||'생성된 글')+' →';b.onclick=()=>action(()=>openDoc(id));$('jobResults').append(b);});
 if(j.skipped.length){const details=document.createElement('details');const summary=document.createElement('summary');summary.textContent=`주제별 보류 이유 ${j.skipped.length}개`;details.append(summary);const list=document.createElement('ul');list.className='job-skip-list';j.skipped.forEach(s=>{const item=document.createElement('li');const title=document.createElement('strong');title.textContent=s.keyword||'주제 이름 미제공';const reason=document.createElement('p');reason.textContent=s.reason||'보류 이유를 확인하지 못했습니다.';item.append(title,reason);list.append(item);});details.append(list);$('jobResults').append(details);}
 lock();
}
function renderActivity(){$('activityList').replaceChildren();if(!state.jobs.length)$('activityList').innerHTML='<div class="panel empty">아직 사이트에서 실행한 작업이 없습니다. 이전 게시 시험은 글 보관함에 있습니다.</div>';state.jobs.forEach(j=>{const div=document.createElement('div');div.className='panel log-panel';div.innerHTML=`<div class="row"><h2>${esc(j.stage)}</h2><span class="pill ${j.state==='completed'?'green':'amber'}">${jobLabels[j.state]||esc(j.state)}</span></div><p>${date(j.created_at)} · ${j.mode==='automatic'?'자동 주제 선택':'직접 선택'} · 초안 ${j.documents.length}/${j.limit}개</p>${j.error?`<p class="error-text">${esc(j.error)}</p>`:''}`;if(j.skipped.length){const details=document.createElement('details');details.innerHTML=`<summary>건너뛴 주제 ${j.skipped.length}개</summary><ul>${j.skipped.map(s=>`<li>${esc(s.keyword)} · ${esc(s.reason)}</li>`).join('')}</ul>`;div.append(details);}j.documents.forEach(id=>{const b=document.createElement('button');b.className='text-button';b.textContent='생성된 글 열기 →';b.onclick=()=>action(()=>openDoc(id));div.append(b);});$('activityList').append(div);});}
async function refresh(){const results=await Promise.all([signalApi('library'),api('jobs')]);state.history=results[0].documents;state.trashed=results[0].trashed||[];state.jobs=results[1].jobs;if(state.job)state.job=state.jobs.find(j=>j.id===state.job.id)||state.job;else state.job=state.jobs.find(active)||state.jobs[0]||null;renderHistory();renderActivity();renderJob();if(state.autoOpenJob===state.job?.id&&!active(state.job)){state.autoOpenJob=null;if(state.job.state==='completed'&&state.job.documents.length&&state.step===2&&!state.dirty)await openDoc(state.job.documents[0]);}}
async function trashBlogPost(doc){
 await signalApi('document/trash',{id:doc.id,revision:doc.revision||0});
 if(state.doc?.id===doc.id){state.doc=null;state.dirty=false;state.autoOpenJob=null;step(1);}
 await refresh();notify('글을 휴지통으로 옮겼습니다. 필요하면 복원하세요.');
}
function renderTrash(){
 $('emptyTrash').disabled=state.trashed.length===0;
 $('trashSummary').textContent=`휴지통 ${state.trashed.length}개`;$('trashList').replaceChildren();
 if(!state.trashed.length){$('trashList').textContent='삭제한 글이 없습니다.';return;}
 state.trashed.forEach(doc=>{const row=document.createElement('div');row.className='history-row';const title=document.createElement('span');title.textContent=doc.title;const button=document.createElement('button');button.className='quiet';button.textContent='복원';button.setAttribute('aria-label',doc.title+' 복원');button.onclick=()=>action(async()=>{await signalApi('document/restore',{id:doc.id});await refresh();notify('글을 보관함으로 복원했습니다.');});row.append(title,button);$('trashList').append(row);});
}
$('emptyTrash').onclick=()=>{
 if(state.busy||!state.trashed.length)return;
 const entries=state.trashed.map(({id,deleted_at})=>({id,deleted_at}));
 if(!window.confirm(`휴지통의 글 ${entries.length}개를 영구 삭제할까요?\n사이트에 저장된 글과 기록은 복원할 수 없습니다. 네이버에 발행된 글은 삭제되지 않습니다.`))return;
 return action(async()=>{
  $('emptyTrash').disabled=true;$('emptyTrashResult').textContent='휴지통을 비우고 있어요.';
  try{const result=await signalApi('library/empty-trash',{confirmed:true,entries});await refresh();$('emptyTrashResult').textContent=`글 ${result.deleted_count}개를 영구 삭제했습니다.`;}
  catch(error){$('emptyTrashResult').textContent=error.message;await refresh();}
  finally{$('emptyTrash').disabled=state.trashed.length===0;}
 });
};
function download(format){if(!state.doc)return;if(state.dirty)return notify('수정한 내용을 먼저 저장하세요.',true);const ext=format==='text'?'txt':format,a=document.createElement('a');a.href='/api/export/'+state.doc.id+'/'+ext;a.download='blog-'+state.doc.id+'.'+ext;document.body.append(a);a.click();a.remove();}
document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>view(b.dataset.view));document.querySelectorAll('[data-step]').forEach(b=>b.onclick=()=>step(Number(b.dataset.step)));
$('discover').onclick=()=>action(discover);$('trendWindow').onchange=()=>{state.manualRun=null;$('manualResults').replaceChildren();if(state.run)action(discover);};$('keywordSearchForm').onsubmit=e=>{e.preventDefault();action(searchKeyword);};$('filter').oninput=renderCandidates;$('blogRankMode').onchange=renderCandidates;$('backKeywords').onclick=()=>step(1);$('autoStart').onclick=()=>action(()=>startJob('automatic'));$('generate').onclick=()=>action(()=>startJob('selected'));$('refreshHistory').onclick=()=>action(refresh);$('titleInput').oninput=dirty;$('saveEdit').onclick=()=>action(saveEdit);$('markReviewed').onclick=()=>action(markReviewed);$('toPublish').onclick=()=>step(4);
$('signalSource').onchange=()=>{if(state.run)action(discover);};
$('newsFilter').onchange=()=>{state.providerFilter='all';renderCandidates();};
$('retrySources').onclick=()=>action(loadSelectedSources);$('refUrl').oninput=lock;$('refText').oninput=lock;
$('connections').append(...$('signalConnections').children);$('signalConnections').remove();
$('naverSearchForm').onsubmit=e=>{e.preventDefault();action(async()=>{await signalApi('signals/configure',{NAVER_CLIENT_ID:$('naverClientId').value.trim(),NAVER_CLIENT_SECRET:$('naverClientSecret').value.trim()});$('naverClientId').value='';$('naverClientSecret').value='';renderSignalStatus(await signalApi('signals/status'));notify('네이버 API 키를 이 컴퓨터에 저장했습니다. 새 키워드 찾기를 누르면 사용합니다.');});};
$('closeKeywordInfo').onclick=()=>$('keywordDialog').close();
$('cancelJob').onclick=()=>action(async()=>{state.job=(await api('jobs/cancel',{id:state.job.id})).job;renderJob();notify('중단을 요청했습니다. 진행 중인 API 호출은 완료된 후 멈춥니다.');});
$('togglePreview').onclick=()=>{if(state.dirty)return notify('게시 미리보기에는 저장된 글이 표시됩니다. 수정본을 먼저 저장하세요.',true);const d=state.doc;$('preview').innerHTML=`<h2>${esc(d.article.title)}</h2>`+(d.content_mode==='headlines'?'<p class="subtle">기사 제목을 바탕으로 정리한 짧은 요약입니다. 기사 원문이나 공식 발표 전문을 확인한 결과는 아닙니다.</p>':'')+d.article.sections.map(s=>`<h3>${esc(s.heading)}</h3><p>${esc(s.text)}</p>`).join('')+`<p class="subtle">${esc(d.license_note||'')}</p>`;$('preview').classList.toggle('hidden');};
$('copy').onclick=()=>action(async()=>{if(state.dirty)throw Error('수정한 내용을 먼저 저장하세요.');try{await navigator.clipboard.writeText(state.doc.plain);notify('출처와 안내 문구를 포함한 전체 본문을 복사했습니다.');}catch{let box=$('manualCopy');if(!box){const div=document.createElement('div');div.innerHTML='<label for="manualCopy">복사할 전체 본문</label><textarea id="manualCopy" rows="8" readonly></textarea>';$('step4').append(div);box=$('manualCopy');}box.value=state.doc.plain;box.focus();box.select();let copied=false;try{copied=document.execCommand('copy');}catch{}notify(copied?'전체 본문을 복사했습니다.':'전체 본문을 선택했습니다. Ctrl+C로 복사하세요.');}});document.querySelectorAll('[data-format]').forEach(b=>b.onclick=()=>download(b.dataset.format));
window.addEventListener('beforeunload',e=>{if(state.dirty){e.preventDefault();e.returnValue='';}});
async function init(){try{const s=await signalApi('ai/status');$('geminiState').textContent=s.ai_ready?'키 연결됨':'API 키 필요';$('geminiState').className='pill '+(s.ai_ready?'green':'amber');$('geminiInfo').textContent=s.model+' · 작성 및 AI 대조';await refresh();lock();}catch(e){notify(e.message,true);}}
setInterval(async()=>{if(state.polling||document.hidden)return;state.polling=true;try{if(active(state.job)){const was=state.job.state;await refresh();if(was!==state.job.state&&!active(state.job))notify(state.job.state==='completed'?'초안 생성이 완료됐습니다. 생성된 글을 열어 검토하세요.':state.job.error||state.job.stage,['failed','no_material'].includes(state.job.state));}}catch(e){notify(e.message,true);}finally{state.polling=false;}},2500);
init();
signalApi('signals/status').then(renderSignalStatus).catch(e=>{$('signalSummary').textContent='화제 수집 연결 확인 필요';$('signalStatuses').textContent=e.message;});
