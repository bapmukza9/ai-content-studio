"""키워드 수집부터 초안 저장까지 터미널에서 실행"""
import argparse
import json
import engine

def main():
    parser=argparse.ArgumentParser(description='한국 인기 검색어 기반 초안 자동 생성')
    parser.add_argument('--keyword',help='생략하면 자료가 충분한 첫 후보 선택')
    parser.add_argument('--filter',action='append',default=[])
    args=parser.parse_args()
    try:
        candidates=engine.discover(args.filter)['candidates']
        if args.keyword:
            candidates=[c for c in candidates if c['keyword']==args.keyword]
            if not candidates: raise engine.PipelineError('지정한 단어가 현재 인기 검색어 후보에 없습니다.')
        recent=[]
        for path in (engine.ROOT/'output').glob('*/draft.json'):
            doc=json.loads(path.read_text(encoding='utf-8'))
            elapsed=engine.datetime.now(engine.KST)-engine.datetime.fromisoformat(doc['created_at'])
            if engine.timedelta(0)<=elapsed<engine.timedelta(days=1): recent.append(doc['keyword'])
        for candidate in candidates:
            if candidate['keyword'] in recent or not engine.context_sources(candidate['keyword']): continue
            doc=engine.draft(candidate)
            identifier=engine.save(doc)
            print(json.dumps({'state':'draft_saved','keyword':doc['keyword'],'folder':str(engine.ROOT/'output'/identifier),'usage':doc['usage'],'publishing':'로그인된 네이버 편집기로 별도 진행. 아직 공개 발행되지 않았습니다.'},ensure_ascii=False))
            return
        raise engine.PipelineError('새 후보 중 자료가 충분한 주제가 없습니다. 중복 생성하지 않았습니다.')
    except engine.PipelineError as exc:
        print(str(exc));raise SystemExit(1)

if __name__=='__main__': main()
