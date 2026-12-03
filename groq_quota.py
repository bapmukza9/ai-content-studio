"""Groq 응답 기준 한도와 회복 시간 기록"""
import math
import re
import threading
import time

LOCK = threading.RLock()
ROWS = {}


def duration(value):
    parts = re.findall(r'(\d+(?:\.\d+)?)(ms|h|m|s)', str(value or ''))
    if not parts or ''.join(n + unit for n, unit in parts) != str(value):
        return None
    return sum(float(n) * {'ms':.001, 's':1, 'm':60, 'h':3600}[unit] for n, unit in parts)


def observe(headers, model):
    now = time.time()
    row = {'model':model, 'observed_at':now}
    for kind in ('tokens', 'requests'):
        for field in ('limit', 'remaining'):
            value = headers.get(f'x-ratelimit-{field}-{kind}')
            try:
                number = int(value)
                if number >= 0:
                    row[field+'_'+kind] = number
            except (ValueError, TypeError):
                pass
        seconds = duration(headers.get('x-ratelimit-reset-'+kind))
        if seconds is not None:
            row['reset_'+kind+'_at'] = now + seconds
    if len(row) > 2:
        with LOCK:
            ROWS[model] = {**ROWS.get(model, {}), **row}


def observe_daily_error(model, message, retry_after):
    """일일 토큰 제한 기준 다음 실행 시각 계산"""
    if not re.search(r'\bTPD\b', message, re.I):
        return
    values = {}
    for key in ('Limit', 'Used', 'Requested'):
        found = re.search(r'\b'+key+r'\s*:?\s*(\d+(?:\.\d+)?)', message, re.I)
        if not found:
            return
        values[key] = float(found[1])
    if not all(math.isfinite(v) and v >= 0 for v in values.values()) or values['Limit'] <= 0:
        return
    remaining = max(0, values['Limit'] - values['Used'])
    deficit = values['Requested'] - remaining
    if deficit <= 0 or not retry_after or retry_after <= 0:
        return
    with LOCK:
        ROWS.setdefault(model, {'model':model, 'observed_at':time.time()}).update(
            daily_limit=values['Limit'], daily_remaining_estimate=remaining,
            daily_observed_at=time.time(), daily_refill_per_second=deficit / retry_after * .9)


def consume_daily(model, tokens):
    with LOCK:
        row = ROWS.get(model)
        if not row or 'daily_remaining_estimate' not in row:
            return
        now = time.time()
        restored = max(0, now-row['daily_observed_at']) * row['daily_refill_per_second']
        row['daily_remaining_estimate'] = max(0, min(row['daily_limit'], row['daily_remaining_estimate']+restored)-tokens)
        row['daily_observed_at'] = now


def snapshot(model=None):
    with LOCK:
        row = ROWS.get(model) if model else max(ROWS.values(), key=lambda r:r['observed_at'], default=None)
        return dict(row) if row else None


def wait_for_post(model, token_budget=16000):
    """초안 작성과 검토에 쓸 토큰을 같이 계산"""
    row = snapshot(model)
    if not row or not row.get('daily_refill_per_second'):
        return 0
    elapsed = max(0, time.time()-row['daily_observed_at'])
    available = min(row['daily_limit'], row['daily_remaining_estimate']+elapsed*row['daily_refill_per_second'])
    need = min(token_budget, row['daily_limit'])
    return max(0, math.ceil((need-available)/row['daily_refill_per_second'])+5) if available < need else 0


def wait_before_request(model, estimated_tokens, estimated_requests=1):
    row = snapshot(model)
    if not row:
        return 0
    wait = 0
    now = time.time()
    for kind, need in (('requests', estimated_requests), ('tokens', estimated_tokens)):
        remaining = row.get('remaining_'+kind)
        if kind == 'tokens' and row.get('limit_tokens'):
            need = min(need, row['limit_tokens'])
        reset = row.get('reset_'+kind+'_at')
        if remaining is not None and remaining < need and reset and reset > now:
            wait = max(wait, math.ceil(reset-now)+2)
    return wait
