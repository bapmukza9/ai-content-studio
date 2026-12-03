// 연결된 작업을 전용 크롬에 입력







import {mkdirSync,writeFileSync,readFileSync,statSync} from 'node:fs';
import {randomBytes} from 'node:crypto';
import {fileURLToPath,pathToFileURL} from 'node:url';
import path from 'node:path';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const DATA = process.env.NAVER_AGENT_ROOT || HERE;
const EDITOR = process.env.NAVER_AGENT_EDITOR || path.join(HERE, 'naver_editor.mjs');
const INTERVAL = Number(process.env.NAVER_AGENT_INTERVAL || 1500);
export const SERVERS = new Set(['http://127.0.0.1:8501', 'http://localhost:8501', 'http://127.0.0.1:8765', 'http://localhost:8765']);
const KNOWN = /^(전용 Chrome|네이버 편집기|Chrome 편집기|설정된 블로그|글과 사진|준비된 사진|본문 입력|제목 입력|사진 업로드|사진 개수|사진 배치|문단 배치|지원하지 않는|Playwright)/;

const session = {browser: null, context: null, loginPage: null};
const state = {browser: 'closed', active: null, latest: null};
const results = {};
let chain = Promise.resolve();

export function config(file = path.join(HERE, 'agent.json')) {
  const value = JSON.parse(readFileSync(file, 'utf8'));
  if (!SERVERS.has(value.server) || !/^[0-9a-f]{32}$/.test(value.code || ''))
    throw Error('agent.json이 올바르지 않습니다. 콘텐츠 스튜디오에서 입력 도우미를 다시 내려받으세요.');
  return value;
}

async function editor() {
  // 편집기 파일을 다시 읽어도 로그인 세션은 유지
  const stamp = statSync(EDITOR).mtimeMs;
  return import(pathToFileURL(EDITOR).href + '?version=' + stamp);
}
function run(command, payload, emit = () => {}) {
  const task = chain.then(async () => (await editor()).execute(command, payload, session, emit));
  chain = task.catch(() => {});
  return task;
}
const message = error => typeof error?.message === 'string' && KNOWN.test(error.message) ? error.message
  : '네이버 입력 연결 오류입니다. 이 컴퓨터 전용 Chrome의 로그인과 부분 입력 상태를 확인하세요.';

function save(job, changes = {}) {
  Object.assign(job, changes, {updated_at: new Date().toISOString()});
  writeFileSync(path.join(DATA, 'transfers', job.id, 'job.json'), JSON.stringify(job, null, 1));
  return job;
}

export function validatePackage(pkg) {
  const manifest = pkg?.manifest;
  if (!manifest || typeof manifest !== 'object' || !Array.isArray(manifest.blocks) || manifest.blog_id !== 'your_blog_id')
    throw Error('글과 사진 준비 자료를 확인하세요.');
  const images = manifest.blocks.filter(b => b.kind === 'image');
  if (images.length > 8 || images.some(b => typeof b.data !== 'string' || !['jpg', 'png', 'webp'].includes(b.extension)))
    throw Error('준비된 사진 파일을 찾지 못했습니다.');
  return images.length;
}

function transfer(pkg) {
  if (state.active) throw Error('글과 사진을 이미 옮기는 중입니다.');
  const imageCount = validatePackage(pkg);
  const id = randomBytes(8).toString('hex');
  const dir = path.join(DATA, 'transfers', id);
  mkdirSync(dir, {recursive: true});
  let index = 0;
  const blocks = pkg.manifest.blocks.map(block => {
    if (block.kind !== 'image') return block;
    const file = path.join(dir, `photo-${String(++index).padStart(2, '0')}.${block.extension}`);
    writeFileSync(file, Buffer.from(block.data, 'base64'));
    const {data, extension, ...rest} = block;
    return {...rest, path: file};
  });
  const manifest = {...pkg.manifest, blocks, screenshot: path.join(dir, 'editor.png')};
  writeFileSync(path.join(dir, 'manifest.json'), JSON.stringify(manifest));
  const job = save({id, document_id: manifest.document_id, revision: manifest.revision, title: manifest.title,
    created_at: new Date().toISOString(), state: 'running', stage: '사진 파일과 본문 준비',
    images_done: 0, images_total: imageCount, blocks_done: 0, error: '', published: false, agent: true});
  state.active = state.latest = job;
  run('prepare', manifest, m => {
    if (m.type === 'progress') save(job, {stage: m.stage || '입력 중', images_done: m.images_done || 0, blocks_done: m.blocks_done || 0});
  }).then(result => {
    state.browser = 'connected';
    const warnings = result.warnings || [];
    save(job, {state: warnings.length ? 'ready_with_warnings' : 'ready',
      stage: warnings.length ? '글·사진 입력 완료 · 서식/링크 확인 필요' : '네이버 편집기 입력 완료',
      images_done: result.images_done, blocks_done: result.blocks_done, warnings, error: '',
      category: result.category, tags: result.tags || [], metadata_status: result.metadata_status,
      note: '이 컴퓨터의 Chrome 편집기에서 확인하세요. 발행 버튼은 직접 눌러야 합니다.'});
  }).catch(error => {
    const text = message(error);
    if (text.includes('네이버에 직접 로그인')) state.browser = 'login_required';
    const waiting = text.includes('작성 중인 글 안내') || text.includes('기존 글이 있어');
    save(job, {state: waiting ? 'waiting_user' : 'failed', stage: waiting ? 'Chrome에서 기존 글 확인 필요' : '옮기기 중단', error: text});
  }).finally(() => { state.active = null; });
  return job;
}

export async function handle(command) {
  try {
    if (command.command === 'open') {
      if (state.active) throw Error('글과 사진을 옮기는 중입니다. 완료 후 연결을 확인하세요.');
      const result = await run('open', {blog_id: 'your_blog_id'});
      state.browser = result.browser || state.browser;
      results[command.id] = {ok: true, note: result.note || '이 컴퓨터에 전용 Chrome을 열었습니다.'};
    } else if (command.command === 'transfer') {
      transfer(command.package);
      results[command.id] = {ok: true, note: '글과 사진을 옮기기 시작했습니다.'};
    } else throw Error('지원하지 않는 작업입니다.');
  } catch (error) {

    results[command.id] = {ok: false, error: /^[가-힣]/.test(error?.message || '') ? error.message : message(error)};
  }
}

export async function poll({server, code}) {
  const sent = Object.keys(results);
  const response = await fetch(server + '/api/naver/agent/poll', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({code, state, results: Object.fromEntries(sent.map(id => [id, results[id]]))}),
    signal: AbortSignal.timeout(60000)});
  const data = await response.json();
  if (!response.ok) throw Error(data.error || '스튜디오 서버 응답 오류');
  for (const id of sent) delete results[id];
  for (const command of data.commands || []) handle(command);
  return data;
}

export function start(settings = config()) {
  for (const dir of ['transfers', 'output', 'screenshots']) mkdirSync(path.join(DATA, dir), {recursive: true});
  let online = null;
  const tick = async () => {
    try {
      await poll(settings);
      if (online !== true) console.log(`스튜디오 연결됨 · ${settings.server}  (이 창을 열어 두세요. 종료: Ctrl+C)`);
      online = true;
    } catch (error) {
      if (online !== false) console.log('스튜디오 서버에 연결하지 못했습니다. 인터넷/주소를 확인하는 동안 계속 재시도합니다.');
      online = false;
    }
    setTimeout(tick, INTERVAL);
  };
  tick();
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) {
  console.log('네이버 입력 도우미 실행 중');
  try { start(); } catch (error) { console.log(error.message); process.exit(1); }
}
