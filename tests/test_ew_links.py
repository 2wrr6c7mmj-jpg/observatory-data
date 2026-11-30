"""indicators.json の各指標の links：外部の公表元の URL だけを、最大 5 件。"""
import unittest
from datetime import date, timedelta

from analysis import ew
from analysis import links as L

AT = date(2026, 11, 30)


def base_src():
    src = {k: {} for k in ('aircraft', 'crossings', 'navy', 'ships', 'senkaku')}
    src.update({'jso_rows': [], 'jso_last_release': None, 'rmrb_daily': {}, 'ferry_fujian': {}, 'ferry_bohai': {}})
    src['ew2'] = {k: None for k in ('gold', 'oil', 'jwc', 'rmrb', 'feed', 'ioda', 'ferries')}
    return src


def by_id(inds):
    return {i['id']: i for i in inds}


class ExternalTest(unittest.TestCase):
    def test_only_outside_publishers_pass(self):
        ok = ['https://www.mod.go.jp/js/pdf/2026/p20261127_01.pdf', 'http://www.fa.gov.tw/view.php?id=1',
              'https://notams.aim.faa.gov/notamSearch/nsapp.html#/']
        bad = ['https://github.com/x/y', 'https://raw.githubusercontent.com/x/y/main/a.json', 'https://x.github.io/a',
               'https://observatory-watch.pages.dev/api/feeds', 'https://notam-watch.pages.dev/', 'https://a.b.workers.dev/',
               'https://pub-1.r2.dev/a', 'https://acct.r2.cloudflarestorage.com/b', 'javascript:alert(1)', 'ftp://a.example/x',
               'https://user:pw@example.com/', 'https://exa mple.com/', 'https://localhost/', '', None, 3, '/relative/path']
        self.assertEqual([L.external(u) for u in ok], ok)
        self.assertEqual([L.external(u) for u in bad], [None] * len(bad))

    def test_cap_drops_empty_and_repeats(self):
        xs = [L.link('a', f'https://e.example/{i % 3}') for i in range(9)] + [None]
        self.assertEqual([x['url'] for x in L.cap(xs)], [f'https://e.example/{i}' for i in range(3)])
        self.assertEqual(len(L.cap([L.link('a', f'https://e.example/{i}') for i in range(9)])), L.MAX_LINKS)
        self.assertIsNone(L.link('', 'https://e.example/'))


class IndicatorLinksTest(unittest.TestCase):
    def build(self, src, refs, named=(), events=()):
        inds = ew.build_indicators(src, list(named), list(events), AT, with_series=False)
        return by_id(ew.add_links(inds, src, refs, list(named), list(events), AT))

    def test_every_indicator_has_links_and_none_point_to_the_back_end(self):
        src = base_src()
        src['ew2']['feed'] = {
            'covered': [['2026-10-01T00:00Z', '2026-12-01T00:00Z']],
            'url': 'https://observatory-watch.pages.dev/api/feeds',
            'items': {'mobilization': [
                {'date': '2026-11-25', 'title': 'outside', 'url': 'https://www.scmp.com/news/a'},
                {'date': '2026-11-26', 'title': 'site', 'url': 'https://observatory-watch.pages.dev/news/1'},
                {'date': '2026-11-27', 'title': 'repo', 'url': 'https://github.com/o/r/blob/main/x.json'},
                {'date': '2026-09-01', 'title': 'old', 'url': 'https://www.scmp.com/news/old'},
            ], 'conscription': [], 'cables': [{'date': '2026-11-29', 'title': 'cable', 'url': 'https://www.cna.com.tw/x'}]}}
        src['ew2']['ioda'] = {'url': 'https://ioda.inetintel.cc.gatech.edu/'}
        src['ew2']['ferries'] = {'url': 'https://globalfishingwatch.org/'}
        src['ew2']['gold'] = {'url': 'https://www.safe.gov.cn/safe/whcb/index.html', 'months': {}}
        src['ew2']['jwc'] = {'url': 'https://lmalloyds.com/specialist-areas/underwriting/listed-areas/',
                             'circulars': {'JWLA-035': {'first_seen': '2026-11-25', 'east_asia_terms': [], 'url': 'https://lmalloyds.com/wp-content/uploads/2026/09/JWLA-035.pdf'},
                                           'JWLA-034': {'first_seen': '2026-11-20', 'east_asia_terms': ['Taiwan'], 'url': 'https://lmalloyds.com/JWLA-034.pdf'},
                                           'JWLA-036': {'first_seen': '2026-12-25', 'east_asia_terms': ['Taiwan'], 'url': 'https://lmalloyds.com/later.pdf'}}}
        out = self.build(src, {'mnd': {}, 'jcg': {}, 'jso': []})
        for i in out.values():
            self.assertIsInstance(i['links'], list)
            self.assertLessEqual(len(i['links']), L.MAX_LINKS)
            for x in i['links']:
                self.assertEqual(L.external(x['url']), x['url'], (i['id'], x))
                self.assertNotRegex(x['url'], r'github|pages\.dev|workers\.dev|r2\.')
        self.assertEqual([x['url'] for x in out['mobilization-drills']['links']], ['https://www.scmp.com/news/a'])
        self.assertEqual([x['url'] for x in out['cables']['links']], ['https://ioda.inetintel.cc.gatech.edu/', 'https://www.cna.com.tw/x'])
        # the list first; the Black Sea circular (no East Asian area) and the one not yet seen are left out
        self.assertEqual([x['url'] for x in out['war-risk']['links']],
                         ['https://lmalloyds.com/specialist-areas/underwriting/listed-areas/', 'https://lmalloyds.com/JWLA-034.pdf'])
        self.assertEqual(out['gold']['links'][0]['url'], 'https://www.safe.gov.cn/safe/whcb/index.html')
        self.assertEqual(out['ferries-fujian']['links'][0]['label'], 'Global Fishing Watch')
        self.assertEqual(out['gnss']['links'], [])
        self.assertEqual(out['conscription']['links'], [])

    def test_daily_reports_of_the_window(self):
        src = base_src()
        src['aircraft'] = {AT - timedelta(days=i): 10 for i in range(400)}
        mnd = {AT - timedelta(days=i): f'https://www.mnd.gov.tw/en/News/PLAAct/{900 - i}' for i in range(10)}
        jcg = {AT - timedelta(days=i): 'https://www.kaiho.mlit.go.jp/mission/senkaku/data_R8_11.pdf' for i in range(10)}
        jso = [(AT - timedelta(days=2), AT - timedelta(days=1), 'https://www.mod.go.jp/js/pdf/2026/p20261129_01.pdf'),
               (AT - timedelta(days=20), AT - timedelta(days=19), 'https://www.mod.go.jp/js/pdf/2026/old.pdf'),
               (AT - timedelta(days=1), AT + timedelta(days=1), 'https://www.mod.go.jp/js/pdf/2026/later.pdf')]
        out = self.build(src, {'mnd': mnd, 'jcg': jcg, 'jso': jso})
        air = out['pla-aircraft']['links']
        self.assertEqual([x['url'] for x in air], [mnd[AT - timedelta(days=i)] for i in range(3)] + [ew.PLA_TRACKER])
        self.assertEqual(air[0]['at'], AT.isoformat())
        self.assertEqual(out['pla-crossings']['links'][0]['url'], ew.PLA_TRACKER)
        self.assertEqual([x['url'] for x in out['senkaku']['links']], ['https://www.kaiho.mlit.go.jp/mission/senkaku/data_R8_11.pdf'])
        self.assertEqual(out['senkaku']['links'][0]['label'], '海上保安庁の公表資料（2026年11月）')
        self.assertEqual([x['url'] for x in out['jso-transits']['links']], ['https://www.mod.go.jp/js/pdf/2026/p20261129_01.pdf'])

    def test_without_daily_reports_the_list_page_and_tracker(self):
        out = self.build(base_src(), {'mnd': {}, 'jcg': {}, 'jso': []})
        self.assertEqual([x['url'] for x in out['pla-navy']['links']], [ew.MND_LIST, ew.PLA_TRACKER])

    def test_exercise_links_come_from_the_event_that_scored(self):
        ms = 1795000000000   # 2026-11-18
        events = [{'countries': ['中国'], 'region': 'taiwan', 'start': '2026-11-29', 'end': '2026-11-30', 'confidence': '高',
                   'firstReported': ms, 'titleJa': 'A',
                   'sources': [{'url': 'https://www.mod.go.jp/js/a.pdf', 'sourceName': '統合幕僚監部'},
                               {'url': 'https://observatory-watch.pages.dev/x', 'sourceName': 'site'}]},
                  {'countries': ['中国'], 'region': 'taiwan', 'start': '2026-11-29', 'end': '2026-11-30', 'confidence': '中',
                   'firstReported': ms, 'titleJa': 'B', 'sources': [{'url': 'https://e.example/b', 'sourceName': 'B'}]}]
        out = self.build(base_src(), {'mnd': {}, 'jcg': {}, 'jso': []}, events=events)
        self.assertEqual(out['exercises']['score'], 2)
        self.assertEqual(out['exercises']['links'], [{'label': '統合幕僚監部', 'url': 'https://www.mod.go.jp/js/a.pdf'}])
        named = [{'id': 'x', 'name': 'X', 'start': '2026-11-29', 'end': '2026-11-30',
                  'sources': ['https://www.pressurepoints.aspi.org.au/a']}]
        out = self.build(base_src(), {'mnd': {}, 'jcg': {}, 'jso': []}, named=named, events=events)
        self.assertEqual(out['exercises']['links'], [{'label': 'ASPI', 'url': 'https://www.pressurepoints.aspi.org.au/a'}])

    def test_rhetoric_lists_the_matching_headlines(self):
        src = base_src()
        days = {(AT - timedelta(days=i)).isoformat(): [
            {'title': '坚决反制台独', 'url': f'https://paper.people.com.cn/rmrb/pc/content/{i}.html'},
            {'title': '经济', 'url': f'https://paper.people.com.cn/rmrb/pc/content/e{i}.html'}] for i in range(400)}
        src['ew2']['rmrb'] = {'days': days, 'url': 'https://paper.people.com.cn/'}
        src['rmrb_daily'] = {date.fromisoformat(k): 1 for k in days}
        out = self.build(src, {'mnd': {}, 'jcg': {}, 'jso': []})
        urls = [x['url'] for x in out['rhetoric']['links']]
        self.assertNotIn('https://paper.people.com.cn/rmrb/pc/content/e0.html', urls)
        self.assertEqual(urls, [f'https://paper.people.com.cn/rmrb/pc/content/{i}.html' for i in range(5)])

    def test_real_data_links_are_outside_publishers(self):
        series, named, events = ew.load_inputs()
        inds = ew.add_links(ew.build_indicators(series, named, events, date(2026, 10, 29), with_series=False),
                            series, ew.load_link_refs(), named, events, date(2026, 10, 29))
        self.assertTrue(any(i['links'] for i in inds))
        for i in inds:
            for x in i['links']:
                self.assertEqual(L.external(x['url']), x['url'])


class HostileTest(unittest.TestCase):
    def test_broad_words_need_a_taiwan_or_military_context(self):
        yes = ['坚定守护共同家园，推进祖国统一大业', '中方有关联合演训是捍卫国家主权、维护国家统一的正当必要行动', '为两岸关系和平发展、实现祖国完全统一而努力',
               '深入推进新时代备战打仗工作', '全面加强练兵备战 提高空降作战能力', '个别国家要停止向“台独”分裂势力发出错误信号（钟声）',
               '《反分裂国家法》实施20周年座谈会在京举行', '外交部谈反制日本国会众议员古屋圭司', '坚决惩戒赖清德 全力捍卫台海和平']
        no = ['推动依法治国和依规治党有机统一（权威访谈·学习贯彻党的二十届五中全会精神）', '纵深推进全国统一大市场建设', '发挥统一战线优势作用',
              '坚持改革和法治相统一', '习近平会见俄罗斯统一俄罗斯党主席梅德韦杰夫', '对代表法修正草案进行统一审议',
              '坚决打赢反腐败斗争攻坚战持久战', '扎实推进禁毒斗争', '深化扫黑除恶专项斗争第一轮集中收网', '发扬斗争精神 敢于担当作为',
              '扎实推进洛杉矶奥运会备战工作', '法治亮剑，严惩网络暴力（今日谈）', '巴勒斯坦各派在京签署《关于结束分裂加强巴勒斯坦民族团结的北京宣言》', '', None]
        self.assertEqual([t for t in yes if not ew.hostile(t)], [])
        self.assertEqual([t for t in no if ew.hostile(t)], [])


if __name__ == '__main__':
    unittest.main()
