"""Probe only (probe/translate-eval): translates translate/eval/set.json with one model and one style, and writes
the translations and the timing to --out. Styles:
  json-v1   the production prompt and batch (translate.headlines.SYSTEM, BATCH)
  json-v2   the revised prompt (SYSTEM_V2 below), same batch and JSON schema
  tgemma    TranslateGemma's own prompt, one headline per request (/completion)
  mymemory  MyMemory's public API with langpair en|ja (what visitors' devices use), skipping headlines with kanji/kana
"""
import argparse, json, sys, time, urllib.parse, urllib.request

from translate import headlines as H

SYSTEM_V2 = (
    'あなたは日本の通信社で外信を担当する翻訳記者です。英語・中国語（繁体字・簡体字）・韓国語・ロシア語のニュース見出しを、'
    '日本の新聞・通信社の見出しとして自然な日本語に訳します。\n'
    '守ること：\n'
    '- 意味を正確に。誰が誰に何をしたか（主語と目的語）を取り違えない。原文にない情報を足さない。艦名・人名・数字・日付を落とさない。\n'
    '- 日本の報道の文体にする。直訳調（〜と恐れられる、〜を確認した、ライブ）を避け、「17人死亡か」「〜と国防省」「〜＝FT報道」のように書く。'
    '発言者や出典（"..., says X"、"— X"）は文末に置く。\n'
    '- 固有名詞は日本の報道の慣用表記にする。知らない名前はカタカナで推測せず、原文のつづりのまま残す。'
    '例：Houthis→フーシ派、NATO→NATO、Hegseth→ヘグセス、Pentagon→米国防総省、PLA→人民解放軍、PLAN→中国海軍、'
    'Coast Guard（中国）→海警、Eastern Theater Command→東部戦区、hypersonic→極超音速、Quad→クアッド、Squad（日米豪比）→スクワッド。\n'
    '- 中国語の見出しは、日本の字体（国・湾・対・戦・両・会・発）で書き、中国語の言い回しを残さない。'
    '川普・特朗普→トランプ、普丁→プーチン、輝達→エヌビディア、黃仁勳→黄仁勲、國防部（台湾）→国防部、共軍→中国軍、'
    '[兩岸]→［両岸］、[國際]→［国際］。\n'
    '- 韓国語の見出しは、ハングルを一字も残さず訳す。人名は漢字が分かれば漢字、分からなければカタカナ。'
    '與→与党、野→野党、국힘→国民の力、민주당→共に民主党、주한미군→在韓米軍、탄핵→弾劾、[속보]→［速報］、[쇼츠]→［ショート動画］、(종합)→（総合）。\n'
    '- 略語（HIMARS、F-35、APEC など）はそのまま。説明や注記は付けず、訳だけを返す。'
)

TG_LANG = {'en': ('English', 'en'), 'zh': ('Chinese', 'zh'), 'ko': ('Korean', 'ko'), 'ru': ('Russian', 'ru')}


def tgemma(server, title, lang):
    name, code = TG_LANG[lang]
    prompt = (f'You are a professional {name} ({code}) to Japanese (ja) translator. Your goal is to accurately convey the '
              f'meaning and nuances of the original {name} text while adhering to Japanese grammar, vocabulary, and cultural '
              f'sensitivities.\nProduce only the Japanese translation, without any additional explanations or commentary. '
              f'Please translate the following {name} text into Japanese:\n\n\n{title}')
    body = {'prompt': f'<start_of_turn>user\n{prompt}<end_of_turn>\n<start_of_turn>model\n', 'n_predict': 200,
            'temperature': 0.1, 'stop': ['<end_of_turn>'], 'cache_prompt': True}
    req = urllib.request.Request(server + '/completion', data=json.dumps(body).encode('utf-8'),
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.loads(r.read().decode('utf-8'))['content'].strip()


def mymemory(title):
    if H.JAPANESE.search(title) or len(title) > 450:
        return None
    url = 'https://api.mymemory.translated.net/get?' + urllib.parse.urlencode({'q': title, 'langpair': 'en|ja'})
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'observatory-data probe'}), timeout=30) as r:
        j = json.loads(r.read().decode('utf-8'))
    return (j.get('responseData') or {}).get('translatedText')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--style', required=True)
    ap.add_argument('--label', required=True)
    ap.add_argument('--server', default='http://127.0.0.1:8080')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    items = json.load(open('translate/eval/set.json', encoding='utf-8'))
    out, started = [], time.time()
    if a.style.startswith('json'):
        if a.style == 'json-v2':
            H.SYSTEM = SYSTEM_V2
        for i in range(0, len(items), H.BATCH):
            chunk = items[i:i + H.BATCH]
            t0 = time.time()
            try:
                ja = H.translate_batch(a.server, [H.plain(x['title']) for x in chunk])
            except Exception as e:
                print(f'batch failed: {e}', file=sys.stderr)
                ja = None
            ja = ja or [None] * len(chunk)
            for x, t in zip(chunk, ja):
                out.append({'n': x['n'], 'ja': t})
            print(f'batch {i // H.BATCH + 1}: {time.time() - t0:.0f} s', flush=True)
    else:
        for x in items:
            t0 = time.time()
            try:
                t = tgemma(a.server, H.plain(x['title']), x['lang']) if a.style == 'tgemma' else mymemory(x['title'])
            except Exception as e:
                print(f'{x["n"]} failed: {e}', file=sys.stderr)
                t = None
            out.append({'n': x['n'], 'ja': t})
            print(f'{x["n"]}: {time.time() - t0:.0f} s', flush=True)
            if a.style == 'mymemory':
                time.sleep(1)
    res = {'label': a.label, 'style': a.style, 'seconds': round(time.time() - started), 'items': out}
    with open(a.out, 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(f'::notice title={a.label}::{len([o for o in out if o["ja"]])}/{len(out)} translated in {res["seconds"]} s')


if __name__ == '__main__':
    main()
