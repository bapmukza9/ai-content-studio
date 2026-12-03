
import readline from 'node:readline';
import {statSync} from 'node:fs';
const session={browser:null,context:null,loginPage:null};
const emit=message=>process.stdout.write(JSON.stringify(message)+'\n');
const input=readline.createInterface({input:process.stdin});
let chain=Promise.resolve();
input.on('line',line=>{chain=chain.then(async()=>{
 try {
  const request=JSON.parse(line);
  const stamp=statSync(new URL('./naver_editor.mjs',import.meta.url)).mtimeMs;
  const {execute}=await import('./naver_editor.mjs?version='+stamp);
  const result=await execute(request.command,request.payload,session,emit);
  emit({type:'result',result});
 } catch(error) {
  const known=typeof error.message==='string'&&/^(전용 Chrome|네이버 편집기|Chrome 편집기|설정된 블로그|글과 사진|준비된 사진|본문 입력|제목 입력|사진 업로드|사진 개수|사진 배치|문단 배치|지원하지 않는)/.test(error.message);
  emit({type:'error',error:known?error.message:'네이버 입력 연결 오류입니다. 전용 Chrome의 로그인과 부분 입력 상태를 확인하세요.'});
 }
 });});
input.on('close',()=>{chain.finally(async()=>{await session.browser?.close().catch(()=>{});process.exit(0);});});
