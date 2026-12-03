"""기간별 조회수 기반 키워드 추천"""
import bisect
import json
import math
import re
import statistics
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GROUPS = [
    ('road', '운전자·도로 갈등', r'운전자|차량|차도|러너|현수막|보복운전|교통'),
    ('local', '지역 사건·안전', r'(?<!삼성)화재|칼부림|흉기|붕괴|침수|폭우|사고|사망|추락|구조(?!조정)|피해'),
    ('privacy', '개인정보·보안', r'개인정보|유출|해킹|피싱|보안|멤버십'),
    ('person', '인물·연예 맥락', r'배우|가수|방송|김수현|조혜련|연예|불륜|혼외|결혼|카톡|열애|연인|마약'),
    ('accountability', '논란·수사 후속', r'논란|의혹|폭로|국감|국정감사|관사|감찰|구속|재판|구형|집행유예|검거'),
    ('practical', '생활 문제 해결', r'방법|확보|대처|신청|보상|확인법|CCTV|대응'),
    ('world', '국제·군사 사건', r'북한|북한군|포로|미8군|군사|시위|교전|휴전|호르무즈|해협|중동'),
    ('sports', '스포츠 경기', r'축구|야구|농구|배구|탁구|테니스|배드민턴|올림픽|월드컵|우승|리그|등판|역전골|선제골|결승골|멀티골|득점|[0-9]+골|경기(?:에서|를|는|의|결과|장)'),
]
NOTICE = re.compile(r'저작권\s*고지|무단\s*전재|재배포\s*금지|언론사\s*소개|이용약관|개인정보\s*처리방침')
_CACHE = None


def period_dates(period):
    if '/' in period:
        left, right = period.split('/')
        return date.fromisoformat(left), date.fromisoformat(right)
    year, month = map(int, period.split('-'))
    start = date(year, month, 1)
    following = date(year+1,1,1) if month == 12 else date(year,month+1,1)
    return start, following-timedelta(days=1)


def build_profile(data):
    periods = defaultdict(dict)
    for batch in data.get('batches', []):
        for row in batch.get('rows', []):
            # 같은 기간의 통계를 다시 넣어도 조회수는 한 번만 집계
            key = row.get('url') or row['title']
            periods[batch['period']][key] = row
    observations = defaultdict(list)
    examples = defaultdict(dict)
    for period, rows in periods.items():
        start, end = period_dates(period)
        rates = {}
        for key, row in rows.items():
            try:
                published = date.fromisoformat(row['published'].replace('.', '-'))
            except (KeyError, ValueError):
                published = start
            days = max(1, (end-max(start,published)).days+1)
            rates[key] = math.log1p(max(0,row['views']) / days)
        ordered = sorted(rates.values())
        for key, row in rows.items():
            rank = (bisect.bisect_left(ordered,rates[key])+bisect.bisect_right(ordered,rates[key]))/2
            relative = 2*rank/max(1,len(ordered))-1
            for group, label, pattern in GROUPS:
                if re.search(pattern,row['title'],re.I):
                    observations[group].append(relative)
                    previous = examples[group].get(key)
                    sample = {'title':row['title'],'views':row['views'],'period':period,'url':row.get('url','')}
                    if previous is None or row['views'] > previous['views']:
                        examples[group][key] = sample
    groups = {}
    for group,label,pattern in GROUPS:
        n = len(examples[group])
        values = observations[group]
        # 글 하나가 크게 뜬 경우를 감안해 추천에 반영하는 폭을 축소
        lift = (statistics.mean(values) if values else 0)*n/(n+5)
        groups[group] = {'label':label,'pattern':pattern,'weight':round(max(-.5,min(.5,lift)),4),
                         'posts':n,'examples':sorted(examples[group].values(),key=lambda x:x['views'],reverse=True)[:3]}
    return {'periods':list(periods),'records':sum(len(rows) for rows in periods.values()),
            'posts':len({key for rows in periods.values() for key in rows}), 'groups':groups,
            'note':'기간별 조회수·노출 일수 기반 참고 추천입니다. 검색량·클릭률·향후 조회수 예측이 아닙니다.'}


def profile():
    global _CACHE
    path = ROOT/'blog_performance_samples.json'
    try:
        stamp = path.stat().st_mtime_ns
        if _CACHE and _CACHE[0] == stamp:
            return _CACHE[1]
        result = build_profile(json.loads(path.read_text(encoding='utf-8')))
        _CACHE = (stamp,result)
        return result
    except (OSError,ValueError,KeyError,TypeError):
        return {'periods':[],'records':0,'posts':0,'groups':{},'note':'블로그 성과 자료 없음'}


def assess(text):
    info = profile()
    matches = [group for group in info['groups'].values() if re.search(group['pattern'],text,re.I)]
    positive = sorted((g for g in matches if g['weight']>0),key=lambda g:g['weight'],reverse=True)
    boost = min(.75,sum(g['weight'] for g in positive[:2]))
    return {'score':round(boost,4),'labels':[g['label'] for g in positive[:2]],
            'examples':[g['examples'][0] for g in positive[:2] if g['examples']],
            'sample_posts':max((g['posts'] for g in positive),default=0),
            'reason':'이 블로그에서 반응이 좋았던 주제와 유사' if positive else '아직 비교할 성과 자료가 적은 주제',
            'boilerplate':bool(NOTICE.search(text))}


def annotate(candidate):
    candidate['blog_interest'] = assess(candidate['keyword'])
    return candidate
