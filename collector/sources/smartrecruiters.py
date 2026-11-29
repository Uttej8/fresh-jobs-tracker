"""SmartRecruiters public Posting API (no key): https://api.smartrecruiters.com/v1/companies/<id>/postings
Two-step like Greenhouse: the list for every board, then a per-job detail call only for jobs that passed your filters
and have not been salary-checked yet. Employment type (full-time / contract / ...) comes from the list."""
import os
import re
import time
from collections import Counter

import salary as sal
from .base import clean_html, country_hint, get_json

LIST_URL = 'https://api.smartrecruiters.com/v1/companies/{token}/postings?limit=100&offset={offset}'
DETAIL_URL = 'https://api.smartrecruiters.com/v1/companies/{token}/postings/{id}'
PAGE = 100
MAX_PAGES = int(os.environ.get('SR_MAX_PAGES', '60'))      # 6,000 postings per board per run
TYPE_COUNTS = Counter()                                     # raw type labels seen, logged each run so we can verify


def sr_employment(t) -> str:
    """Handles 'Full-time', 'fulltime', 'full time', 'permanent', 'Contract', 'Part-time', 'Temporary', 'Internship'..."""
    t = t if isinstance(t, dict) else {}
    s = re.sub(r'[^a-z]', '', f"{t.get('id', '')}{t.get('label', '')}".lower())
    if not s:
        return 'unspecified'
    if 'intern' in s:
        return 'internship'
    if 'parttime' in s:
        return 'part_time'
    if any(w in s for w in ('contract', 'temp', 'freelance', 'seasonal', 'casual', 'perdiem', 'consult', 'volunteer')):
        return 'contract'
    if any(w in s for w in ('fulltime', 'permanent', 'regular', 'employee')):
        return 'full_time'
    return 'unspecified'            # unknown wording is kept, never silently dropped


class SmartRecruitersCollector:
    def fetch(self, board_token: str, company_name: str) -> list[dict]:
        jobs, offset = [], 0
        for _ in range(MAX_PAGES):
            data = get_json(None, LIST_URL.format(token=board_token, offset=offset))
            jobs += self.parse(data, company_name, board_token)
            time.sleep(0.1)
            offset += PAGE
            if len(data.get('content') or []) < PAGE or offset >= int(data.get('totalFound') or 0):
                return jobs
        # more pages than we allow: refuse rather than return a partial list (a partial list would wrongly close jobs)
        raise RuntimeError(f'Board has more than {MAX_PAGES * PAGE} postings; skipped (raise SR_MAX_PAGES or block it)')

    @staticmethod
    def parse(data, company_name: str, token: str) -> list[dict]:
        if not isinstance(data, dict) or 'content' not in data:
            raise ValueError(f'Unexpected SmartRecruiters response: {str(data)[:120]}')
        jobs = []
        for j in data['content']:
            loc = j.get('location') or {}
            country = loc.get('country') or ''
            parts = [loc.get('city'), loc.get('region'), country.upper()]
            typ = j.get('typeOfEmployment')
            TYPE_COUNTS[f"{(typ or {}).get('id')}|{(typ or {}).get('label')}"] += 1
            jobs.append({
                'source_job_id': str(j['id']),
                'title': (j.get('name') or '').strip(),
                'company': company_name,
                'location': ', '.join(p for p in parts if p) or loc.get('fullLocation') or '',
                'description': '',
                'application_url': f"https://jobs.smartrecruiters.com/{token}/{j['id']}",
                'posted_at': j.get('releasedDate'),
                'last_updated_at': None,
                'workplace_hint': 'remote' if loc.get('remote') else ('hybrid' if loc.get('hybrid') else None),
                'country_hint': country_hint(country),
                'employment_type': sr_employment(typ),
                'salary': None,
                'salary_checked': False,
            })
        return jobs

    def detail(self, board_token: str, job_id: str) -> dict:
        j = get_json(None, DETAIL_URL.format(token=board_token, id=job_id))
        time.sleep(0.1)
        return self.parse_detail(j)

    @staticmethod
    def parse_detail(j: dict) -> dict:
        sections = ((j.get('jobAd') or {}).get('sections')) or {}
        text = ' '.join(clean_html(s.get('text')) for s in sections.values() if isinstance(s, dict))
        return {'posted_at': j.get('releasedDate'), 'text': text, 'salary': None}
