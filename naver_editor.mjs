
import {createRequire} from 'node:module';
import {existsSync,readdirSync,readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const require=createRequire(import.meta.url);

const {chromium}=(()=>{
 for(const id of ['playwright-core','playwright'])
  try {return require(id);} catch {}
 throw Error('Playwright를 찾지 못했습니다. 입력 도우미 설치를 다시 실행하세요.');
})();
export function isBlankEditorSnapshot(snapshot) {
 return snapshot.titlePlaceholder===true&&snapshot.nonTextComponents===0
  &&String(snapshot.bodyNodeText||'').replace(/\s+/g,'')==='';
}
export function requireBlankEditorSnapshot(snapshot) {
 if(!isBlankEditorSnapshot(snapshot))throw Error('네이버 편집기에 기존 글이 있어 입력하지 않았습니다. 기존 글을 보관하고 빈 편집기를 준비하세요.');
}
export function typographyMatches(actual,role) {
 const size=role==='heading'?[21,24]:role==='caption'?[11,11]:role==='references'?[11,13]:[16,17];
 return actual.align===(role==='caption'?'center':'left')&&actual.font>=size[0]&&actual.font<=size[1]
  &&actual.italic!==true
  &&(role!=='caption'||actual.color===undefined||actual.color==='rgb(119, 119, 119)')
  &&(!['body','intro','ending'].includes(role)||actual.fullyBold!==true)
  &&(role!=='heading'||actual.bold!==false)
  &&(role==='heading'||(role==='caption'?actual.leading>=1.5&&actual.leading<=1.65:actual.leading>=1.69&&actual.leading<=1.81));
}
export function imagePresentationMatches(actual) {
 return actual.centered===true&&actual.height>0&&actual.height<=524;
}
export function inputFailureMessage(error,phase) {
 const message=String(error?.message||'');
 if(/^(전용 Chrome|네이버 편집기|Chrome 편집기|설정된 블로그|글과 사진|준비된 사진|본문 입력|제목 입력|사진 업로드|사진 개수|사진 배치|문단 배치|지원하지 않는)/.test(message))return message;
 const reason=message==='clipboard timeout'?'클립보드 준비 시간을 초과했습니다.':error?.name==='TimeoutError'?'편집기의 응답 시간을 초과했습니다.':'편집기의 입력 위치를 확인하지 못했습니다.';
 if(String(phase).startsWith('발행'))
  return `네이버 편집기 발행 중단 · ${phase}: ${reason} 발행되지 않았을 수 있으니 Chrome과 블로그를 확인하세요. 자동 재시도하지 않습니다.`;
 return `본문 입력 중단 · ${phase}: ${reason} 부분 입력된 글을 확인하세요. 자동 재시도하지 않습니다.`;
}
export async function finishFormatting(apply,verify,describe) {
 try {return await apply();}
 catch(error) {
  // 서식만 실패했을 수 있어서 제목, 글, 사진부터 다시 확인
  const result=await verify();
  if(result.verification?.content!==true)throw error;
  return {...result,formatting_issue:describe(error),warnings:[...(result.warnings||[]),
   '글·사진 입력은 완료됐습니다. '+describe(error)+' Chrome에서 남은 서식을 확인하세요. 재전송하지 않았습니다.']};
 }
}
export async function setCaptionColor(frame) {
 const trigger=frame.locator('button[data-name="font-color"]').first();

 if(await trigger.getAttribute('aria-expanded')!=='true')await trigger.click({timeout:4000});
 await frame.locator('button.se-color-palette[data-color="#777777"]:visible').last().click({timeout:4000});
}
export async function selectEditorParagraph(page,paragraph) {
 // 사진 선택을 먼저 풀어야 다음 문단을 누를 수 주의
 await page.keyboard.press('Escape');
 await new Promise(resolve=>setTimeout(resolve,150));
 await paragraph.evaluate(el=>el.scrollIntoView({block:'center',inline:'nearest'}));
 const text=paragraph.locator('.__se-node').filter({hasText:/\S/}).first();
 await (await text.count()?text:paragraph).click({clickCount:3,timeout:4000});
 await new Promise(resolve=>setTimeout(resolve,150));
}
export function paragraphNeedsFormatting(current,role,bold) {
 const size=role==='heading'?24:role==='caption'||role==='references'?11:16;
 const leading=role==='heading'?1.5:role==='caption'?1.6:1.8;
 const expectedBold=['body','intro','ending'].includes(role)&&current.allBold?false:bold;
 return !current.family||current.sizes.some(s=>s!==size+'px')||current.italic
  ||current.align!==(role==='caption'?'center':'left')
  ||current.leading.some(s=>Math.abs(s-leading)>.01)
  ||(role==='caption'&&current.colors.some(s=>s!=='rgb(119, 119, 119)'))
  ||(expectedBold!==undefined&&current.allBold!==expectedBold);
}
export async function positionGapCaret(page,direction) {

 if(direction==='before')await page.keyboard.press('ArrowUp');
 await new Promise(resolve=>setTimeout(resolve,150));
}
export async function editorSourceLinks(frame) {
 return frame.locator('.se-component a[href],.se-component .se-link[data-href]').evaluateAll(els=>els.map(el=>el.getAttribute('href')||el.getAttribute('data-href')));
}
export function sourceLinksMatch(actual,expected) {
 const normalizeUrl=value=>{try {const url=new URL(value);return ['http:','https:'].includes(url.protocol)?url.href:null;}catch{return null;}};
 const addresses=new Set(actual.map(normalizeUrl).filter(Boolean));
 return expected.every(address=>{const normalized=normalizeUrl(address);return normalized!==null&&addresses.has(normalized);});
}
function recordedCompleteAttempt(failure) {
 if(!failure?.images_done)return null;
 const root=new URL('./transfers/',import.meta.url);
 const attempts=[];
 for(const id of readdirSync(root)) {
  if(!/^[a-f0-9]{16}$/.test(id))continue;
  try {
   const job=JSON.parse(readFileSync(new URL(id+'/job.json',root),'utf8'));
   const manifest=JSON.parse(readFileSync(new URL(id+'/manifest.json',root),'utf8'));
   if(['failed','ready_with_warnings'].includes(job.state)&&job.images_done===failure.images_done&&job.blocks_done===failure.blocks_done
      &&job.images_done===manifest.image_count&&job.blocks_done>=manifest.blocks.length-1)
    attempts.push({id,created:job.created_at,manifest});
  }catch{}
 }
 return attempts.sort((a,b)=>b.created.localeCompare(a.created))[0]||null;
}
function latestTransferredManifest() {
 const root=new URL('./transfers/',import.meta.url),rows=[];
 for(const id of readdirSync(root)) {
  if(!/^[a-f0-9]{16}$/.test(id))continue;
  try {
   const job=JSON.parse(readFileSync(new URL(id+'/job.json',root),'utf8'));
   if(!['ready','ready_with_warnings'].includes(job.state))continue;
   const manifest=JSON.parse(readFileSync(new URL(id+'/manifest.json',root),'utf8'));
   const doc=JSON.parse(readFileSync(new URL('./output/'+manifest.document_id+'/draft.json',import.meta.url),'utf8'));
   if((doc.revision||0)!==manifest.revision)continue;
   rows.push({id,created:job.created_at,manifest});
  }catch{}
 }
 return rows.sort((a,b)=>b.created.localeCompare(a.created))[0]||null;
}
export function publicationTags(tags) {
 return [...new Set((Array.isArray(tags)?tags:[]).filter(t=>typeof t==='string').map(t=>t.normalize('NFKC').replace(/[\s\u200B-\u200D\uFEFF]+/g,'').replace(/^#+/,''))
  .filter(t=>t.length>0&&t.length<=30))].slice(0,8);
}
export async function fillPublicationTags(frame,tags) {
 const expected=publicationTags(tags);
 if(!expected.length)return {tags:[],metadata_status:'no_tags'};
 const input=frame.locator('input#tag-input');
 if(!await input.isVisible()) {
  // 여기서는 발행 설정 창만 열기
  await frame.locator('button[data-click-area="tpb.publish"]').click({timeout:5000});
 }
 await input.waitFor({state:'visible',timeout:5000});
 const area=input.locator('xpath=../..');
 await input.fill('',{timeout:4000});
 for(const tag of expected) {
  const chip=area.getByText('#'+tag,{exact:true});
  if(await chip.count())continue;
  await input.fill(tag,{timeout:4000});
  await input.press('Enter',{timeout:4000});
  await chip.waitFor({state:'visible',timeout:4000});
  await input.fill('',{timeout:4000});
 }
 return {tags:expected,metadata_status:'tags_entered_category_manual'};
}
export function categoryPattern(category) {
 const allowed=['연예·방송','스포츠','생활정보','IT·테크','경제·정책','화제·이슈'];
 if(!allowed.includes(category))throw Error('네이버 편집기 카테고리 분류를 확인하세요.');
 return new RegExp('^\\s*'+category.split('·').join('[·ㆍ・\\s]*')+'\\s*(?:\\(\\d+\\))?\\s*$','i');
}
export async function fillPublicationCategory(frame,category) {
 const pattern=categoryPattern(category);
 const tagInput=frame.locator('input#tag-input');
 if(!await tagInput.isVisible())await frame.locator('button[data-click-area="tpb.publish"]').click({timeout:5000});
 await tagInput.waitFor({state:'visible',timeout:5000});

 let row=frame.getByText('카테고리',{exact:true}).first();
 let control;
 for(let depth=0;depth<4;depth++) {
  row=row.locator('xpath=..');
  const controls=row.locator('select,button,[role="combobox"],a').filter({visible:true});
  if(await controls.count()===1){control=controls.first();break;}
 }
 if(!control)throw Error('네이버 편집기 카테고리 선택란을 찾지 못했습니다.');
 if(await control.evaluate(el=>el.tagName==='SELECT')) {
  const options=await control.locator('option').evaluateAll(els=>els.map(el=>({label:el.textContent.trim(),value:el.value})));
  const option=options.find(o=>pattern.test(o.label));
  if(!option)throw Error('네이버 편집기에 '+category+' 카테고리가 없습니다.');
  await control.selectOption(option.value,{timeout:4000});
  const selected=await control.locator('option:checked').textContent();
  if(!pattern.test(selected))throw Error('네이버 편집기 카테고리 선택을 확인하지 못했습니다.');
 } else {
  if(!pattern.test((await control.innerText()).trim())) {
   await control.click({timeout:4000});
   const choice=frame.getByText(pattern).filter({visible:true}).last();
   if(!await choice.count())throw Error('네이버 편집기에 '+category+' 카테고리가 없습니다.');
   await choice.click({timeout:4000});
  }
  const deadline=Date.now()+4000;
  while(!pattern.test((await control.innerText()).trim())) {
   if(Date.now()>deadline)throw Error('네이버 편집기 카테고리 선택을 확인하지 못했습니다.');
   await new Promise(resolve=>setTimeout(resolve,100));
  }
 }
 return {category,category_status:'selected'};
}
export async function fillPublicationMetadata(frame,payload) {
 const result={warnings:[]};

 try {Object.assign(result,await fillPublicationTags(frame,payload.tags));}
 catch {result.warnings.push('태그 자동 입력을 완료하지 못했습니다. 발행 설정에서 태그를 확인하세요.');}
 try {Object.assign(result,await fillPublicationCategory(frame,payload.category));}
 catch {result.category_status='check_required';result.warnings.push((payload.category||'추천')+' 카테고리를 자동 선택하지 못했습니다. 네이버 발행 설정에서 확인하세요.');}
 result.metadata_status=result.category_status==='selected'&&Array.isArray(result.tags)?'category_and_tags_entered':'metadata_check_required';
 return result;
}
export const VISIBILITY={private:{id:'open_private',label:'비공개'},public:{id:'open_public',label:'전체공개'}};
export function publishedPostUrl(blogId,url) {

 try {
  const parsed=new URL(url);
  if(!['blog.naver.com','m.blog.naver.com'].includes(parsed.hostname))return null;
  const path=parsed.pathname.match(new RegExp('^/'+blogId+'/(\\d+)$'));
  const logNo=path?.[1]||(parsed.pathname==='/PostView.naver'&&parsed.searchParams.get('blogId')===blogId?parsed.searchParams.get('logNo'):null);
  return /^\d+$/.test(logNo||'')?'https://blog.naver.com/'+blogId+'/'+logNo:null;
 } catch {return null;}
}
export function countOccurrences(haystack,needle) {
 return needle?haystack.split(needle).length-1:0;
}
export function occurrenceCounter(normalize) {
 // 설명이 같은 사진은 같은 문구가 몇 번째 나왔는지로 구분
 const seen=new Map();
 return text=>{const key=normalize(text),n=seen.get(key)||0;seen.set(key,n+1);return n;};
}
export function componentAppended(rows,index) {
 if(index<0||index>=rows.length)return false;
 // 새 요소 뒤에 내용이 남아 있으면 글 중간에 잘못 들어간 상태다

 return rows.slice(index+1).every(row=>/\bse-text\b/.test(row.classes)&&!String(row.text||'').trim());
}
export async function execute(command,payload,session,emit) {
 let {browser,context,loginPage}=session;
 let lastEditor=null;
 let phase='전용 Chrome 편집기 확인',imagesDone=0,blocksDone=0;
const normalize = value => String(value||'').normalize('NFKC').replace(/\s+/g,'');
const pause = ms => new Promise(resolve=>setTimeout(resolve,ms));
const editorUrl = id => 'https://blog.naver.com/'+id+'?Redirect=Write&';
function validateId(id) {if(id!=='your_blog_id')throw Error('설정된 블로그에서만 입력할 수 있습니다.');}

async function ensureBrowser() {
 if(context && browser?.isConnected()) return;

 browser = await chromium.launch({channel:'chrome',headless:false,timeout:25000});
 context = await browser.newContext({viewport:null});
 context.setDefaultTimeout(15000);
 await context.grantPermissions(['clipboard-read','clipboard-write'],{origin:'https://blog.naver.com'});
 browser.on('disconnected',()=>{context=null;loginPage=null;session.context=null;session.loginPage=null;});
 loginPage=null;
}
function frameFor(page,id) {
 return page.frames().find(frame=>{
  try {const url=new URL(frame.url());return url.hostname==='blog.naver.com'&&url.pathname==='/PostWriteForm.naver'&&url.searchParams.get('blogId')===id;}
  catch{return false;}
 });
}
async function editor(page,id,timeout=20000) {
 const until=Date.now()+timeout;let authSince=0;
 while(Date.now()<until) {
  if(page.isClosed()) throw Error('Chrome 편집기 창이 닫혔습니다. 연결을 다시 열어주세요.');
  if(new URL(page.url()).hostname==='nid.naver.com') {if(!authSince)authSince=Date.now();if(Date.now()-authSince>4000)throw Error('전용 Chrome에서 네이버에 직접 로그인한 뒤 다시 실행하세요.');} else authSince=0;
  const frame=frameFor(page,id);
  if(frame && await frame.locator('.se-section-documentTitle').isVisible().catch(()=>false)
      && await frame.locator('iframe[id^="input_buffer"]').count())return frame;
  await pause(250);
 }
 throw Error('네이버 편집기를 열지 못했습니다. 로그인·추가 인증·블로그 계정을 Chrome에서 확인하세요.');
}
async function open(payload) {
 validateId(payload.blog_id);await ensureBrowser();
 if(!loginPage||loginPage.isClosed()||(!frameFor(loginPage,payload.blog_id)&&new URL(loginPage.url()).hostname==='blog.naver.com')) {
  loginPage=await context.newPage();
  await loginPage.goto(editorUrl(payload.blog_id),{waitUntil:'domcontentloaded',timeout:25000});
 }
 await loginPage.bringToFront();
 try {
  const frame=await editor(loginPage,payload.blog_id,4000);
  if(await hasDraftPrompt(frame))return {browser:'connected',waiting_user:true,note:'네이버 편집기에 작성 중인 글 안내가 있습니다. 기존 글을 보관하거나 빈 편집기를 준비하세요.'};
  // 커서가 안 넘어간 경우 편집기의 문단 추가 버튼을 사용

  let append_ready=false;
  if(session.last_failure?.message?.startsWith('본문 입력 위치를 만들지 못했습니다.')) {
   await atEnd(loginPage,frame);
   append_ready=true;session.last_failure=null;
  }
  const editor_snapshot=await frame.locator('body').evaluate(body=>({
   images:body.querySelectorAll('.se-component.se-image img.se-image-resource').length,
   components:Array.from(body.querySelectorAll('.se-component')).map(el=>({
    classes:el.className,paragraphs:el.querySelectorAll('.se-text-paragraph').length,
    text:(el.innerText||'').slice(0,60)
   })),
   tailParagraphs:Array.from(body.querySelectorAll('.se-section-text .se-text-paragraph')).slice(-3).map(el=>({
    text:(el.textContent||'').slice(0,60),classes:el.closest('.se-component')?.className,
    align:getComputedStyle(el).textAlign,rectangle:{x:el.getBoundingClientRect().x,y:el.getBoundingClientRect().y}
   })),
   hasAppendButton:!!body.querySelector('button.se-canvas-bottom-button')
  }));
  const attempt=recordedCompleteAttempt(session.last_failure);
  let verification_result;
  if(attempt&&normalize(await frame.locator('.se-section-documentTitle').innerText())===normalize(attempt.manifest.title)) {
   try {
    const manifest={...attempt.manifest,blocks:await visibleBlocks(frame,attempt.manifest.blocks)};
    verification_result=await verificationReport(loginPage,frame,manifest);
    if(session.last_failure?.phase?.includes('서식')) {
     verification_result=await formatSafely(loginPage,frame,manifest);
     if(!verification_result.formatting_issue)session.last_failure=null;
    }
    await loginPage.screenshot({path:fileURLToPath(new URL('./transfers/'+attempt.id+'/editor-verified.png',import.meta.url)),fullPage:true}).catch(()=>{});
   } catch {verification_result={verification:{content:false},note:'현재 글의 모든 문단·사진·배치가 확인되지는 않았습니다. 재전송하지 않았습니다.'};}
  }
  const tagAttempt=latestTransferredManifest();
  let tagResult;
  if(tagAttempt&&normalize(await frame.locator('.se-section-documentTitle').innerText())===normalize(tagAttempt.manifest.title)) {
   try {
    phase='태그 입력 전 기존 본문 확인';
    const report=await verificationReport(loginPage,frame,{...tagAttempt.manifest,blocks:await visibleBlocks(frame,tagAttempt.manifest.blocks)});
    phase='태그 등록 확인';
    if(report.verification.content)tagResult=await fillPublicationMetadata(frame,tagAttempt.manifest);
   }catch(error) {tagResult={metadata_status:'tags_check_required',phase,error:inputFailureMessage(error,phase)};}
   await loginPage.screenshot({path:fileURLToPath(new URL('./transfers/'+tagAttempt.id+'/tags-entered.png',import.meta.url)),fullPage:true}).catch(()=>{});
  }
  return {browser:'connected',note:tagResult?.metadata_status==='category_and_tags_entered'?'현재 글의 카테고리와 태그를 입력했습니다. 발행 설정을 확인한 뒤 직접 발행하세요.':tagResult?.warnings?.length?tagResult.warnings.join(' '):verification_result?.verification?.content?'이미 입력된 글·사진을 확인했습니다. 재전송하지 않았습니다.':'전용 Chrome 연결됨. 글을 선택해 옮기세요.',tag_result:tagResult,editor_snapshot,append_ready,
   checked_transfer_id:attempt?.id,verification_result};
 }
 catch(error) {return {browser:browser?.isConnected()?'connected':'login_required',note:inputFailureMessage(error,phase),
  editor_candidates:context.pages().map(p=>({closed:p.isClosed(),page:new URL(p.url()).hostname+new URL(p.url()).pathname,
   frames:p.frames().map(f=>{try{const u=new URL(f.url());return u.hostname+u.pathname;}catch{return '';}})}))};}
}
async function paste(page,frame,text,rich) {
 const inputPhase=phase;
 phase=inputPhase+' · 클립보드 준비';

 await frame.evaluate(async ({text,rich})=>{
  const operation=rich ? navigator.clipboard.write([new ClipboardItem({
   'text/plain':new Blob([text],{type:'text/plain'}),
   'text/html':new Blob([rich],{type:'text/html'})})]) : navigator.clipboard.writeText(text);
  await Promise.race([operation,new Promise((_,reject)=>setTimeout(()=>reject(Error('clipboard timeout')),5000))]);
 },{text,rich});
 phase=inputPhase+' · 붙여넣기';
 await page.keyboard.press('Control+V');
}
async function atEnd(page,frame) {
 // 마지막 요소가 사진이나 인용구일 수도 주의
 const components=frame.locator('.se-component').filter({hasNot:frame.locator('.se-section-documentTitle')});
 let tail=components.last();
 await tail.waitFor({state:'visible',timeout:12000});
 if(!(await tail.getAttribute('class')).split(/\s+/).includes('se-text')) {

  await frame.getByRole('button',{name:'본문 추가',exact:true}).click();
  const deadline=Date.now()+5000;
  while(!(await components.last().getAttribute('class')).split(/\s+/).includes('se-text')) {
   if(Date.now()>deadline)throw Error('본문 입력 위치를 만들지 못했습니다. 사진·인용구 뒤의 빈 문단을 Chrome에서 확인하세요.');
   await pause(150);
  }
  tail=components.last();
 }
 const paragraph=tail.locator('.se-text-paragraph').last();
 await paragraph.waitFor({state:'visible',timeout:12000});
 // 네이버 내부 커서와 브라우저 선택 영역이 달라서 입력 뒤에 위치를 확인


 await page.keyboard.press('Escape');
 await paragraph.scrollIntoViewIfNeeded({timeout:4000});
 const leaf=paragraph.locator('.__se-node').last();
 const target=await leaf.count()&&(await leaf.textContent()).trim()?leaf:paragraph;
 const height=await target.evaluate(el=>el.getBoundingClientRect().height);
 await target.click({position:{x:2,y:Math.max(2,height-3)},timeout:4000});
 await pause(350);
 await page.keyboard.press('End');
 await pause(350);
}
async function blankSnapshot(frame) {
 return frame.locator('body').evaluate(body=>({
  titlePlaceholder:!!body.querySelector('.se-section-documentTitle .se-placeholder'),
  bodyNodeText:Array.from(body.querySelectorAll('.se-section-text .__se-node')).map(el=>el.textContent).join(''),
  nonTextComponents:Array.from(body.querySelectorAll('.se-component')).filter(el=>!el.querySelector('.se-section-documentTitle')&&!el.querySelector('.se-section-text')).length
 }));
}
async function hasDraftPrompt(frame) {
 return frame.getByText(/작성\s*중인\s*글이\s*있습니다/).isVisible().catch(()=>false);
}
async function textCount(frame,text) {
 return countOccurrences(normalize(await frame.locator('.se-component').allTextContents().then(t=>t.join('\n'))),normalize(text));
}
async function waitText(frame,text,timeout=12000,atLeast=1) {
 // 같은 캡션이 이미 있을 때는 문구 개수가 늘어야 입력 완료다

 const until=Date.now()+timeout;
 while(Date.now()<until) {
  if(await textCount(frame,text)>=atLeast)return;
  await pause(150);
 }
 throw Error('본문 입력을 확인하지 못했습니다. 부분 입력된 Chrome 편집기를 확인하세요. 자동 재시도하지 않습니다.');
}
async function nativeComponent(frame,kind) {
 const name=kind==='quote'?'인용구 추가':'구분선 추가';
 const choice=kind==='quote'?'인용구 선택':'구분선 선택';
 const pattern=kind==='quote'?/quotation|quote/i:/horizontal|separator/i;
 const before=await frame.locator('.se-component').evaluateAll(els=>els.map(el=>({id:el.id,classes:el.className,text:el.textContent})));
 await frame.getByRole('button',{name,exact:true}).click();
 const selections=frame.getByRole('button',{name:choice,exact:true});
 for(let i=0;i<await selections.count();i++)if(await selections.nth(i).isVisible()) {await selections.nth(i).click();break;}
 const until=Date.now()+7000;
 while(Date.now()<until) {
  const components=frame.locator('.se-component');
  const rows=await components.evaluateAll(els=>els.map((el,index)=>({index,id:el.id,classes:el.className,text:Array.from(el.querySelectorAll('.__se-node')).map(n=>n.textContent).join('')})));
  const inserted=rows.filter(c=>pattern.test(c.classes)&&!before.some(b=>b.id===c.id));
  if(inserted.length===1) {
   const item=inserted[0];
   if(!componentAppended(rows,item.index))
    throw Error('문단 배치 순서 오류: '+name+'가 기존 본문 앞에 삽입되어 입력을 멈췄습니다. Chrome의 기존 글을 확인하세요. 재전송하지 않았습니다.');
   return components.nth(item.index);
  }
  if(inserted.length>1)throw Error('문단 배치 순서 오류: 새 컴포넌트를 하나로 확인하지 못했습니다. Chrome 편집기를 확인하세요.');
  await pause(150);
 }
 throw Error('네이버의 '+name+' 컴포넌트를 확인하지 못했습니다. 부분 입력된 글을 확인하세요.');
}

async function verifyTypography(frame,blocks) {
 const rows=await frame.locator('.se-component .se-text-paragraph').evaluateAll(els=>els.map(el=>{
  const node=el.querySelector('.__se-node')||el,css=getComputedStyle(node),pcss=getComputedStyle(el);

  const font=parseFloat(css.fontSize),line=parseFloat(css.lineHeight);
  const leaves=Array.from(el.querySelectorAll('.__se-node,.__se-node *')).filter(n=>!n.children.length&&n.textContent);
  const bold=leaves.length>0&&leaves.every(n=>parseInt(getComputedStyle(n).fontWeight)>=600);
  return {text:el.textContent,align:pcss.textAlign,font,leading:line/font,bold,fullyBold:bold,color:css.color,
   italic:leaves.some(n=>getComputedStyle(n).fontStyle==='italic')};
 }));
 const occurrence=occurrenceCounter(normalize);
 for(const block of blocks) {
  if(block.kind==='divider')continue;
  const role=block.kind==='image'?'caption':block.role;
  const parts=block.kind==='image'?[block.caption]:block.verification_parts||block.text.split(/\n+/).filter(Boolean);
  for(const part of parts) {
   const row=rows.filter(r=>normalize(r.text)===normalize(part))[occurrence(part)];
   if(!row||!typographyMatches(row,role))
    throw Error('네이버 문단·사진 설명의 글자 크기·정렬·줄간격을 확인하지 못했습니다. Chrome에서 서식을 확인하세요.');
  }
 }
}
async function visibleBlocks(frame,blocks) {

 return frame.evaluate(blocks=>blocks.map(block=>{
  if(!block.html||!['text','quote'].includes(block.kind))return block;
  const body=new DOMParser().parseFromString(block.html,'text/html').body;
  return {...block,text:body.textContent,verification_parts:Array.from(body.querySelectorAll('p')).map(p=>p.textContent).filter(Boolean)};
 }),blocks);
}
async function verificationReport(page,frame,payload) {
 if(normalize(await frame.locator('.se-section-documentTitle').innerText())!==normalize(payload.title))
  throw Error('제목 입력 내용이 준비한 글과 다릅니다. 편집기를 확인하세요.');
 const photos=frame.locator('.se-component.se-image img.se-image-resource');
 if(await photos.count()!==payload.image_count)throw Error('사진 개수가 준비한 글과 다릅니다. Chrome 편집기를 확인하세요.');
 const ready=await photos.evaluateAll(els=>els.every(el=>el.complete&&el.naturalWidth>0));
 if(!ready)throw Error('사진 업로드 완료를 확인하지 못했습니다.');
 for(const block of payload.blocks)if(block.kind!=='divider')await waitText(frame,block.kind==='image'?block.caption:block.text,1500);
 const content=await frame.locator('.se-component').evaluateAll(els=>els.filter(el=>!el.querySelector('.se-section-documentTitle')).map(el=>({text:el.innerText||'',image:!!el.querySelector('img.se-image-resource')})));
 let cursor=0;
 for(const block of payload.blocks) {
  if(block.kind==='image') {
   while(cursor<content.length&&!content[cursor].image)cursor++;
   if(cursor>=content.length)throw Error('사진 배치 순서를 확인하지 못했습니다. 편집기를 확인하세요.');
   cursor++;
  } else if(block.kind!=='divider') {
   const marker=normalize(block.text).slice(0,30);
   while(cursor<content.length&&!normalize(content[cursor].text).includes(marker))cursor++;
   if(cursor>=content.length)throw Error(`문단 배치 순서를 확인하지 못했습니다. 편집기를 확인하세요. (${payload.blocks.indexOf(block)+1}번째 블록 · ${block.role||block.kind} · "${normalize(block.text).slice(0,20)}…")`);
  }
 }
 const warnings=[];
 try {await verifyTypography(frame,payload.blocks);}
 catch {warnings.push('글·사진은 입력됐지만 일부 문단의 글자 크기·정렬·줄간격은 Chrome에서 확인해야 합니다.');}
 const imageStyles=await photos.evaluateAll(els=>els.map(el=>({
  centered:el.closest('.se-section-image')?.classList.contains('se-section-align-center')===true,
  height:el.getBoundingClientRect().height
 })));
 const imagesCentered=imageStyles.every(imagePresentationMatches);
 if(!imagesCentered)warnings.push('일부 사진의 가운데 정렬·크기는 Chrome에서 확인해야 합니다.');
 try {
  const actualLinks=await editorSourceLinks(frame);
  const expectedLinks=payload.blocks.flatMap(block=>block.links||[]);
  if(!sourceLinksMatch(actualLinks,expectedLinks))
   warnings.push('출처 문구는 입력됐지만 일부 원문 링크의 연결 주소는 Chrome에서 확인해야 합니다.');
 } catch {warnings.push('출처 링크 확인을 완료하지 못했습니다. Chrome에서 원문 링크를 확인하세요.');}
 return {browser:'connected',editor_url:page.url(),images_done:payload.image_count,blocks_done:payload.blocks.length,published:false,
  category:payload.category,tags:payload.tags,metadata_status:'publication_panel_required',warnings,
  verification:{content:true,typography:!warnings.some(w=>w.includes('문단')),images_centered:imagesCentered,links:!warnings.some(w=>w.includes('링크'))}};
}
async function option(frame,name,value) {
 phase='네이버 서식 · '+name+' '+value;
 const trigger=frame.locator('button[data-name="'+name+'"]:not([data-value])').first();
 await trigger.click({timeout:4000});
 await frame.locator('button[data-name="'+name+'"][data-value="'+value+'"]:visible').click({timeout:4000});
}
async function selectParagraph(page,paragraph) {
 await selectEditorParagraph(page,paragraph);
 await pause(70);
}
async function styleParagraph(page,frame,paragraph,role,{bold}={}) {
 phase='네이버 서식 · '+({caption:'사진 설명',heading:'소제목',references:'출처',summary:'핵심 요약'}[role]||'본문')+' 문단 선택';
 const current=await paragraph.evaluate(el=>{
  const nodes=Array.from(el.querySelectorAll('.__se-node'));
  const leaves=Array.from(el.querySelectorAll('.__se-node,.__se-node *')).filter(n=>!n.children.length&&n.textContent);
  return {sizes:nodes.map(n=>getComputedStyle(n).fontSize),colors:leaves.map(n=>getComputedStyle(n).color),family:nodes.every(n=>getComputedStyle(n).fontFamily.includes('nanumgothic')),
   leading:nodes.map(n=>parseFloat(getComputedStyle(n).lineHeight)/parseFloat(getComputedStyle(n).fontSize)),
   allBold:leaves.length>0&&leaves.every(n=>parseInt(getComputedStyle(n).fontWeight)>=600),italic:leaves.some(n=>getComputedStyle(n).fontStyle==='italic'),align:getComputedStyle(el).textAlign};
 });

 if(!paragraphNeedsFormatting(current,role,bold))return;
 await selectParagraph(page,paragraph);
 const size=role==='heading'?'fs24':role==='caption'?'fs11':role==='references'?'fs11':'fs16';
 if(!current.family&&await frame.locator('button.se-font-family-toolbar-button').isVisible().catch(()=>false))await option(frame,'font-family','nanumgothic');
 if(current.sizes.some(s=>s!==size.slice(2)+'px'))await option(frame,'font-size',size);
 const italic=frame.locator('button[data-name="italic"]').first();
 if(await italic.count()&&(await italic.getAttribute('class')).includes('se-is-selected'))await italic.click();
 const weight=frame.locator('button[data-name="bold"]').first();
 // 소제목 다음 문단까지 굵게 들어가는 경우를 수정
 if(['body','intro','ending'].includes(role)&&current.allBold)bold=false;
 if(bold!==undefined&&((await weight.getAttribute('class')).includes('se-is-selected'))!==bold)await weight.click();
 const align=role==='caption'?'center':'left';
 if(current.align!==align&&await frame.locator('button.se-align-left-toolbar-button[data-name="align-drop-down-with-justify"],button.se-align-center-toolbar-button[data-name="align-drop-down-with-justify"]').count())
  await option(frame,'align-drop-down-with-justify',align);
 if(role==='caption'&&current.colors.some(color=>color!=='rgb(119, 119, 119)')) {
  phase='네이버 서식 · 사진 설명 색상';
  await setCaptionColor(frame);
 }
 const leading=role==='heading'?1.5:role==='caption'?1.6:1.8;
 if(current.leading.some(s=>Math.abs(s-leading)>.01))await option(frame,'line-height',role==='heading'?'150':role==='caption'?'160':'180');
 await page.keyboard.press('ArrowRight');await pause(100);
}
async function styleImage(frame,component) {
 phase='네이버 서식 · 사진 가운데 정렬';
 const image=component.locator('img.se-image-resource');
 const current=await image.evaluate(el=>({centered:el.closest('.se-section-image')?.classList.contains('se-section-align-center')===true,height:el.getBoundingClientRect().height}));
 if(imagePresentationMatches(current))return;
 await image.click();
 await frame.locator('button[data-name="align"][data-value="center"]').waitFor({state:'visible'});
 await frame.locator('button[data-name="align"][data-value="center"]').click();
 const dimensions=await image.evaluate(el=>({width:el.getBoundingClientRect().width,height:el.getBoundingClientRect().height}));
 if(dimensions.height>520) {
  await frame.locator('button[data-name="image-resizing"]').click();
  const inputs=frame.locator('input.se-custom-layer-resizing-input');
  await frame.locator('input.se-custom-layer-resizing-checkbox').setChecked(true);
  await inputs.first().fill(String(Math.floor(dimensions.width*520/dimensions.height)));
  await frame.locator('button.se-custom-layer-resizing-apply-button').click();
 }
 await frame.page().keyboard.press('Escape');
}
async function paragraphRows(frame) {
 return frame.locator('.se-component:not(.se-documentTitle) .se-text-paragraph').evaluateAll(els=>els.map(el=>({
  text:el.textContent,component:el.closest('.se-component').id,paragraph:el.id,
  image:!!el.closest('.se-component.se-image'),quote:!!el.closest('.se-component.se-quotation'),
  align:getComputedStyle(el).textAlign,line:getComputedStyle(el).lineHeight,
  nodes:Array.from(el.querySelectorAll('.__se-node')).map(n=>({font:getComputedStyle(n).fontSize,weight:getComputedStyle(n).fontWeight,italic:getComputedStyle(n).fontStyle,family:getComputedStyle(n).fontFamily})),
  leaves:Array.from(el.querySelectorAll('.__se-node,.__se-node *')).filter(n=>!n.children.length).map(n=>({text:n.textContent.slice(0,20),weight:getComputedStyle(n).fontWeight,italic:getComputedStyle(n).fontStyle,line:getComputedStyle(n).lineHeight})),
  rect:{y:el.getBoundingClientRect().y,height:el.getBoundingClientRect().height}
 })));
}
async function paragraphFor(frame,text,nth=0) {
 const paragraphs=frame.locator('.se-component:not(.se-documentTitle):not(.se-image) .se-text-paragraph');
 const id=await paragraphs.evaluateAll((els,[text,nth])=>els.filter(el=>el.textContent.normalize('NFKC').replace(/\s+/g,'')===text)[nth]?.id,[normalize(text),nth]);
 if(!id)throw Error('네이버 편집기의 원래 문단을 찾지 못했습니다.');
 return frame.locator('[id="'+id+'"]');
}
async function paragraphGap(page,frame,text,direction,nth=0) {
 phase='네이버 서식 · '+(direction==='before'?'문단 앞':'사진 설명 뒤')+' 여백 확인';
 let paragraph=await paragraphFor(frame,text,nth);
 const needsGap=await paragraph.evaluate((el,direction)=>{
  const adjacent=direction==='before'?el.previousElementSibling:el.nextElementSibling;
  return direction==='before'?!!adjacent&&adjacent.matches('.se-text-paragraph')&&!!adjacent.textContent.trim():!adjacent;
 },direction);
 if(!needsGap)return;

 await page.keyboard.press('Escape');await pause(150);
 await paragraph.evaluate(el=>el.scrollIntoView({block:'center',inline:'nearest'}));
 const leaf=paragraph.locator('.__se-node').filter({hasText:/\S/}).first();
 const height=await leaf.evaluate(el=>el.getBoundingClientRect().height);
 phase='네이버 서식 · '+(direction==='before'?'문단 앞':'사진 설명 뒤')+' 여백 위치 선택';
 await leaf.click({position:{x:2,y:direction==='before'?3:Math.max(2,height-3)},timeout:4000});await pause(200);
 await page.keyboard.press(direction==='before'?'Home':'End');await pause(120);
 await page.keyboard.press('Enter');await pause(200);
 paragraph=await paragraphFor(frame,text,nth);
 const id=await paragraph.evaluate((el,direction)=>(direction==='before'?el.previousElementSibling:el.nextElementSibling)?.id,direction);
 if(!id)throw Error('네이버 편집기 문단 여백을 확인하지 못했습니다.');
 const blank=frame.locator('[id="'+id+'"]');
 if((await blank.textContent()).trim())throw Error('네이버 편집기 문단 여백이 빈 문단이 아닙니다.');


 await positionGapCaret(page,direction);
 phase='네이버 서식 · 문단 여백 크기';
 await option(frame,'font-size','fs13');
 await option(frame,'line-height','180');
}
async function restyle(page,frame,manifest) {
 phase='네이버 편집기 서식 개선';
 manifest={...manifest,blocks:await visibleBlocks(frame,manifest.blocks)};
 // 서식을 손보기 전에 글과 사진이 제자리에 있는지 확인
 await verificationReport(page,frame,manifest);
 const before=await paragraphRows(frame);
 for(const component of await frame.locator('.se-component.se-image').all())await styleImage(frame,component);
 for(const quote of await frame.locator('.se-component.se-quotation').all()) {
  if((await quote.getAttribute('class')).split(/\s+/).includes('se-l-quotation_line'))continue;
  phase='네이버 서식 · 핵심 요약 인용구';
  await quote.locator('.se-text-paragraph').first().click();
  await frame.locator('button[data-name="quotation-layout"][data-value="quotation_line"]:visible').click({timeout:4000});
 }
 const occurrence=occurrenceCounter(normalize);
 for(const block of manifest.blocks) {
  emit({type:'progress',stage:'네이버 문단·사진 서식 적용',images_done:manifest.image_count,blocks_done:manifest.blocks.length});
  if(block.kind==='divider')continue;
  const parts=block.kind==='image'?[block.caption]:block.verification_parts;
  let nth=0;
  for(let i=0;i<parts.length;i++) {
   const role=block.kind==='image'?'caption':block.role;
   nth=occurrence(parts[i]);
   await styleParagraph(page,frame,await paragraphFor(frame,parts[i],nth),role,{bold:role==='heading'||(role==='summary'&&i===0)?true:['summary','caption'].includes(role)?false:undefined});
   if(!['summary','references','caption'].includes(role)&&(block.editor_layout?.gap_before??1))await paragraphGap(page,frame,parts[i],'before',nth);
  }
  if(block.kind==='image')await paragraphGap(page,frame,block.caption,'after',nth);
 }
 phase='네이버 서식 · 최종 내용 확인';
 const after=await paragraphRows(frame);
 if(normalize(before.map(r=>r.text).join(''))!==normalize(after.map(r=>r.text).join('')))throw Error('네이버 편집기 서식 적용 후 본문 확인이 필요합니다.');
 const result=await verificationReport(page,frame,manifest);
 result.typography_rows=await paragraphRows(frame);
 result.image_alignment=await frame.locator('.se-section-image').evaluateAll(els=>els.map(el=>el.className));

 await frame.locator('.se-section-documentTitle').scrollIntoViewIfNeeded({timeout:2000}).catch(()=>{});
 await page.screenshot({path:fileURLToPath(new URL('./screenshots/naver-restyled.png',import.meta.url)),timeout:3000}).catch(()=>{});
 for(const [label,selector] of [['summary','.se-component.se-quotation'],['sections','.se-section-text .se-text-paragraph'],['images','.se-component.se-image'],['captions','.se-component.se-image']]) {
  const target=label==='sections'?await paragraphFor(frame,manifest.blocks.find(b=>b.role==='heading')?.text||manifest.blocks.find(b=>b.kind==='text')?.verification_parts[0]):frame.locator(selector).nth(label==='images'?Math.min(3,manifest.image_count-1):label==='captions'?Math.min(1,manifest.image_count-1):0);
  if(await target.count()) {
   await target.scrollIntoViewIfNeeded({timeout:2000}).catch(()=>{});
   await page.screenshot({path:fileURLToPath(new URL('./screenshots/naver-'+label+'-improved.png',import.meta.url)),timeout:3000}).catch(()=>{});
  }
 }
 return result;
}
async function formatSafely(page,frame,manifest) {
 manifest={...manifest,blocks:await visibleBlocks(frame,manifest.blocks)};
 const result=await finishFormatting(()=>restyle(page,frame,manifest),()=>verificationReport(page,frame,manifest),
  error=>{
   session.last_failure={phase,images_done:manifest.image_count,blocks_done:manifest.blocks.length,message:'서식 적용 확인 필요'};
   return `${phase}: ${error?.name==='TimeoutError'?'서식 버튼의 응답 시간을 초과했습니다.':'서식 적용 확인이 필요합니다.'}`;});
 if(!result.formatting_issue)session.last_failure=null;
 return result;
}
async function prepare(payload) {
 lastEditor=null;
 validateId(payload.blog_id);
 if(!payload.title||!Array.isArray(payload.blocks)||payload.image_count>8)throw Error('글과 사진 준비 자료를 확인하세요.');
 for(const block of payload.blocks)if(block.kind==='image'&&!existsSync(block.path))throw Error('준비된 사진 파일을 찾지 못했습니다.');
 await ensureBrowser();
 emit({type:'progress',stage:'전용 Chrome 편집기 확인',images_done:0,blocks_done:0});
 // 비어 있는 편집기만 다시 사용
 let page=loginPage,frame;
 if(page&&!page.isClosed()) {
  const candidate=frameFor(page,payload.blog_id);
  if(candidate) {
   const snapshot=await blankSnapshot(candidate);
   if(isBlankEditorSnapshot(snapshot))frame=candidate;
  }
 }
 if(!frame) {
  if(loginPage&&!loginPage.isClosed()&&new URL(loginPage.url()).hostname==='blog.naver.com') {

   const popup=loginPage.waitForEvent('popup',{timeout:15000});
   await loginPage.evaluate(url=>{window.open(url,'_blank');},editorUrl(payload.blog_id));
   page=await popup;
   await page.waitForLoadState('domcontentloaded',{timeout:25000});
  } else {
   page=await context.newPage();
   await page.goto(editorUrl(payload.blog_id),{waitUntil:'domcontentloaded',timeout:25000});
  }
  loginPage=page;
  frame=await editor(page,payload.blog_id);
 }
 await page.bringToFront();
 lastEditor={page,frame,path:payload.screenshot};
 if(await hasDraftPrompt(frame))
  throw Error('네이버 편집기에 작성 중인 글 안내가 있습니다. Chrome에서 기존 글을 보관하거나 빈 편집기로 전환한 뒤 다시 실행하세요.');

 requireBlankEditorSnapshot(await blankSnapshot(frame));
 payload={...payload,blocks:await visibleBlocks(frame,payload.blocks)};
 const progress=stage=>{phase=stage;emit({type:'progress',stage,images_done:imagesDone,blocks_done:blocksDone});};
 progress('제목 입력');
 await frame.getByText('제목',{exact:true}).click();
 await paste(page,frame,payload.title);
 const title=frame.locator('.se-section-documentTitle');
 const titleDeadline=Date.now()+10000;
 while(normalize(await title.innerText())!==normalize(payload.title)) {
  if(Date.now()>titleDeadline)throw Error('제목 입력을 확인하지 못했습니다. 편집기를 확인하세요.');
  await pause(150);
 }
 await frame.getByText('글감과 함께 나의 일상을 기록해보세요!',{exact:true}).click();
 for(const block of payload.blocks) {
  progress('다음 문단 입력 위치 확인');
  await atEnd(page,frame);
  if(block.kind==='image') {
   progress(`사진 업로드 ${imagesDone+1}/${payload.image_count}`);
   const chooserPromise=page.waitForEvent('filechooser',{timeout:12000});
   await frame.getByRole('button',{name:'사진 추가',exact:true}).click();
   const chooser=await chooserPromise;
   await chooser.setFiles(block.path);
   const deadline=Date.now()+45000;
   while(true) {
    const photos=await frame.locator('.se-component.se-image img.se-image-resource').evaluateAll(els=>els.map(el=>({src:el.src,ready:el.complete&&el.naturalWidth>0})));
    if(photos.length===imagesDone+1&&photos.every(p=>p.ready&&/^https:\/\/[^/]*pstatic\.net\//.test(p.src)))break;
    if(Date.now()>deadline)throw Error('사진 업로드 완료를 확인하지 못했습니다. Chrome 편집기의 전송 상태를 확인하세요.');
    await pause(250);
   }
   imagesDone++;
   progress(`사진 ${imagesDone}/${payload.image_count} 업로드 완료 · 설명 입력 위치 확인`);
   await atEnd(page,frame);
   progress(`사진 ${imagesDone}/${payload.image_count} 설명 입력`);
   const captionsBefore=await textCount(frame,block.caption);
   await paste(page,frame,block.caption+'\n\n',block.caption_html+'<p><br></p>');
   await waitText(frame,block.caption,12000,captionsBefore+1);
  } else if(block.kind==='quote') {
   progress('핵심 3줄 · 네이버 인용구 입력');
   const component=await nativeComponent(frame,'quote');
   const paragraph=component.locator('.se-text-paragraph').first();
   await paragraph.click();
   const quotesBefore=await textCount(frame,block.text);
   await paste(page,frame,block.text,block.html);
   await waitText(frame,block.text,12000,quotesBefore+1);
  } else if(block.kind==='divider') {
   progress('출처 앞 구분선 입력');
   await nativeComponent(frame,'divider');
  } else if(block.kind==='text') {
   progress(`본문 입력 ${blocksDone+1}/${payload.blocks.length}`);
   const textsBefore=await textCount(frame,block.text);
   await paste(page,frame,block.text+'\n\n',block.html+'<p><br></p>');
   await waitText(frame,block.text,12000,textsBefore+1);
  } else throw Error('지원하지 않는 입력 형식입니다.');
  blocksDone++;progress('입력 내용 확인');
 }
 progress('글·사진 입력 완료 · 서식 확인');
 let result=await formatSafely(page,frame,payload);
 progress('네이버 카테고리·태그 자동 입력');
 const metadata=await fillPublicationMetadata(frame,payload);
 result={...result,...metadata,warnings:[...(result.warnings||[]),...metadata.warnings]};
 progress(result.warnings.length?'글·사진 입력 완료 · 서식/링크 확인 필요':'글·사진·서식 입력 완료 · 발행 전');
 await title.scrollIntoViewIfNeeded().catch(()=>{});
 await page.screenshot({path:payload.screenshot,fullPage:true}).catch(()=>{});
 if(!result.formatting_issue)session.last_failure=null;
 return result;
}
async function publish(payload) {

 validateId(payload.blog_id);
 const target=VISIBILITY[payload.visibility];
 if(!target)throw Error('네이버 편집기 발행 중단: 공개 범위를 확인하세요.');
 if(!loginPage||loginPage.isClosed())throw Error('전용 Chrome 편집기를 먼저 연결하세요.');
 const page=loginPage;
 phase='발행 · 편집기 확인';
 const frame=await editor(page,payload.blog_id,4000);
 lastEditor={page,frame,path:payload.screenshot};
 if(normalize(await frame.locator('.se-section-documentTitle').innerText())!==normalize(payload.title))
  throw Error('네이버 편집기 발행 중단: 편집기의 제목이 옮긴 글과 다릅니다. Chrome을 확인하세요.');
 phase='발행 · 발행 설정 열기';
 const radio=frame.locator('#'+target.id);
 if(!await radio.isVisible().catch(()=>false))await frame.locator('button[data-click-area="tpb.publish"]').click({timeout:5000});
 await radio.waitFor({state:'attached',timeout:5000});
 phase='발행 · 공개 범위 '+target.label+' 선택';
 // 공개 범위는 화면에 보이는 라벨을 눌러야 선택상태
 if(!await radio.isChecked()) {
  const label=frame.locator('label[for="'+target.id+'"]');
  if(await label.count())await label.first().click({timeout:4000});
  else await radio.check({force:true,timeout:4000});
  const deadline=Date.now()+3000;
  while(!await radio.isChecked()&&Date.now()<deadline)await pause(100);
 }
 if(!await radio.isChecked())throw Error('네이버 편집기 발행 중단: '+target.label+' 선택을 확인하지 못했습니다. 발행하지 않았습니다.');
 phase='발행 · 최종 발행 버튼';
 const buttons=frame.getByRole('button',{name:'발행',exact:true});
 if(await buttons.count()!==2)throw Error('네이버 편집기 발행 중단: 발행 확인 버튼을 하나로 특정하지 못했습니다. 발행하지 않았습니다.');
 await buttons.last().click({timeout:5000});
 phase='발행 · 발행 완료 확인';
 const deadline=Date.now()+40000;
 let url=null;
 while(!url) {
  for(const item of [page,...page.frames()]) {url=publishedPostUrl(payload.blog_id,item.url());if(url)break;}
  if(url)break;
  if(Date.now()>deadline)
   throw Error('네이버 편집기 발행 결과를 확인하지 못했습니다. 블로그에서 글이 올라갔는지 직접 확인하세요. 자동 재시도하지 않습니다.');
  await pause(500);
 }
 await page.screenshot({path:payload.screenshot,fullPage:false,timeout:5000}).catch(()=>{});

 phase='발행 후 새 편집기 준비';
 await page.goto(editorUrl(payload.blog_id),{waitUntil:'domcontentloaded',timeout:25000}).catch(()=>{});
 session.last_failure=null;
 return {published:true,url,visibility:payload.visibility};
}

 try {
  if(command==='open')return await open(payload);
  if(command==='prepare')return await prepare(payload);
  if(command==='publish')return await publish(payload);
  if(command==='restyle') {
   validateId(payload.blog_id);
   if(!loginPage||loginPage.isClosed())throw Error('전용 Chrome 편집기를 먼저 연결하세요.');
   const frame=await editor(loginPage,payload.blog_id,4000);
   if(await hasDraftPrompt(frame))throw Error('네이버 편집기에 작성 중인 글 안내가 있습니다.');
   return await formatSafely(loginPage,frame,payload);
  }
  throw Error('지원하지 않는 연결 작업입니다.');
 } catch(error) {
  const message=lastEditor?.frame&&await hasDraftPrompt(lastEditor.frame)
   ?'네이버 편집기에 작성 중인 글 안내가 있습니다. Chrome에서 기존 글을 보관하거나 빈 편집기로 전환한 뒤 다시 실행하세요.'
   :inputFailureMessage(error,phase);
  session.last_failure={phase,images_done:imagesDone,blocks_done:blocksDone,message};
  emit({type:'progress',stage:'입력 중단 · '+phase,images_done:imagesDone,blocks_done:blocksDone});
  if(lastEditor?.page&&!lastEditor.page.isClosed()&&new URL(lastEditor.page.url()).hostname==='blog.naver.com')
   await lastEditor.page.screenshot({path:lastEditor.path,fullPage:true,timeout:5000}).catch(()=>{});
  throw Error(message);
 } finally {Object.assign(session,{browser,context,loginPage});}
}
