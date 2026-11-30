import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'collector'))
import main
import sources.workday as wd
from sources.workday import WorkdayCollector as WD, board_urls, posted_days
from test_collector import P, BOARD, FAR, Fake, raw


def test_board_urls():
    assert board_urls('https://citi.wd5.myworkdayjobs.com/2') == ('https://citi.wd5.myworkdayjobs.com/wday/cxs/citi/2', 'https://citi.wd5.myworkdayjobs.com/2')
    assert board_urls('https://citi.wd5.myworkdayjobs.com/en-US/2/')[0].endswith('/cxs/citi/2')        # locale prefix dropped
    assert board_urls('https://wd5.myworkdaysite.com/recruiting/microchiphr/External') == (
        'https://wd5.myworkdaysite.com/wday/cxs/microchiphr/External', 'https://wd5.myworkdaysite.com/recruiting/microchiphr/External')
    for bad in ('https://example.com/careers', 'globalhr/wd5/Site', ''):
        try: board_urls(bad); assert False, bad
        except ValueError: pass


def test_posted_days():
    assert posted_days('Posted Today') == 0 and posted_days('Posted Yesterday') == 1
    assert posted_days('Posted 5 Days Ago') == 5 and posted_days('Posted 30+ Days Ago') == 30
    assert posted_days('') is None and posted_days('Evergreen') is None


def post(i, days, loc='Austin, TX'):
    t = 'Posted Today' if days == 0 else f'Posted {days} Days Ago' if days < 30 else 'Posted 30+ Days Ago'
    return {'title': 'Software Engineer', 'externalPath': f'/job/{loc}/SE_{i}', 'locationsText': loc, 'postedOn': t, 'bulletFields': [f'R{i}']}


def pages(days_by_page):
    """Fake Workday: one list of day-ages per page of 20."""
    state = {'calls': 0}
    def fake(url, payload):
        state['calls'] += 1
        assert url.endswith('/jobs') and payload['limit'] == 20 and payload['searchText'] == ''
        n = payload['offset'] // 20
        ds = days_by_page[n] if n < len(days_by_page) else []
        return {'total': 999, 'jobPostings': [post(f'{n}-{k}', d) for k, d in enumerate(ds)]}
    return fake, state


def test_stops_after_a_page_of_old_postings_and_verifies_order():
    wd.time.sleep = lambda *_: None
    fresh = [3] * 20
    fake, st = pages([fresh, fresh, [1] * 10 + [31] * 10, [30] * 20, [30] * 20, [30] * 20, fresh])   # newest-first, then 2 verify pages
    wd.post_json = fake; wd.WD_STATS.clear()
    jobs = WD().fetch('https://x.wd5.myworkdayjobs.com/S', 'X')
    assert len(jobs) == 80 and st['calls'] == 6            # pages 1-4 kept, then 2 verification pages, then stop
    assert wd.WD_STATS['stopped_early'] == 1 and wd.WD_STATS['order_violations'] == 0 and len(jobs) == 80
    assert jobs[0]['posted_approx'] and jobs[0]['application_url'] == 'https://x.wd5.myworkdayjobs.com/S/job/Austin, TX/SE_0-0'


def test_detects_a_list_that_is_not_newest_first():
    wd.time.sleep = lambda *_: None
    fake, st = pages([[30] * 20, [30] * 20, [2] * 5 + [30] * 15, [30] * 20])
    wd.post_json = fake; wd.WD_STATS.clear()
    jobs = WD().fetch('https://x.wd5.myworkdayjobs.com/S', 'X')
    assert wd.WD_STATS['order_violations'] == 1                                # logged for you
    assert sum(1 for j in jobs if j['posted_at'] and j['posted_at'] > '2026-01-01' and 'SE_2-' in j['source_job_id']) == 5   # fresh ones kept


def test_short_page_and_2000_cap():
    wd.time.sleep = lambda *_: None
    fake, st = pages([[2] * 20, [3] * 7]); wd.post_json = fake; wd.WD_STATS.clear()
    assert len(WD().fetch('https://x.wd5.myworkdayjobs.com/S', 'X')) == 27 and st['calls'] == 2
    fake, st = pages([[1] * 20] * 150); wd.post_json = fake; wd.WD_STATS.clear()
    assert len(WD().fetch('https://x.wd5.myworkdayjobs.com/S', 'X')) == 2000 and st['calls'] == 100 and wd.WD_STATS['hit_2000_cap'] == 1
    wd.post_json = lambda u, p: {'oops': 1}
    try: WD().fetch('https://x.wd5.myworkdayjobs.com/S', 'X'); assert False
    except ValueError: pass


def test_parse_detail():
    d = WD.parse_detail({'jobPostingInfo': {'startDate': '2026-11-20', 'location': 'Austin, Texas', 'country': {'descriptor': 'United States of America'},
        'timeType': 'Full time', 'remoteType': 'Hybrid', 'jobDescription': '&lt;p&gt;Pay $120,000 - $150,000&lt;/p&gt;'}})
    assert d['posted_at'] == '2026-11-20T00:00:00+00:00' and d['location'] == 'Austin, Texas, United States of America'
    assert d['country_hint'] == 'US' and d['workplace_hint'] == 'hybrid' and d['employment_type'] == 'full_time' and 'Pay $120,000' in d['text']
    assert WD.parse_detail({})['posted_at'] is None


def wd_job(i, loc='3 Locations', approx_day='2026-11-27T00:00:00+00:00'):
    r = raw(i, loc=loc, posted=approx_day); r['posted_approx'] = True; return r


def run(rows, details, existing=None):
    c = Fake(rows, details); c.detail_gives_location = True      # same flag the real WorkdayCollector has
    main.COLLECTORS['workday'] = c
    return main.process_board({**BOARD, 'source_id': 'workday', 'board_token': 'https://x.wd5.myworkdayjobs.com/S'}, P, existing or {}, FAR)


def test_detail_fixes_three_locations_and_date():
    main.EMP_RULES = {}
    us = {'posted_at': '2026-11-20T00:00:00+00:00', 'text': '', 'location': 'Austin, Texas, United States of America', 'country_hint': 'US', 'workplace_hint': None, 'employment_type': 'full_time'}
    uk = {'posted_at': '2026-11-21T00:00:00+00:00', 'text': '', 'location': 'London, United Kingdom', 'country_hint': 'GB', 'workplace_hint': None, 'employment_type': 'full_time'}
    res = run([wd_job('1'), wd_job('2')], {'1': us, '2': uk})
    by = {r['source_job_id']: r for r in res['rows']}
    assert list(by) == ['1']                                                   # the UK one is dropped after its real location is known
    assert by['1']['location'].startswith('Austin') and by['1']['state'] == 'TX' and by['1']['country'] == 'US'
    assert by['1']['posted_at'] == '2026-11-20T00:00:00+00:00' and by['1']['employment_type'] == 'full_time'


def test_known_date_is_not_replaced_by_a_fresh_estimate():
    ex = {'id': 5, 'status': 'active', 'title': 'Software Engineer', 'location': 'Austin, TX', 'application_url': 'https://x/1',
          'posted_at': '2026-11-20T00:00:00+00:00', 'profile_ids': [1], 'salary_checked': True, 'salary_text': None}
    r = wd_job('1', loc='Austin, TX', approx_day='2026-11-28T00:00:00+00:00'); r['salary_checked'] = True
    res = run([r], {}, {'1': ex})
    assert res['rows'] == [] and res['matched'] == 1                          # nothing changed, so nothing is written


def test_optional_full_time_rule_for_workday():
    pt = {'posted_at': None, 'text': '', 'location': 'Austin, Texas, United States of America', 'country_hint': 'US', 'workplace_hint': None, 'employment_type': 'part_time'}
    main.EMP_RULES = {'workday': {'full_time'}}
    res = run([wd_job('1')], {'1': pt}); assert res['rows'] == [] and res['dropped_emp']['part_time'] == 1
    main.EMP_RULES = {}
    assert len(run([wd_job('1')], {'1': pt})['rows']) == 1                     # default: no filter on Workday
    main.EMP_RULES = {'smartrecruiters': {'full_time'}}


def test_unclear_location_is_not_stored_when_detail_never_ran():
    main.EMP_RULES = {}
    main.DETAIL_CAP = 0                                           # no detail calls allowed
    res = run([wd_job('1')], {})
    main.DETAIL_CAP = 40
    assert res['rows'] == []                                      # "3 Locations" + profile forbids unclear -> not stored
    ok = {'posted_at': None, 'text': '', 'location': 'Austin, Texas, United States of America', 'country_hint': 'US', 'workplace_hint': None, 'employment_type': 'full_time'}
    assert len(run([wd_job('1')], {'1': ok})['rows']) == 1        # with detail it is stored
    main.COLLECTORS['greenhouse'] = Fake([raw('9', loc='Remote')])
    assert main.process_board({**BOARD, 'source_id': 'greenhouse'}, P, {}, FAR)['rows'] == []     # other vendors behave exactly as before
