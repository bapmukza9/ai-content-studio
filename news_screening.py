"""기사와 대조해 글로 다룰 만한 주제를 선택"""
import re
from datetime import datetime
from urllib.parse import urlsplit

import engine

STOP = set('오늘 오늘자 현재 현시각 최근 요즘 근황 소식 뉴스 속보 단독 사진 영상 이유 논란 화제 공개 한국 사람 사람들 진짜 어떻게 왜 이번 관련 내용 정리 모습 상황 jpg gif png txt mp4'.split())
EVENTS = '발표 출시 판매 중단 연기 폐지 파업 사망 사고 붕괴 화재 폭발 지진 체포 구속 기소 판결 벌금 합격 탈락 우승 패배 부상 복귀 결혼 이혼 출연 방송 포착 인상 인하 발사 도산 폐업 감찰 선거 당선 승인 수상 인수 해킹 유출 정전 대피 폭우 태풍'.split()
CONFLICTS = [('결혼','이혼'),('출시','중단'),('우승','패배'),('합격','탈락'),('인상','인하')]


def tokens(text):
    result = []
    for word in re.findall(r'[가-힣a-zA-Z0-9]+', text.casefold()):
        word = re.sub(r'(?:에서는|에서도|으로|에서|에게|까지|부터|이라며|이라고|들은|들이)$', '', word) if len(word) >= 4 else word
        if len(word) >= 3 and word[-1:] in '은는이가을를': word = word[:-1]
        if len(word) >= 2 and not word.isdecimal() and word not in STOP and word not in result:
            result.append(word)
    return result


def overlap(subject, headline):
    """이름만 같으면 다른 사건일 수 있어 사건 표현도 같이 확인"""
    wanted, actual = tokens(subject), tokens(headline)
    shared = [term for term in wanted if any(term == other or (len(term) >= 3 and term in other) for other in actual)]
    if len(shared) < 2 or len(shared) / max(len(wanted), 1) < .45:
        return []
    events_a = {event for event in EVENTS if any(term.startswith(event) for term in wanted)}
    events_b = {event for event in EVENTS if any(term.startswith(event) for term in actual)}
    if events_a and events_b and not events_a & events_b:
        return []
    for first, second in CONFLICTS:
        if (first in events_a and second in events_b) or (second in events_a and first in events_b):
            return []
    if len(shared) < 3 and not any(term.startswith(event) for term in shared for event in EVENTS):
        return []
    return shared


def stamp(value):
    try:
        date = datetime.fromisoformat(value)
        return date.astimezone(engine.KST) if date.tzinfo else date.replace(tzinfo=engine.KST)
    except (TypeError, ValueError):
        return None


def assess(title, stories, window_minutes, now, own_url=None):
    matches = []
    seen = set()
    for story in stories:
        published = stamp(story.get('published'))
        age = (now-published).total_seconds() if published else -1
        if not 0 <= age <= 86400 or story.get('url') in seen:
            continue
        shared = overlap(title, story['title'])
        if story.get('url') != own_url and not shared:
            continue
        seen.add(story['url'])
        matches.append(story | {'matched_terms': shared, 'age_minutes': round(age/60, 1),
                                'within_window': age <= window_minutes*60})
    matches.sort(key=lambda s:s['published'], reverse=True)
    recent = [s for s in matches if s['within_window']]
    publishers = {engine.publisher_key(s['url']) if urlsplit(s['url']).hostname != 'news.google.com' else s.get('publisher') for s in recent}
    state = 'recent_news' if recent else 'older_news' if matches else 'unmatched'
    label = ('최근 보도' if own_url else '최근 관련 보도 후보') if recent else '기간 밖 보도만 연결' if matches else '뉴스 연결 미확인'
    return {'state':state, 'label':label, 'recent_count':len(recent), 'publisher_count':len(publishers),
            'latest_published':matches[0]['published'] if matches else None, 'articles':matches[:6],
            'basis':'기사 발행 시각과 제목의 사건 단어를 대조한 소재 추천입니다. 기사 본문·동일 사건·네이버 클릭률을 확인한 결과는 아닙니다.',
            'reason':f'선택한 {window_minutes}분 안의 보도 {len(recent)}건 · {len(publishers)}개 매체' if recent else
                     '관련 제목은 있지만 선택한 시간보다 오래된 보도입니다.' if matches else
                     '수집한 보도에서 제목이 충분히 일치하는 기사를 찾지 못했습니다. 뉴스가 없다는 뜻은 아닙니다.'}


def search_query(title):
    words = tokens(title)
    noise = {'노린','기록','달성','차지','위해','통해','관련','따른','따르면'}
    filtered = [w for i,w in enumerate(words) if i==0 or (w not in noise and not re.match(r'^\d',w) and not re.fullmatch(r'[a-z]{2,3}',w))]
    if filtered: words = filtered

    return ' '.join(words[:2] + [w for w in words[2:] if any(w.startswith(e) for e in EVENTS)][:2])[:80]
