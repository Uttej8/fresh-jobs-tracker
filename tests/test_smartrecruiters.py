import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'collector'))
import main
from sources.smartrecruiters import SmartRecruitersCollector as SR, sr_employment
from test_collector import P, BOARD, FAR, Fake, raw, run


def test_employment_wordings():
    f = lambda i, l: sr_employment({'id': i, 'label': l})
    for lab in ('Full-time', 'fulltime', 'Full time', 'FULL TIME', 'Full_Time', 'Permanent', 'Regular', 'Employee'):
        assert f('', lab) == 'full_time', lab
    assert f('permanent', 'Full-time') == 'full_time'            # SmartRecruiters id vs label
    for lab in ('Contract', 'Contractor', 'Temporary', 'Freelance', 'Seasonal', 'Per Diem', 'Consultant'):
        assert f('', lab) == 'contract', lab
    assert f('', 'Part-time') == 'part_time' and f('', 'Permanent part time') == 'part_time'
    assert f('', 'Internship') == 'internship'
    assert sr_employment(None) == 'unspecified' and f('', 'Something new') == 'unspecified'


def page(n, **kw):
    return {'totalFound': n, 'content': [dict({'id': str(i), 'name': 'Software Engineer', 'releasedDate': '2026-11-25T10:00:00.000Z',
            'location': {'city': 'Austin', 'region': 'TX', 'country': 'us', 'remote': False},
            'typeOfEmployment': {'id': 'permanent', 'label': 'Full-time'}}, **kw) for i in range(n)]}


def test_parse():
    j = SR.parse({'content': [{'id': '7', 'name': ' Data Analyst ', 'releasedDate': '2026-11-20T00:00:00.000Z',
        'location': {'city': 'Remote', 'country': 'us', 'remote': True}, 'typeOfEmployment': {'id': 'contract', 'label': 'Contract'}}]}, 'Acme', 'acme')[0]
    assert j['application_url'] == 'https://jobs.smartrecruiters.com/acme/7' and j['title'] == 'Data Analyst'
    assert j['workplace_hint'] == 'remote' and j['country_hint'] == 'US' and j['employment_type'] == 'contract'
    assert j['posted_at'] == '2026-11-20T00:00:00.000Z' and j['salary_checked'] is False
    d = SR.parse_detail({'releasedDate': '2026-11-20T00:00:00Z', 'jobAd': {'sections': {'jobDescription': {'text': '&lt;p&gt;Pay $100,000 - $130,000 per year&lt;/p&gt;'}}}})
    assert 'Pay $100,000' in d['text']
    try:
        SR.parse([], 'A', 'a'); assert False
    except ValueError:
        pass


def test_pagination_and_cap(monkeypatch=None):
    import sources.smartrecruiters as m
    calls = []
    def fake(_s, url):
        off = int(url.split('offset=')[1]); calls.append(off)
        return {'totalFound': 250, 'content': page(100)['content'] if off < 200 else page(50)['content']}
    m.get_json = fake; m.time.sleep = lambda *_: None
    assert len(SR().fetch('x', 'X')) == 250 and calls == [0, 100, 200]
    m.get_json = lambda _s, url: {'totalFound': 10**6, 'content': page(100)['content']}
    m.MAX_PAGES = 3
    try:
        SR().fetch('x', 'X'); assert False
    except RuntimeError as e:
        assert 'more than 300' in str(e)               # refuses a partial list instead of closing jobs wrongly


def test_full_time_rule_only_for_smartrecruiters():
    types = [('1', 'full_time'), ('2', 'contract'), ('3', 'part_time'), ('4', 'unspecified'), ('5', 'internship')]
    def mk(sid):
        r = []
        for i, t in types:
            x = raw(i); x['employment_type'] = t; r.append(x)
        return r
    main.EMP_RULES = {'smartrecruiters': {'full_time'}}
    main.COLLECTORS['smartrecruiters'] = Fake(mk('sr')); b = {**BOARD, 'source_id': 'smartrecruiters'}
    res = main.process_board(b, P, {}, FAR)
    assert sorted(r['source_job_id'] for r in res['rows']) == ['1', '4'] and dict(res['dropped_emp']) == {'contract': 1, 'part_time': 1, 'internship': 1}
    main.COLLECTORS['lever'] = Fake(mk('lv'))                                  # an existing vendor: NOTHING dropped
    res = main.process_board({**BOARD, 'source_id': 'lever'}, P, {}, FAR)
    assert len(res['rows']) == 5 and not res['dropped_emp']
    main.EMP_RULES = {'smartrecruiters': {'full_time', 'internship'}}           # SR_EMPLOYMENT=full_time,internship
    res = main.process_board(b, P, {}, FAR); assert len(res['rows']) == 3
    main.EMP_RULES = {}                                                         # SR_EMPLOYMENT=all
    res = main.process_board(b, P, {}, FAR); assert len(res['rows']) == 5


def test_job_that_turns_into_contract_gets_closed():
    main.EMP_RULES = {'smartrecruiters': {'full_time'}}
    x = raw(1); x['employment_type'] = 'contract'
    main.COLLECTORS['smartrecruiters'] = Fake([x])
    ex = {'id': 11, 'status': 'active', 'title': 'Software Engineer', 'location': 'Austin, TX', 'application_url': 'https://x/1',
          'posted_at': None, 'profile_ids': [1], 'salary_checked': True, 'salary_text': None}
    res = main.process_board({**BOARD, 'source_id': 'smartrecruiters'}, P, {'1': ex}, FAR)
    assert res['close_ids'] == [11]
    main.EMP_RULES = {'smartrecruiters': {'full_time'}}


def test_funnel_explains_where_postings_die():
    from datetime import datetime, timedelta, timezone
    old = (datetime.now(timezone.utc) - timedelta(days=90)).isoformat()
    main.EMP_RULES = {}
    rows = [raw(1), raw(2, title='Cybersecurity Analyst'), raw(3, loc='London, United Kingdom'), raw(4, posted=old, checked=True)]
    main.COLLECTORS['smartrecruiters'] = Fake(rows)
    res = main.process_board({**BOARD, 'source_id': 'smartrecruiters'}, P, {}, FAR)
    f = res['funnel']
    assert f['postings kept after employment filter'] == 4 and f['died: title'] == 1 and f['died: location'] == 1 and f['died: age'] == 1
    assert res['matched'] == 1
    main.COLLECTORS['lever'] = Fake(rows)
    assert not main.process_board({**BOARD, 'source_id': 'lever'}, P, {}, FAR)['funnel']       # other vendors: no extra work
    main.EMP_RULES = {'smartrecruiters': {'full_time'}}
