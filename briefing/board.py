"""要点の表（rows）と動きの指定（map.anim の count・over・line・zone・cue）：再生画面が読み上げに合わせて出すもの。

台本を書く側が選び、ここで確かめる。通らない行だけを捨て、出来事は落とさない（表が欠けても、読み上げと字幕は変わらない）。
行の形：{"k": "中間線越え", "v": "11", "unit": "機", "cue": "11機", "hot": true}
  k 項目の名前（10 字以内）／v 値（22 字以内）／unit 数の単位（v が数だけのとき、大きく出す）／
  cue 読み上げの文に出る語（この語が読まれる時に行が出る）／hot 色で強める（1 件に 1 行まで）
ふだんの数：{"base": "tw-aircraft"}。値は台本に書かず、ここで公開データから数える。
"""
import csv
import datetime
import os
import re
import statistics

from . import script as T

ROWS_MAX = 5
KEY_MAX, VALUE_MAX = 10, 22
UNITS = r'(?:機|隻|人|名|発|両|基|門|回|件|日間|か国|km|キロ|％)'
UNIT = re.compile(UNITS)
NUMBER = r'(?<![\d.,万億])\d[\d,]*(?:\.\d+)?(?:億(?:\d+万)?|万)?'   # 250万・2億5000万 はひとまとまりの数
PAIR = re.compile('(' + NUMBER + r')\s*(' + UNITS + ')')   # 数と単位の組（14機の中の「4機」は組でない）
KANJI_COUNT = re.compile(r'[〇一二三四五六七八九十百千]+\s*' + UNITS)
NAME = re.compile(r'[ァ-ヶー]{3,}|[A-Za-z][A-Za-z0-9\-]{1,}')
LINES = ('tw-median',)     # 画面が座標を持つ線：台湾海峡の中間線（台湾国防部の公表、2019-07-30）
ZONES = ('tw-adiz',)       # 画面が座標を持つ区域：台湾の防空識別圏
COUNT_MAX = 60
BASE_DAYS = 30
BASE_FRESH_DAYS = 4        # 集計の最後の日がこれより古ければ、ふだんの数を出さない
PLA_DAILY = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'docs', 'data', 'pla-tracker', 'daily.csv')


def base_tw_aircraft(today, path=PLA_DAILY):
    """台湾周辺の中国軍機の、直近 30 日の 1 日あたりの中央値。{'k','v','unit','note','url'}、出せなければ None。"""
    try:
        with open(path, encoding='utf-8') as f:
            rows = [(datetime.date.fromisoformat(r['date']), int(r['aircraft_total'])) for r in csv.DictReader(f) if (r.get('aircraft_total') or '').isdigit()]
    except (OSError, ValueError, KeyError):
        return None
    rows = [r for r in rows if r[0] <= today]
    if not rows or (today - max(d for d, _ in rows)).days > BASE_FRESH_DAYS:
        return None
    start = max(d for d, _ in rows) - datetime.timedelta(days=BASE_DAYS - 1)
    vals = [n for d, n in rows if d >= start]
    if len(vals) < BASE_DAYS * 0.8:
        return None
    m = statistics.median(vals)
    return {'k': 'ふだん', 'v': f'1日 {m:g}機（30日の中央値）', 'note': 'ふだんの機数：PLA Activity Tracker（Adam Pan、CC BY 4.0）から計算',
            'url': 'https://pla-tracker.skyfaring.net/'}


BASES = {'tw-aircraft': base_tw_aircraft}


def pairs_in(text):
    return {(n.replace(',', ''), u) for n, u in PAIR.findall(T.fold(text))}


def check_row(row, script, src_text):
    """1 行の確かめ。(使う行, None) か (None, 理由)。数は読み上げの文にあるものだけ、名前は文か元の記事にあるものだけ。"""
    if not isinstance(row, dict):
        return None, '形が違う'
    k, v, unit, cue = (row.get(x).strip() if isinstance(row.get(x), str) else '' for x in ('k', 'v', 'unit', 'cue'))
    if not 1 <= len(k) <= KEY_MAX or not 1 <= len(v) <= VALUE_MAX:
        return None, f'項目は {KEY_MAX} 字、値は {VALUE_MAX} 字まで'
    body = ''.join(ln['text'] for ln in script['lines'])
    if not cue or not any(cue in ln['text'] for ln in script['lines']):
        return None, 'cue が読み上げの 1 つの文の中に無い'
    text = k + v + unit
    if T.BAD_CHARS.search(text) or T.RELATIVE.search(T.fold(text)) or any(w in text for w in T.BANNED):
        return None, '使えない語・記号がある'
    if any(w in re.sub(r'「[^」]*」', '', text) for w in T.QUOTED_ONLY):
        return None, '当事者の呼び方が「」の外にある'
    # 機種・兵器の名前の数（J-16、FP-7）は、下の名前の確かめで見る
    whole = lambda s: {n.replace(',', '') for n in re.findall(NUMBER, re.sub(r'[A-Za-z][A-Za-z0-9\-]*', ' ', T.fold(s)))}   # noqa: E731
    extra = whole(text) - whole(body)
    if extra:
        return None, '読み上げの文に無い数がある（' + '・'.join(sorted(extra)) + '）'
    if unit and not (UNIT.fullmatch(unit) and re.fullmatch(NUMBER, T.fold(v))):
        return None, '数か単位の形が違う'
    if KANJI_COUNT.search(k + v):
        return None, '数は漢数字でなくアラビア数字で書く'
    if not pairs_in(k + ' ' + v + unit) <= pairs_in(body):
        return None, '数と単位の組が読み上げの文に無い'
    seen = (script['headline'] + body + src_text).lower()
    alien = [w for w in NAME.findall(v) if w.lower() not in seen]
    if alien:
        return None, '文にも記事にも無い名前がある（' + '・'.join(alien) + '）'
    out = {'k': k, 'v': v, 'cue': cue}
    if unit:
        out['unit'] = unit
    if row.get('hot') is True:
        out['hot'] = True
    return out, None


def rows_of(ev, script, articles, today, path=PLA_DAILY):
    """台本の rows → (使う行, 捨てた理由)。"""
    src = ' '.join(f"{a.get('title', '')} {a.get('titleJa', '')} {a.get('summary', '')}" for a in articles)
    out, why, hot = [], [], False
    given = ev.get('rows') if isinstance(ev, dict) else None
    for row in (given if isinstance(given, list) else [])[:12]:
        if isinstance(row, dict) and isinstance(row.get('base'), str):
            fn = BASES.get(row['base'])
            got = fn(today, path) if fn else None
            if got and not any('note' in r for r in out):
                after = out[-1].get('cue') if out else None
                out.append(dict(got, **({'cue': after} if after else {})))
            else:
                why.append(f'ふだんの数（{row["base"]}）を出せない')
            continue
        got, reason = check_row(row, script, src)
        if not got:
            why.append(f'{(row.get("k") if isinstance(row, dict) else "") or "行"}：{reason}')
            continue
        if got.get('hot') and hot:
            got.pop('hot')
        hot = hot or bool(got.get('hot'))
        out.append(got)
    if len(out) > ROWS_MAX:
        why.append(f'{ROWS_MAX} 行を超えたぶん')
    return out[:ROWS_MAX], why


def anim_extra(ev, script):
    """map.anim に足した指定のうち使えるもの。機影・隻の数は、読み上げの文に「機・隻」と一緒に出る数だけ。"""
    m = ev.get('map') if isinstance(ev, dict) else None
    a = m.get('anim') if isinstance(m, dict) else None
    if not isinstance(a, dict):
        return {}, []
    body = ''.join(ln['text'] for ln in script['lines'])
    kind = {'aircraft': '機', 'ship': '隻'}.get(a.get('kind') if isinstance(a.get('kind'), str) else '')   # 機影の数は「機」、艦艇の数は「隻」と読まれた数だけ
    said = {int(n) for n, u in pairs_in(body) if u == kind and n.isdigit()}
    out, why = {}, []
    whole = lambda v: isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= COUNT_MAX
    for k in ('count', 'over'):
        if k in a:
            if whole(a[k]) and a[k] in said:
                out[k] = a[k]
            else:
                why.append(f'anim.{k}：読み上げの文に無い数')
    if 'over' in out and out['over'] > out.get('count', 0):
        out.pop('over')
        why.append('anim.over が count より多い')
    for k, known in (('line', LINES), ('zone', ZONES)):
        if k in a:
            if a[k] in known:
                out[k] = a[k]
            else:
                why.append(f'anim.{k}：表に無い')
    if 'by' in a:
        named = [c.upper() for c in m.get('countries') or [] if isinstance(c, str)] if isinstance(m.get('countries'), list) else []
        if isinstance(a['by'], str) and re.fullmatch(r'[A-Za-z]{2}', a['by']) and a['by'].upper() in named:
            out['by'] = a['by'].upper()
        else:
            why.append('anim.by は map.countries に書いた国だけ')
    elif isinstance(a.get('kind'), str) and a['kind'] in ('aircraft', 'ship', 'missile', 'launch'):
        why.append('anim.by（動いた側の国）が無いので、中立の色になる')
    if 'cue' in a:
        if isinstance(a['cue'], str) and a['cue'].strip() and any(a['cue'].strip() in ln['text'] for ln in script['lines']):
            out['cue'] = a['cue'].strip()
        else:
            why.append('anim.cue が読み上げの文に無い')
    return out, why


def time_of(cue, lines, end, gap=0.30):
    """cue が読まれる秒：文の中の位置を、文の長さで割って当てる。lines は [{'start','text'}]。"""
    if not cue:
        return lines[0]['start']
    for i, ln in enumerate(lines):
        at = ln['text'].find(cue)
        if at >= 0:
            stop = lines[i + 1]['start'] - gap if i + 1 < len(lines) else end
            return round(ln['start'] + max(0.0, stop - ln['start']) * at / len(ln['text']), 2)
    return lines[0]['start']


def for_screen(rows, lines, end):
    """公開の json の rows：cue を秒（at）に替える。"""
    return [dict({k: v for k, v in r.items() if k != 'cue'}, at=time_of(r.get('cue'), lines, end)) for r in rows]
