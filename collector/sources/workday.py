"""Workday public job list: the same JSON endpoint the careers site itself uses (no login, no key).
POST <api>/jobs  {"appliedFacets":{}, "limit":20, "offset":0, "searchText":""}   (20 per page, max 2,000 results)
Design: read newest postings first and STOP once a whole page is older than 30 days (the age limit is 21), so a
big employer costs a few pages, not hundreds. Whether the list really is newest-first is verified at run time:
after stopping it reads 2 more pages and counts any fresher posting it finds (order_violations in the log).
Detail (one GET per NEW job that already matches your titles) supplies real location, start date, type and description."""
import os
import re
import threading
import time
import types
from collections import Counter
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import requests

from .base import clean_html, get_json, norm_employment, post_json, country_hint

PAGE = 20
MAX_OFFSET = 2000                                           # Workday returns at most 2,000 results per search
STOP_DAYS = int(os.environ.get('WD_STOP_DAYS', '30'))
VERIFY_PAGES = int(os.environ.get('WD_VERIFY_ORDER_PAGES', '2'))
WD_STATS = Counter()
MIN_INTERVAL = float(os.environ.get('WD_MIN_INTERVAL', '0.7'))   # seconds between ANY two Workday requests (all boards together)
COOLDOWN = float(os.environ.get('WD_COOLDOWN', '0'))             # optional extra pause for everyone after a 429 (off by default)
ABORT_STREAK = int(os.environ.get('WD_ABORT_STREAK', '25'))      # this many 429s in a row with no success: stop Workday for this run
_lock, _next = threading.Lock(), [0.0]
_state = {'streak': 0, 'aborted': False}


class Paused(requests.HTTPError):
    """Raised instead of calling Workday once the circuit breaker has tripped. Counts as a 429 for the board."""
    def __init__(self, msg):
        super().__init__(msg)
        self.response = types.SimpleNamespace(status_code=429)


def _throttle():
    """One shared schedule for every Workday request, however many boards run in parallel."""
    with _lock:
        now = time.monotonic()
        slot = max(now, _next[0])
        _next[0] = slot + MIN_INTERVAL
    if slot > now:
        time.sleep(slot - now)


def _guard():
    if _state['aborted']:
        WD_STATS['skipped_after_abort'] += 1
        raise Paused('Workday paused for the rest of this run after repeated 429s')


def _ok():
    _state['streak'] = 0


def _on_429(e):
    if isinstance(e, Paused):
        return
    if isinstance(e, requests.HTTPError) and getattr(e.response, 'status_code', None) == 429:
        WD_STATS['throttled_429'] += 1
        with _lock:
            _state['streak'] += 1
            if _state['streak'] >= ABORT_STREAK:
                _state['aborted'] = True
            if COOLDOWN > 0:
                _next[0] = max(_next[0], time.monotonic() + COOLDOWN)


def _post(url, payload):
    _guard()
    _throttle()
    try:
        data = post_json(url, payload, attempts=2)        # one retry only: a blocked client will not get through by waiting
        _ok()
        return data
    except Exception as e:
        _on_429(e)
        raise
LOCALE = re.compile(r'^[a-z]{2}-[A-Z]{2}$')


def board_urls(token: str):
    """token = the public careers address. Returns (api_base, public_base)."""
    u = urlparse((token or '').strip())
    parts = [p for p in u.path.split('/') if p]
    if u.netloc.endswith('.myworkdayjobs.com'):
        if parts and LOCALE.match(parts[0]):
            parts = parts[1:]
        if parts:
            tenant, site = u.netloc.split('.')[0], parts[0]
            return f'https://{u.netloc}/wday/cxs/{tenant}/{site}', f'https://{u.netloc}/{site}'
    if u.netloc.endswith('.myworkdaysite.com') and len(parts) >= 3 and parts[0] == 'recruiting':
        return f'https://{u.netloc}/wday/cxs/{parts[1]}/{parts[2]}', f'https://{u.netloc}/recruiting/{parts[1]}/{parts[2]}'
    raise ValueError(f'Not a Workday careers address: {str(token)[:80]}')


def posted_days(text):
    """'Posted Today' -> 0, 'Posted Yesterday' -> 1, 'Posted 5 Days Ago' -> 5, 'Posted 30+ Days Ago' -> 30. Unknown -> None."""
    s = (text or '').lower()
    if 'today' in s:
        return 0
    if 'yesterday' in s:
        return 1
    m = re.search(r'(\d+)\+?\s*days?', s)
    return int(m.group(1)) if m else None


def _iso_day(days):
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime('%Y-%m-%dT00:00:00+00:00')


class WorkdayCollector:
    detail_gives_location = True      # the detail call returns the real location, so unclear ones get a second look

    def fetch(self, board_token: str, company_name: str) -> list[dict]:
        api, public = board_urls(board_token)
        jobs, offset, page, verify_left, stopped = [], 0, 0, 0, False
        WD_STATS['boards'] += 1
        while True:
            data = _post(api + '/jobs', {'appliedFacets': {}, 'limit': PAGE, 'offset': offset, 'searchText': ''})
            WD_STATS['pages'] += 1
            posts = data.get('jobPostings') if isinstance(data, dict) else None
            if not isinstance(posts, list):
                raise ValueError(f'Unexpected Workday response: {str(data)[:120]}')
            parsed = [self._post(p, company_name, public) for p in posts if p.get('externalPath')]
            if not stopped:
                jobs += [j for j, _ in parsed]
                if parsed and all(d is not None and d >= STOP_DAYS for _, d in parsed):
                    stopped, verify_left = True, VERIFY_PAGES
                    WD_STATS['stopped_early'] += 1
                    if verify_left <= 0:
                        break
            else:                                   # verification pages after the stop point
                fresh = [j for j, d in parsed if d is not None and d < STOP_DAYS]
                if fresh:
                    WD_STATS['order_violations'] += 1
                    jobs += fresh                   # never lose a fresh posting, and the log shows the order is not newest-first
                verify_left -= 1
                if verify_left <= 0:
                    break
            page += 1
            offset += PAGE
            if len(posts) < PAGE:
                break
            if offset >= MAX_OFFSET:
                WD_STATS['hit_2000_cap'] += 1
                break
        return jobs

    @staticmethod
    def _post(p: dict, company: str, public: str):
        days = posted_days(p.get('postedOn'))
        path = p['externalPath']
        return {
            'source_job_id': path,
            'title': (p.get('title') or '').strip(),
            'company': company,
            'location': p.get('locationsText') or '',      # may read "3 Locations": the detail call fixes that
            'description': '',
            'application_url': public + path,
            'posted_at': _iso_day(days) if days is not None else None,
            'posted_approx': True,                          # day-level estimate from "Posted N Days Ago"
            'last_updated_at': None,
            'workplace_hint': None,
            'country_hint': '',
            'employment_type': 'unspecified',
            'salary': None,
            'salary_checked': False,
        }, days

    @staticmethod
    def parse(data: dict, company: str, public: str) -> list[dict]:
        return [WorkdayCollector._post(p, company, public)[0] for p in data.get('jobPostings', []) if p.get('externalPath')]

    def detail(self, board_token: str, job_id: str) -> dict:
        api, _ = board_urls(board_token)
        _guard()
        _throttle()
        try:
            j = get_json(None, api + job_id)
            _ok()
        except Exception as e:
            _on_429(e)
            raise
        return self.parse_detail(j)

    @staticmethod
    def parse_detail(j: dict) -> dict:
        info = (j or {}).get('jobPostingInfo') or {}
        country = (info.get('country') or {}).get('descriptor') or ''
        loc = ', '.join(x for x in (info.get('location'), country) if x)
        remote = re.sub(r'[^a-z]', '', (info.get('remoteType') or '').lower())
        start = (info.get('startDate') or '')[:10]
        return {
            'posted_at': f'{start}T00:00:00+00:00' if re.fullmatch(r'\d{4}-\d{2}-\d{2}', start) else None,
            'text': clean_html(info.get('jobDescription')),
            'salary': None,
            'location': loc,
            'country_hint': country_hint(country),
            'workplace_hint': {'remote': 'remote', 'hybrid': 'hybrid', 'flex': 'hybrid', 'onsite': 'onsite'}.get(remote),
            'employment_type': norm_employment(info.get('timeType')),
        }
