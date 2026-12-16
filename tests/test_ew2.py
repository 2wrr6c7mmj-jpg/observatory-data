import io
import unittest
import zipfile
from datetime import date, datetime, timedelta, timezone

from analysis import ew
from collectors import ew2


def xlsx(rows):
    """A tiny xlsx with inline shared strings, enough for xlsx_rows."""
    strings, sheet = [], []
    for r, row in enumerate(rows, 1):
        cells = []
        for c, v in enumerate(row):
            strings.append(v)
            cells.append(f'<c r="{chr(65 + c)}{r}" t="s"><v>{len(strings) - 1}</v></c>')
        sheet.append(f'<row r="{r}">{"".join(cells)}</row>')
    ns = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('xl/sharedStrings.xml', f'<sst xmlns="{ns}">' + ''.join(f'<si><t>{s}</t></si>' for s in strings) + '</sst>')
        z.writestr('xl/worksheets/sheet1.xml', f'<worksheet xmlns="{ns}"><sheetData>{"".join(sheet)}</sheetData></worksheet>')
    return buf.getvalue()


class CollectorParseTest(unittest.TestCase):
    def test_gold_table(self):
        rows = ew2.xlsx_rows(xlsx([['项目', '2026.01', '', '2026.02', ''], ['4. 黄金', '3695.82', '2674.51', '3875.88', '2819.30'],
                                   ['', '7419万盎司', '7419万盎司', '7422万盎司', '7422万盎司']]))
        self.assertEqual(ew2.parse_gold(rows), {'2026-01': 7419, '2026-02': 7422})
        self.assertEqual(ew2.parse_gold([['x']]), {})

    def test_jodi_imports_only_numbers(self):
        text = ('REF_AREA,TIME_PERIOD,ENERGY_PRODUCT,FLOW_BREAKDOWN,UNIT_MEASURE,OBS_VALUE,ASSESSMENT_CODE\n'
                'CN,2026-01,CRUDEOIL,TOTIMPSB,KBD,12010.9394,3\nCN,2026-02,CRUDEOIL,TOTIMPSB,KBD,x,3\n'
                'CN,2026-01,CRUDEOIL,INDPROD,KBD,4427,3\nJP,2026-01,CRUDEOIL,TOTIMPSB,KBD,2000,1\n')
        self.assertEqual(ew2.parse_jodi(text), {'2026-01': 12010.9})

    def test_rmrb_both_formats_and_page_titles_skipped(self):
        class R:
            def __init__(self, status, body=b''):
                self.status, self.body = status, body
        pc = ('<a href="node_02.html">02版</a><a href="../../../content/202611/24/content_1.html">第01版：要闻 PDF下载</a>'
              '<a href="../../../content/202611/24/content_2.html">坚决反对台独分裂</a>').encode()
        old = '<a href="nw.D110000renmrb_20240126_1-01.htm">两岸融合</a>'.encode()

        def get_new(url):
            return R(200, pc) if 'node_01' in url else R(404)
        heads = ew2.rmrb_day(date(2026, 11, 24), get_new)
        self.assertEqual([h['title'] for h in heads], ['坚决反对台独分裂'])

        def get_old(url):
            if '/pc/' in url:
                return R(404)
            return R(200, old) if '_01.htm' in url else R(404)
        self.assertEqual([h['title'] for h in ew2.rmrb_day(date(2024, 1, 26), get_old)], ['两岸融合'])
        self.assertIsNone(ew2.rmrb_day(date(2024, 1, 27), lambda u: R(404)))

    def test_feed_needs_place_and_word(self):
        ms = int(datetime(2026, 11, 25, tzinfo=timezone.utc).timestamp() * 1000)
        feed = {'records': [{'title': '福建民兵拉动演练', 'publishedAt': ms, 'url': 'a'},
                            {'title': 'Taiwan says undersea cable cut near Matsu', 'publishedAt': ms, 'url': 'b'},
                            {'title': '征兵 in Germany', 'publishedAt': ms, 'url': 'c'}]}
        m = ew2.feed_matches(feed)
        self.assertEqual([i['url'] for i in m['mobilization']], ['a'])
        self.assertEqual([i['url'] for i in m['cables']], ['b'])
        self.assertEqual(m['conscription'], [])

    def test_feed_false_positives_are_left_out(self):
        ms = int(datetime(2026, 11, 25, tzinfo=timezone.utc).timestamp() * 1000)
        recs = [('Places to visit explains militia history', 'p1'),     # "PLA" inside words
                ('福建拉动消费', 'p2'),                                   # 拉动 in an economy story
                ('Taiwan extends conscription to one year', 'p3'),       # Taiwan's own conscription
                ('台湾国军征召后备军人', 'p4'),
                ('福建退役军人事务厅', 'p5'),                              # 退役 alone
                ('Taiwan extends conscription amid PLA pressure', 'p6'),  # Taiwan with PLA
                ('浙江召开征兵工作会议', 'p7')]                             # the routine twice-a-year call-up
        m = ew2.feed_matches({'records': [{'title': t, 'publishedAt': ms, 'url': u} for t, u in recs]})
        self.assertEqual(m['mobilization'] + m['conscription'], [])
        m = ew2.feed_matches({'records': [{'title': '解放军福建民兵演练', 'publishedAt': ms, 'url': 'q'}]})
        self.assertEqual([i['url'] for i in m['mobilization']], ['q'])

    # 2026-11-24〜12-15 に海底ケーブルとして数えた 6 件の見出し：どれも保護の方針の発言や論壇で、障害の報道ではない
    CABLE_POLICY = [
        'From fridges to cyber-attacks, Russia is escalating its hybrid war on Europe. Isn’t it time we really hit back? | Simon Tisdall',
        '[專題] 選後新局／中共介選目標轉向 不求在地代理人勝選但求分化台灣',
        '外交部推國情影片 林佳龍：持續與友邦分享經驗與技術',
        '台美國家韌性峰會 蔡英文籲海巡海軍合作強化海纜保護',
        'Ex-president urges Taiwan, Japan, US to jointly protect undersea cables',
        '[政治] 卓榮泰：AI發展機會與風險並存 政府強化數位韌性守護國安',
    ]

    def test_cables_need_a_damage_word_in_the_headline(self):
        ms = int(datetime(2026, 12, 14, tzinfo=timezone.utc).timestamp() * 1000)
        summary = 'Taiwan undersea cable to Matsu was cut in 2023; China'   # the background a policy story carries
        policy = [(t, summary, 'p%d' % n) for n, t in enumerate(self.CABLE_POLICY)] + [
            ('政府不斷強化海纜保護 台灣', '', 'q1'),                          # 不斷 (constantly) is not a cut
            ('防範中國切斷海纜 立院三讀修法', '', 'q2'),
            ('蓄意切斷台灣海纜最重判7年', '', 'q3'),
            ('Taiwan passes penalties for damaging undersea cables', '', 'q4'),
            ('What happens if China severs Taiwan’s undersea cables?', '', 'q5'),
            ('海纜若遭切斷 台灣如何維持通訊', '', 'q7'),
            ('Taiwan must prepare for undersea cable cuts in a blockade', '', 'q8'),
            ('澎湖海纜中斷演練 中華電信', '', 'q6'),
        ]
        reports = [
            ('台馬2號海纜斷裂 馬祖網路中斷', '', 'r1'),
            ('Chinese-crewed ship suspected of damaging Taiwan undersea cable', '', 'r2'),
            ('澎湖海纜受損 中華電信啟動備援', '', 'r3'),
            ('Matsu internet outage after subsea cable severed', '', 'r4'),
            ('台澎3號海纜斷了', '', 'r5'),
            ('馬祖2條海纜全斷', '', 'r6'),
            ('貨輪船錨勾斷台馬海纜', '', 'r7'),
            # in a PLA drill, or with how long the repair takes: the reports an early warning wants most
            ('共軍演習期間 台馬海纜又斷', '', 'r8'),
            ('Taiwan undersea cable cut during Chinese military drills', '', 'r9'),
            ('Matsu undersea cable severed amid PLA exercise', '', 'r10'),
            ('Matsu internet outage could last weeks after undersea cable cut', '', 'r11'),
            ('Repairs to severed Taiwan undersea cable would take a month', '', 'r12'),
            ('台澎海纜斷裂 中華電信：備援保護機制已啟動', '', 'r13'),
        ]
        m = ew2.feed_matches({'records': [{'title': t, 'summary': s, 'publishedAt': ms, 'url': u}
                                          for t, s, u in policy + reports]})
        self.assertEqual([i['url'] for i in m['cables']], [u for _, _, u in reports])
        self.assertEqual([i['url'] for i in m['cables_other']], [u for _, _, u in policy])   # kept, not counted

    def test_stored_cable_items_are_sorted_again_by_the_headline(self):
        counted = {'date': '2026-12-10', 'title': '台馬2號海纜斷裂', 'url': 'k'}
        moved_in = {'date': '2026-12-12', 'title': '台馬海纜又斷', 'url': 'n'}   # left out by an older rule
        policy = [{'date': '2026-12-14', 'title': t, 'url': 'x%d' % n} for n, t in enumerate(self.CABLE_POLICY)]
        doc = {'items': {'cables': policy + [counted], 'cables_other': [moved_in, dict(counted)],
                         'mobilization': [{'date': '2026-12-01', 'title': '福建民兵演练', 'url': 'm'}]}}
        self.assertEqual(ew2.sort_cable_items(doc), (6, 1))
        self.assertEqual([i['url'] for i in doc['items']['cables']], ['k', 'n'])
        self.assertEqual(sorted(i['url'] for i in doc['items']['cables_other']), sorted(i['url'] for i in policy))
        self.assertEqual(len(doc['items']['mobilization']), 1)   # the other words are left as they are
        self.assertEqual(ew2.sort_cable_items(doc), (0, 0))
        self.assertEqual(ew2.sort_cable_items({'items': {}}), (0, 0))

    def test_jodi_names_and_ok(self):
        self.assertTrue(ew2.jodi_url(2026, 2026).endswith('/primaryyear2026.csv'))
        self.assertTrue(ew2.jodi_url(2024, 2026).endswith('/2024.csv'))

        class R:
            status, body = 404, b''
        with self.assertRaises(RuntimeError):
            ew2.ok(R(), 'u')
        R.status = 200
        self.assertIs(ew2.ok(R(), 'u').status, 200)

    def test_old_layout_unquoted_href(self):
        html = '<Area shape="polygon" href="nw.D110000renmrb_20241130_1-01.htm"><a href=nw.D110000renmrb_20241130_1-01.htm>扎根中国大地  </a><a href="x.htm">y</a>'
        self.assertEqual(ew2.links(html), [('nw.D110000renmrb_20241130_1-01.htm', '扎根中国大地'), ('x.htm', 'y')])

    def test_rmrb_edition_without_headlines_is_empty_not_error(self):
        class R:
            def __init__(self, status, body=b''):
                self.status, self.body = status, body
        self.assertEqual(ew2.rmrb_day(date(2026, 11, 24), lambda u: R(200, b'<a href="node_02.html">x</a>') if 'node_01' in u else R(404)), [])

    def test_merge_ranges(self):
        self.assertEqual(ew2.merge_ranges([['2026-01-05', '2026-01-09'], ['2026-01-01', '2026-01-04'], ['2026-02-01', '2026-02-02']]),
                         [['2026-01-01', '2026-01-09'], ['2026-02-01', '2026-02-02']])


class MainArgsTest(unittest.TestCase):
    def test_no_sources_means_all_and_unknown_is_refused(self):
        called = []
        old = dict(ew2.RUNNERS)
        old_save = ew2.save
        try:
            for k in ew2.RUNNERS:
                ew2.RUNNERS[k] = (lambda k: lambda a: called.append(k) or {})(k)
            ew2.save = lambda name, doc: None
            self.assertEqual(ew2.main([]), 0)
            self.assertEqual(called, list(old))
            with self.assertRaises(SystemExit):
                ew2.main(['nope'])
        finally:
            ew2.RUNNERS.update(old)
            ew2.save = old_save


class ScoringTest(unittest.TestCase):
    def test_monthly_waits_for_publication_and_diff(self):
        months = {f'2025-{m:02d}': 7000 + 3 * m for m in range(1, 13)}
        months.update({f'2024-{m:02d}': 6950 + 3 * m for m in range(1, 13)})
        months['2026-01'] = 7300
        a = ew.assess_monthly(months, date(2026, 2, 6), 7, diff=True)
        self.assertEqual(a['month'], '2025-12')
        b = ew.assess_monthly(months, date(2026, 2, 8), 7, diff=True)
        self.assertEqual(b['month'], '2026-01')
        self.assertEqual(b['score'], 3)

    def test_monthly_short_history_is_null(self):
        a = ew.assess_monthly({'2026-01': 1, '2026-02': 2}, date(2026, 6, 1), 7)
        self.assertIsNone(a['score'])

    def test_down_direction(self):
        s = {date(2026, 6, 30) - timedelta(days=i): 100 for i in range(400)}
        for i in range(7):
            s[date(2026, 6, 30) - timedelta(days=i)] = 10
        self.assertEqual(ew.assess_count(s, date(2026, 6, 30), down=True)['score'], 3)
        self.assertEqual(ew.assess_count(s, date(2026, 6, 30))['score'], 0)

    def test_feed_event_needs_the_whole_window_covered(self):
        doc = {'covered': [['2026-10-01T00:00Z', '2026-11-30T23:59Z']], 'items': {'cables': [{'date': '2026-11-26', 'title': 'x'}]}}
        self.assertIsNone(ew.feed_event(doc, 'cables', date(2026, 10, 15))['score'])   # window starts 09-16: not covered
        self.assertEqual(ew.feed_event(doc, 'cables', date(2026, 11, 27))['score'], 1)
        self.assertEqual(ew.feed_event(doc, 'mobilization', date(2026, 11, 27))['score'], 0)
        gap = {'covered': [['2026-10-01T00:00Z', '2026-11-10T00:00Z'], ['2026-11-11T06:00Z', '2026-11-30T23:59Z']], 'items': {}}
        self.assertIsNone(ew.feed_event(gap, 'cables', date(2026, 11, 27))['score'])

    def test_feed_event_on_today_uses_the_last_complete_day(self):
        now = datetime(2026, 11, 27, 6, 41, tzinfo=timezone.utc)
        spans = [['2026-10-20T00:00Z', ew2.iso(now)]]
        doc = {'covered': spans, 'items': {'cables': [{'date': '2026-11-26', 'title': 'x'}]}}
        r = ew.feed_event(doc, 'cables', date(2026, 11, 27))
        self.assertEqual((r['score'], r['as_of']), (1, '2026-11-26'))

    def test_covered_spans(self):
        sp = [['2026-11-01T00:00Z', '2026-11-03T00:00Z'], ['2026-11-03T00:00Z', '2026-11-05T12:00Z']]
        self.assertTrue(ew.covered(sp, date(2026, 11, 1), date(2026, 11, 4)))
        self.assertFalse(ew.covered(sp, date(2026, 11, 1), date(2026, 11, 5)))
        self.assertTrue(ew.covered([['2026-11-01', '2026-11-05']], date(2026, 11, 2), date(2026, 11, 5)))
        self.assertEqual(ew2.merge_spans([['2026-11-01T00:00Z', '2026-11-02T00:00Z'], ['2026-11-02T00:00Z', '2026-11-03T00:00Z'],
                                          ['2026-11-04T00:00Z', '2026-11-05T00:00Z']]),
                         [['2026-11-01T00:00Z', '2026-11-03T00:00Z'], ['2026-11-04T00:00Z', '2026-11-05T00:00Z']])

    def test_ew2_indicators_without_data_are_null_not_zero(self):
        inds = ew.ew2_indicators({}, date(2026, 11, 25))
        self.assertTrue(inds)
        self.assertTrue(all(i['score'] is None for i in inds))
        self.assertEqual(len({i['id'] for i in inds}), len(inds))

    def test_jwc_and_ioda(self):
        t = int(datetime(2026, 11, 24, 3, tzinfo=timezone.utc).timestamp())
        src = {'ew2': {'jwc': {'circulars': {'JWLA-036': {'first_seen': '2026-11-20', 'east_asia_terms': ['Taiwan']}}},
                       'ioda': {'verified': {'at': 'x'}, 'covered': [['2026-11-01T00:00Z', '2026-11-30T00:00Z']],
                                'events': [{'start': t, 'duration': 7200}]}}}
        inds = {i['id']: i for i in ew.ew2_indicators(src, date(2026, 11, 25))}
        self.assertEqual(inds['war-risk']['score'], 3)
        self.assertEqual(inds['cables']['score'], 2)
        self.assertIsNone({i['id']: i for i in ew.ew2_indicators(src, date(2026, 11, 10))}['war-risk']['score'])
        src['ew2']['ioda'].pop('verified')
        self.assertIsNone({i['id']: i for i in ew.ew2_indicators(src, date(2026, 11, 25))}['cables']['score'])

    def test_gold_alone_is_one_point_and_trial_indicators_do_not_judge(self):
        months = {f'2024-{m:02d}': 7000 + m for m in range(1, 13)}
        months.update({f'2025-{m:02d}': 7020 + m for m in range(1, 12)})
        months['2025-12'] = 7200
        src = {'ew2': {'gold': {'months': {k: {'value': v} for k, v in months.items()}}}}
        g = {i['id']: i for i in ew.ew2_indicators(src, date(2026, 1, 10))}['gold']
        self.assertEqual(g['score'], 1)
        self.assertNotIn('judged', g, 'ew-3: gold enters the verdict')
        mk = lambda layer, cat, sc, **kw: {'layer': layer, 'id': f'{layer}{cat}{sc}', 'category': cat, 'score': sc, 'status': 'collected', **kw}  # noqa: E731
        base = [mk('action', 'military', 0), mk('action', 'law_enforcement', 0)]
        j = ew.judge(base + [mk('strategic', 'money', 3, judged=False), mk('deployment', 'transport', 3, judged=False)])
        self.assertEqual(j['verdict'], 'normal')
        self.assertEqual(len(j['trial_hot']), 2)
        self.assertEqual(j['ceiling'], 'exercise')

    def test_ew3_only_cables_stay_out_of_the_verdict(self):
        self.assertEqual(ew.TRIAL, {'cables'})

    def test_logistics_in_the_deployment_layer_do_not_make_an_exercise(self):
        mk = lambda layer, cat, sc: {'layer': layer, 'id': f'{layer}{cat}{sc}', 'category': cat, 'score': sc, 'status': 'collected'}  # noqa: E731
        base = [mk('action', 'military', 0), mk('action', 'law_enforcement', 0)]
        j = ew.judge(base + [mk('deployment', 'transport', 3)])
        self.assertEqual((j['verdict'], j['hot_ops'], j['hot_logistics']), ('normal', [], ['transport']))
        self.assertIsNone(j['ceiling'])
        self.assertEqual(ew.judge(base + [mk('deployment', 'infrastructure', 2)])['verdict'], 'exercise')

    def test_unknown_ignores_trial_indicators(self):
        mk = lambda layer, cat, sc, **kw: {'layer': layer, 'id': f'{layer}{cat}{sc}', 'category': cat, 'score': sc, 'status': 'collected', **kw}  # noqa: E731
        j = ew.judge([mk('action', 'military', 0), mk('action', 'law_enforcement', 0, judged=False)])
        self.assertEqual(j['verdict'], 'unknown')

    def test_monthly_stale_is_null(self):
        months = {f'2024-{m:02d}': m for m in range(1, 13)}
        months.update({f'2025-{m:02d}': m for m in range(1, 13)})
        self.assertIsNone(ew.assess_monthly(months, date(2026, 6, 1), 7)['score'])
        self.assertIsNotNone(ew.assess_monthly(months, date(2026, 1, 20), 7)['score'])

    def test_no_shipyard_indicator(self):
        # 所有者の指示（2026-11-30）「造船所の欄は削除」：戦略層は金・原油・人民日報の 3 つ
        ids = [i['id'] for i in ew.ew2_indicators({}, date(2026, 6, 30)) if i['layer'] == 'strategic']
        self.assertEqual(ids, ['gold', 'oil-imports', 'rhetoric'])

    def test_alert_from_logistics(self):
        mk = lambda layer, cat, sc: {'layer': layer, 'id': f'{layer}{cat}{sc}', 'category': cat, 'score': sc, 'status': 'collected'}  # noqa: E731
        base = [mk('action', 'military', 0), mk('action', 'law_enforcement', 0)]
        self.assertEqual(ew.judge(base + [mk('strategic', 'money', 2), mk('deployment', 'transport', 3)])['verdict'], 'alert')
        self.assertEqual(ew.judge(base + [mk('strategic', 'money', 2), mk('mobilization', 'money', 3)])['verdict'], 'normal')
        self.assertIsNone(ew.judge(base + [mk('strategic', 'money', 0)])['ceiling'])


class RmrbTransientTest(unittest.TestCase):
    def run_with(self, fn, days):
        from unittest import mock
        import contextlib
        saved = {}
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(ew2, 'rmrb_day_retry', fn), \
                mock.patch.object(ew2, 'load', lambda n, d: {'days': {}}), \
                mock.patch.object(ew2, 'save', lambda n, d: saved.update(d)):
            return ew2.run_rmrb(days), saved

    def test_broken_connection_is_skipped_listed_and_run_goes_on(self):
        import http.client
        calls = []

        def flaky(day, get=None, wait=0):
            calls.append(day.isoformat())
            if len(calls) in (2, 3):
                raise http.client.IncompleteRead(b'x')
            return [{'page': 1, 'title': 't', 'url': 'u'}]
        out, saved = self.run_with(flaky, 6)
        self.assertNotIn('stopped_before', out)
        self.assertEqual(len(calls), 7)
        self.assertEqual(out['skipped'], calls[1:3])
        self.assertEqual(sorted(saved['days']), sorted(calls[:1] + calls[3:]))

    def test_five_failures_in_a_row_stop_keep_what_was_fetched_and_report(self):
        import http.client
        calls = []

        def broken_after_two(day, get=None, wait=0):
            calls.append(day.isoformat())
            if len(calls) > 2:
                raise http.client.IncompleteRead(b'x')
            return [{'page': 1, 'title': 't', 'url': 'u'}]
        out, saved = self.run_with(broken_after_two, 20)
        self.assertEqual(len(calls), 7)
        self.assertEqual(out['stopped_before'], calls[-1])
        self.assertEqual(out['skipped'], calls[2:])
        self.assertEqual(sorted(saved['days']), sorted(calls[:2]))

    def test_http_error_is_not_swallowed(self):
        import urllib.error

        def http_err(day, get=None, wait=0):
            raise urllib.error.HTTPError('u', 500, 'x', {}, None)
        with self.assertRaises(urllib.error.HTTPError):
            self.run_with(http_err, 3)

    def test_retry_once_then_success_or_raise(self):
        import http.client
        n = []

        def get(url):
            n.append(url)
            if len(n) == 1:
                raise http.client.IncompleteRead(b'x')
            return ew2.polite.Response(url, 404, {}, b'')
        self.assertIsNone(ew2.rmrb_day_retry(date(2024, 1, 27), get, wait=0))
        self.assertEqual(len(n), 3)   # broken, then pc 404 + old 404

        def always(url):
            raise http.client.IncompleteRead(b'x')
        with self.assertRaises(http.client.IncompleteRead):
            ew2.rmrb_day_retry(date(2024, 1, 27), always, wait=0)


if __name__ == '__main__':
    unittest.main()
