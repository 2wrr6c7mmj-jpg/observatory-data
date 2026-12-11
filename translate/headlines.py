"""Translates the Observatory site's untranslated headlines into Japanese.

Runs on GitHub Actions with an open model served by llama.cpp (llama-server,
OpenAI-compatible API on localhost), so there is no key, account or quota.

Reads   https://observatory-watch.pages.dev/api/maintenance/translations with --push (the headlines the site
        holds without Japanese, right after a collection; needs the upkeep token), else /api/feeds
Keeps   docs/data/translations/cache.json        (every translation made, pruned after 30 days unseen)
Writes  docs/data/translations/headlines-ja.json (only the titles the site still lacks; the site's
        background upkeep takes them from GitHub Pages)
Sends   with --push, the translations straight to the site (POST /api/maintenance/translations), so a headline
        is shown in Japanese minutes after it was collected; GitHub Pages stays the fallback

Translations are tidied into Japanese forms (traditional and simplified characters, 川普・特朗普, Korean tags);
one that still has hangul or a character Japanese text does not use is not kept.

An answer from the feed without a non-empty list of records, or a run in which
every batch failed, writes nothing (the published files stay as they are) and
exits non-zero (a translation dropped one by one is not a failure). The model numbers each translation after its headline; a
translation whose number is missing, repeated or out of range, or that carries a
number found only in another headline of the batch, is not used.
"""
import argparse, hashlib, json, os, re, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request

SITE = os.environ.get('SITE', 'https://observatory-watch.pages.dev')
FEED = SITE + '/api/feeds'
PUSH_PATH = '/api/maintenance/translations'
PUSH_MAX = 400
# The token goes to this host only (SITE can be changed for a test, the token cannot follow it elsewhere).
TOKEN_HOST = 'observatory-watch.pages.dev'
# A headline whose translation the checks refused is tried again after these waits, then left for KEEP_DAYS (it
# leaves the site after 24 hours): one that keeps failing must not take the head of every round.
RETRY_AFTER = (3600 * 1000, 6 * 3600 * 1000)
OUT_DIR = 'docs/data/translations'
SKIP_SOURCES = {'nhk', 'mofa', 'mod'}
KANA = re.compile(r'[ぁ-んァ-ヶ]')
JAPANESE = re.compile(r'[ぁ-んァ-ヶ一-龠]')
PUBLISH_MAX = 600
KEEP_DAYS = 30
BATCH = 12

SYSTEM = (
    'あなたは日本の通信社で外信を担当する翻訳記者です。英語・中国語（繁体字・簡体字）・韓国語・ロシア語のニュース見出しを、'
    '日本の新聞・通信社の見出しとして自然な日本語に訳します。\n'
    '守ること：\n'
    '- 意味を正確に。誰が誰に何をしたか（主語と目的語）を取り違えない。原文にない情報を足さない。艦名・人名・数字・日付を落とさない。\n'
    '- 日本の報道の文体にする。直訳調（〜と恐れられる、〜を確認した、ライブ）を避け、「17人死亡か」「〜と国防省」「〜＝FT報道」のように書く。'
    '発言者や出典（"..., says X"、"— X"）は文末に置く。\n'
    '- 固有名詞は日本の報道の慣用表記にする。知らない名前はカタカナで推測せず、原文のつづりのまま残す。'
    '例：Houthis→フーシ派、NATO→NATO、Hegseth→ヘグセス、Pentagon→米国防総省、PLA→人民解放軍、PLAN→中国海軍、'
    'Coast Guard（中国）→海警、Eastern Theater Command→東部戦区、hypersonic→極超音速、Quad→クアッド、Squad（日米豪比）→スクワッド、'
    'Kyiv→キーウ、Kharkiv→ハルキウ、DPRK→北朝鮮。部隊名・階級は日本の軍事報道の定訳（Carrier Strike Group→空母打撃群、Sgt.→軍曹）。\n'
    '- 中国語の見出しは、日本の字体（国・湾・対・戦・両・会・発）で書き、中国語の言い回し（飛弾、航展、峰会、北韓、南韓、日方）を残さない。'
    '川普・特朗普→トランプ、普丁→プーチン、輝達→エヌビディア、黃仁勳→黄仁勲、國防部（台湾）→国防部、外交部（台湾）→外交部、共軍→中国軍。'
    '台湾の見出しの「萬」「元」の金額は台湾ドルで、円にしない。\n'
    '- 韓国語の見出しは、ハングルを一字も残さず訳す。人名は「語の訳」にあればその表記、無ければカタカナ（漢字を推測しない）。'
    '與→与党、野→野党、국힘→国民の力、민주당→共に民主党、주한미군→在韓米軍、탄핵→弾劾。\n'
    '- 見出しの頭の［速報］［国際］［両岸］のような角かっこの見出しラベルは訳して残す。\n'
    '- 略語（HIMARS、F-35、APEC など）はそのまま。説明や注記は付けず、訳だけを返す。\n'
    '- 「語の訳」が添えてあれば、その語はその訳を使う（括弧の中の説明は訳に入れない）。'
)

# Fixed Japanese forms of names, places and terms (translate/glossary.json). For each batch, the terms its headlines
# contain go to the model with the headlines, so a small model does not guess a place (Kherson, DPR), a country in
# Chinese (立陶宛, 帛琉) or a Korean name in the wrong kanji.
GLOSSARY_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'glossary.json')


def _term_pattern(src, not_after=''):
    if not_after:
        return re.compile('(?<![' + re.escape(not_after) + '])' + re.escape(src))
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .'’-]*", src):
        return re.compile(r'(?<![A-Za-z0-9])' + re.escape(src) + r'(?![A-Za-z0-9])', re.I)
    return re.compile(re.escape(src))


def load_glossary(path=GLOSSARY_PATH):
    """[(pattern, src, ja)], longest source first, from the glossary file ([] when it cannot be read)."""
    try:
        with open(path, encoding='utf-8') as f:
            terms = json.load(f).get('terms', [])
    except (OSError, ValueError):
        return []
    out = []
    for t in terms:
        if isinstance(t, dict) and isinstance(t.get('ja'), str):
            for src in t.get('src', []):
                if isinstance(src, str) and src.strip():
                    out.append((_term_pattern(src, t.get('not_after', '')), src, t['ja']))
    return sorted(out, key=lambda x: -len(x[1]))


GLOSSARY = load_glossary()


def glossary_hints(titles, glossary=None):
    """'src→ja' for each glossary term found in the titles, once each. A term inside a longer one that matched at the
    same place (탄핵 in 탄핵소추) is left out."""
    glossary = GLOSSARY if glossary is None else glossary
    out, seen = [], set()
    for t in titles:
        text, taken = plain(t), []
        for pattern, src, ja in glossary:
            for m in pattern.finditer(text):
                if any(a <= m.start() and m.end() <= b for a, b in taken):
                    continue
                taken.append((m.start(), m.end()))
                if (src, ja) not in seen:
                    seen.add((src, ja))
                    out.append(f'{m.group(0)}→{ja}')
                break
    return out


def key(title):
    return hashlib.sha256(title.encode('utf-8')).hexdigest()[:24]


# East Asia first: headlines from sources scoped to the region, or classed as
# military/conflict, are translated before the rest (newest first within each).
EAST_ASIA = {'CN', 'HK', 'MO', 'TW', 'JP', 'KR', 'KP', 'PH'}


def priority(r):
    if r.get('scope') in EAST_ASIA:
        return 0
    if r.get('category') in ('military', 'conflict'):
        return 1
    return 2


def pending_titles(records):
    """Titles the site still shows untranslated, East Asia and military first, newest first, without duplicates."""
    out, seen = [], set()
    for r in sorted(records, key=lambda r: (priority(r), -(r.get('publishedAt') or 0))):
        t = (r.get('title') or '').strip()
        if not t or t in seen or r.get('source') in SKIP_SOURCES:
            continue
        if r.get('titleJa') or KANA.search(t):
            continue
        seen.add(t)
        out.append(t)
    return out


# People the model puts in where the headline does not name them (聯合ニュースの「李대통령」became 文在寅大統領 in 12 of
# its headlines by 2026-12-04). A translation that names one of them (in full, or as 文大統領・文前大統領・文政権 and the
# like) is used only when the headline names the same person: in hangul, in hanja (a lone 尹・文 inside Korean text
# counts: 尹탄핵, 文 정부), in English or in Russian. 李 is left out: 李大統領 is the president the headlines mean.
KOREAN_NEXT = r'(?=[\uac00-\ud7af\s,，、·…\'"“”‘’])'
NAMED = (
    (re.compile(r'文在寅|(?<!英)文(?:前|元)?大統領|(?<!英)文政権'),
     re.compile(r'문재인|문 전|文在寅|文' + KOREAN_NEXT + r'|moon jae|мун чжэ', re.I)),
    (re.compile(r'尹錫悦|尹(?:前|元)?大統領|尹政権'),
     re.compile(r'윤석열|윤 전|尹錫悦|尹錫悅|尹锡悦|尹' + KOREAN_NEXT + r'|yoon|юн сок', re.I)),
    (re.compile(r'朴槿恵|朴(?:前|元)?大統領|朴政権'),
     re.compile(r'박근혜|朴槿惠|朴槿恵|park geun|пак кын', re.I)),
    (re.compile(r'李明博'), re.compile(r'이명박|李明博|lee myung|ли мён', re.I)),
    (re.compile(r'盧武鉉'), re.compile(r'노무현|盧武鉉|卢武铉|roh moo|но му', re.I)),
)


def plain(title):
    """The headline as the model gets it: compatibility ideographs folded to the usual ones (NFC). Yonhap writes 李 as
    U+F9E1, which the model did not read as 李. The original title stays the key that pairs a translation with its headline."""
    return unicodedata.normalize('NFC', title)


def named_ok(original, translated):
    o = plain(original)
    return all(said.search(o) for named, said in NAMED if named.search(translated))


# Chinese forms the model keeps in a Japanese headline: traditional (Taiwan, Hong Kong) and simplified (mainland)
# characters with a different Japanese form. Names that keep their old form in Japanese (澤, 廣, 邊, 齋, 龍, 聯) are left.
OLD_FORMS = str.maketrans(
    '國灣臺對會發與說經濟關來點實黨擊歐亞圖價號體學變獨參總鐵繩勳爭戰兩區應據擴舉譯驗險檢權歸驅舊鬥鬪戲傳壓圍團處聲賣讀續衞營'
    '爲樣歲從稱萬黑齊劑醫藝擔擇釋譽雙雜雞鷄顯鹽靜靑晝盡礦鑛稅竊絲綠縣聽肅脫腦臟舍莖蟲觀覺觸證讓豐賴贊讚輕轉辭遞遲鄕鄉鑄鎭閱陷'
    '隨隱霸靈顏飮餘驛髮麥黃齒龜恆惡戀拂拔搖攝數斷曉條榮樂歡殘氣沒淺渴溫滯滿潛燈燒爐狀狹獵獻疊盜眞碎祕禮穩竝粹絕緣縱繪繼藏虛裝'
    '覽豫踐辨瓣辯辦鄰醉釀錢鍊頰飜髓齡德惠敎晚曆歷殼溪硏舖鋪寶寫將專屬嶽帶廢廳彈徑攜樓樞櫻污淚淨澀濕濱犧獎產畫當稻穗窗纖膽藥錄'
    '隸蔣豬貓醬僞兒內劍勞卽卷單嚴囑圓壞壯壽奧奬孃寢寬尙巢彥徵戶拜搜擧收敍毆涉牀瑤畵癡眾竈莊螢襃郞醱閒军东车长发对舰战击导弹关'
    '际务华员动实报讯说话习总统领应时间议经济产业开问题现进选举权历处边远运观视亚马乌韩两卫门为买卖头飞鱼鸟龙罗赖维纳约级组织'
    '结给络绝继续线练终纪红纽绍缅闻阵陆队阶险隐难雾风页顶项顺须预频额馆驱验鲜齐书亲众优伤传侦俭债储兑兰兴农净减凤划则刚创删刘'
    '剂剧劝办劳势勋协单卢压县变吨启呜响哑图围圆圣场块坚坛垒埘执扩扫扬护拟拥择挤挥损换摄敌显杀杂杨极构枪柜标树样桥检汇汉汤沟泽'
    '洁测浏浓涂润涨满滨灭灵灾炼热爱爷牺猎环珑电畅疗疯盐监盘码础确种积稳穷竞笔签简类纠纤获营萧药虽补规览觉计认讨让训记讲许论设'
    '访证评识诉词译试诗诚询该详语误请诸读课谁调谈谋谍谓谢谣谨谱负贡财责贤败货质贩贪贫购贯贴贵贷贸费贺资赏赔赛赞赵跃轨轮软轰轻'
    '载输辆辖辩达迁过迈还连迟适递逻遗邮邻郑酱释钟钢钱铁银铸链销锁锋错键镇镜闭闯闲闸阅阔阳阴陈韦顾颁颜飘饭饮驻骂骗骚鸡',
    '国湾台対会発与説経済関来点実党撃欧亜図価号体学変独参総鉄縄勲争戦両区応拠拡挙訳験険検権帰駆旧闘闘戯伝圧囲団処声売読続衛営'
    '為様歳従称万黒斉剤医芸担択釈誉双雑鶏鶏顕塩静青昼尽鉱鉱税窃糸緑県聴粛脱脳臓舎茎虫観覚触証譲豊頼賛賛軽転辞逓遅郷郷鋳鎮閲陥'
    '随隠覇霊顔飲余駅髪麦黄歯亀恒悪恋払抜揺摂数断暁条栄楽歓残気没浅渇温滞満潜灯焼炉状狭猟献畳盗真砕秘礼穏並粋絶縁縦絵継蔵虚装'
    '覧予践弁弁弁弁隣酔醸銭錬頬翻髄齢徳恵教晩暦歴殻渓研舗舗宝写将専属岳帯廃庁弾径携楼枢桜汚涙浄渋湿浜犠奨産画当稲穂窓繊胆薬録'
    '隷蒋猪猫醤偽児内剣労即巻単厳嘱円壊壮寿奥奨嬢寝寛尚巣彦徴戸拝捜挙収叙殴渉床瑶画痴衆竃荘蛍褒郎醗閑軍東車長発対艦戦撃導弾関'
    '際務華員動実報訊説話習総統領応時間議経済産業開問題現進選挙権歴処辺遠運観視亜馬烏韓両衛門為買売頭飛魚鳥竜羅頼維納約級組織'
    '結給絡絶継続線練終紀紅紐紹緬聞陣陸隊階険隠難霧風頁頂項順須預頻額館駆験鮮斉書親衆優傷伝偵倹債儲兌蘭興農浄減鳳劃則剛創削劉'
    '剤劇勧弁労勢勲協単盧圧県変噸啓嗚響唖図囲円聖場塊堅壇塁塒執拡掃揚護擬擁択擠揮損換摂敵顕殺雑楊極構槍櫃標樹様橋検匯漢湯溝沢'
    '潔測瀏濃塗潤漲満浜滅霊災錬熱愛爺犠猟環瓏電暢療瘋塩監盤碼礎確種積穏窮競筆籤簡類糾繊獲営蕭薬雖補規覧覚計認討譲訓記講許論設'
    '訪証評識訴詞訳試詩誠詢該詳語誤請諸読課誰調談謀諜謂謝謡謹譜負貢財責賢敗貨質販貪貧購貫貼貴貸貿費賀資賞賠賽賛趙躍軌輪軟轟軽'
    '載輸輛轄弁達遷過邁還連遅適逓邏遺郵隣鄭醤釈鐘鋼銭鉄銀鋳鎖銷鎖鋒錯鍵鎮鏡閉闖閑閘閲闊陽陰陳韋顧頒顔飄飯飲駐罵騙騒鶏')

OLD_FORMS.update(str.maketrans('峽挾俠吳查步每园涉揭佔汙麵', '峡挟侠呉査歩毎園渉掲占汚麺'))

# Names and tags the model keeps from the original. 川普 and 特朗普 are Trump in Taiwan and the mainland.
TERMS = (
    (re.compile(r'川普|特朗普|特郎普'), 'トランプ'), (re.compile(r'普丁|普京'), 'プーチン'), (re.compile(r'泽连斯基'), 'ゼレンスキー'),
    (re.compile(r'[\[［]속보[\]］]'), '［速報］'), (re.compile(r'[\[［]단독[\]］]'), '［独自］'), (re.compile(r'[\[［]쇼츠[\]］]'), '［ショート動画］'),
    (re.compile(r'[(（]종합[)）]'), '（総合）'), (re.compile(r'[(（]2보[)）]'), '（第2報）'), (re.compile(r'[(（]3보[)）]'), '（第3報）'),
    (re.compile(r'\[(兩岸|两岸)\]'), '［両岸］'), (re.compile(r'\[(國際|国际)\]'), '［国際］'), (re.compile(r'\[(政治)\]'), '［政治］'),
)
def _encodes(c, codec):
    try:
        c.encode(codec)
        return True
    except UnicodeEncodeError:
        return False


# Kanji outside cp932 that Japanese news writes in names and words (place and personal names: 漳州, 莆田, 洱海, 龔明鑫,
# 大埕湾, 林郁婷, 閩南, 頭份, 佀, 鑫, 跆拳道, 深圳; Korean names: 旼, 玹; Taiwanese: 瑋; the 2010 forms 塡 噓 剝; 鷗).
# A list of what is allowed, not of what is refused: JIS X 0213 as a whole has thousands of Chinese-only characters
# (你, 嗎, 呢, 宁, 帮).
NAME_KANJI = set('漳莆洱龔鑫埕婷閩份佀跆旼玹瑋塡噓剝鷗圳崐萁')


def japanese_kanji(c):
    return c in NAME_KANJI or _encodes(c, 'cp932')


HANGUL = re.compile(r'[\u1100-\u11ff\u3130-\u318f\uac00-\ud7af]')
HAN = re.compile(r'[\u3400-\u9fff\uf900-\ufaff]')


# A label at the head of a headline ([속보], [國際], [Shorts]): the model sometimes drops it, so it is put back from the
# original, in Japanese. Labels not listed here are left to the model.
LABELS = (
    (re.compile(r'^\s*[\[［](속보|速報)[\]］]'), '［速報］'), (re.compile(r'^\s*[\[［](단독|獨家|独家)[\]］]'), '［独自］'),
    (re.compile(r'^\s*[\[［](쇼츠|Shorts)[\]］]', re.I), '［ショート動画］'), (re.compile(r'^\s*[\[［](兩岸|两岸)[\]］]'), '［両岸］'),
    (re.compile(r'^\s*[\[［](國際|国际)[\]］]'), '［国際］'), (re.compile(r'^\s*[\[［](政治)[\]］]'), '［政治］'),
    (re.compile(r'^\s*[\[［](영상)[\]］]'), '［映像］'), (re.compile(r'^\s*[\[［](북한단신)[\]］]'), '［北朝鮮短信］'),
    (re.compile(r'^\s*[\[［](게시판)[\]］]'), '［掲示板］'),
)
HEAD_LABEL = re.compile(r'^\s*[\[［【〔]([^\[\]［］【】〔〕]{1,10})[\]］】〕]\s*')
# Any label at the head of an original, also a long one ([Vantage Point], [2026 in review]).
ANY_LABEL = re.compile(r'^\s*[\[［【〔][^\[\]［］【】〔〕]{1,40}[\]］】〕]')


def head_labels(text):
    """The number of [x] labels at the head of a headline, in any brackets."""
    n, rest = 0, text
    while (m := HEAD_LABEL.match(rest)):
        n, rest = n + 1, rest[m.end():]
    return n


def labelled(original, translated):
    """The translation with the original's head label: a known label in its Japanese form, put back when the model
    dropped it, and written once when the model wrote it in its own words or brackets (【国際】, [独占], [ショツ],
    国際：). The model's first label is taken as its translation of the original's first label when it is the same
    label, or when it wrote as many labels as the original has (a label in its own words); with fewer, it dropped one.
    Another label at the head goes into full-width brackets, and a label is taken off when the original has none."""
    t = translated.strip()
    for pattern, ja in LABELS:
        m = pattern.search(original)
        if m:
            head = HEAD_LABEL.match(t)
            if head and (head.group(1) in (ja[1:-1], m.group(1)) or head_labels(t) >= head_labels(original)):
                t = t[head.end():]
            t = re.sub('^' + re.escape(ja[1:-1]) + r'\s*[：:]\s*', '', t)
            return ja + HEAD_LABEL.sub(lambda h: '［' + h.group(1) + '］', t, count=1)
    if not ANY_LABEL.match(original):  # a label the headline does not have ([政治] made up from a Taiwanese source)
        while (h := HEAD_LABEL.match(t)):
            t = t[h.end():]
        return t
    return HEAD_LABEL.sub(lambda h: '［' + h.group(1) + '］', t, count=1)


# Yonhap's update marks at the end of a headline: (종합) → （総合）, (종합2보) → （総合第2報）, (2보) → （第2報）. Models
# wrote （合同3報） and （統合） for them; the mark is taken from the original.
UPDATE_MARK = re.compile(r'[(（](종합)?\s*(\d+)?(보)?[)）]\s*$')
JA_MARK_AT_END = re.compile(r'\s*[(（\[［](?:総合|合同|統合)?\s*(?:第?\d+報)?[)）\]］][。.]?\s*$|\s*[(（]종합\s*\d*보?[)）]\s*$')


def update_mark(original, translated):
    m = UPDATE_MARK.search(original)
    if not m or not (m.group(1) or (m.group(2) and m.group(3))):
        return translated
    mark = '（' + ('総合' if m.group(1) else '') + (f'第{m.group(2)}報' if m.group(2) and m.group(3) else '') + '）'
    return JA_MARK_AT_END.sub('', translated) + mark


def tidy(translated):
    """A translation in Japanese forms: Chinese character forms and the names and tags above replaced."""
    t = unicodedata.normalize('NFC', translated.strip())
    for pattern, ja in TERMS:
        t = pattern.sub(ja, t)
    return t.translate(OLD_FORMS)


# Scripts a Japanese headline never has (Gemma wrote "गारंटर" for guarantors in a test translation; also Cyrillic, Hebrew,
# Arabic, Thai).
OTHER_SCRIPTS = re.compile(r'[\u0400-\u04ff\u0530-\u06ff\u0900-\u0dff\u0e00-\u0e7f\u10a0-\u10ff\ufb50-\ufdff\ufe70-\ufeff]')


def foreign(text):
    """True when a translation still has hangul or another script, or a kanji that Japanese text does not use."""
    return (bool(HANGUL.search(text)) or bool(OTHER_SCRIPTS.search(text))
            or not all(japanese_kanji(c) for c in HAN.findall(text)))


LATIN = re.compile(r'[A-Za-z]')
NOT_CHINESE = re.compile(r'[\u0400-\u04ff\u1100-\u11ff\u3130-\u318f\uac00-\ud7af]')


def chinese(original):
    """A headline in Chinese: more kanji than Latin letters (DeepSeek, AI and LIVE appear in Chinese headlines), no
    Cyrillic or hangul. Its translation needs kana: one in kanji alone is, in practice, the Chinese headline copied
    with a few characters changed."""
    return (len(HAN.findall(original)) > len(LATIN.findall(original))) and not NOT_CHINESE.search(original)


# Words a translation may use only when the headline says the same: the model wrote 北朝鮮 for DPR (the Donetsk
# "republic") and 円 for a Taiwanese 50萬 (New Taiwan dollars).
SAID_ONLY = (
    # A lone 北 is North Korea in Korean headlines only (北, 北외무성); in Chinese it is 北約, 台北, 北京.
    (re.compile(r'北朝鮮'), re.compile(r'north korea|dprk|pyongyang|\bN\.? ?Korea|kim jong|北韓|北朝鮮|朝鮮|북|평양|кндр|северн\w* коре'
                                    r'|北(?=.*[\uac00-\ud7af])|[\uac00-\ud7af].*北', re.I)),
    # 円 after a number (50万円, 183億円), not 円卓・円滑・円満.
    (re.compile(r'[\d０-９万億兆千百十]円|日本円'), re.compile(r'\byen\b|日圓|日元|円|엔|иен', re.I)),
)


# Chinese names of countries and places the model leaves in a Japanese headline (伊朗 for Iran, 2026-12-11). Japanese
# writes them in katakana; a translation that keeps one is made again.
CHINESE_NAMES = re.compile(r'伊朗|以色列|烏克蘭|乌克兰|俄羅斯|俄罗斯|立陶宛|帛琉|哥倫比亞|緬甸|敘利亞|叙利亚|菲律賓|菲律宾|澳洲|紐西蘭|越南|泰國|印尼|新加坡|北約|北约|南韓|北韓|飛彈|川普|普丁')


def said_ok(original, translated):
    if CHINESE_NAMES.search(translated):
        return False
    o = plain(original)
    return all(said.search(o) for word, said in SAID_ONLY if word.search(translated))


def valid(original, translated):
    if not isinstance(translated, str):
        return False
    t = translated.strip()
    return (bool(t) and bool(JAPANESE.search(t)) and len(t) <= max(400, 4 * len(original)) and t != original
            and t != tidy(original) and not foreign(t) and named_ok(original, t) and said_ok(original, t)
            and not (chinese(original) and not KANA.search(t)))


def get_json(url, timeout=60):
    req = urllib.request.Request(url, headers={'Accept': 'application/json', 'User-Agent': 'observatory-data translator'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


def chat(server, body):
    """One request to the model server; the message content (a JSON string)."""
    req = urllib.request.Request(server + '/v1/chat/completions', data=json.dumps(body).encode('utf-8'),
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=900) as r:
        res = json.loads(r.read().decode('utf-8'))
    return res['choices'][0]['message']['content']


NUMBER = re.compile(r'\d+(?:[.,]\d+)*')
MIN_DIGITS = 3  # shorter numbers (2 sailors, 25th, 10万) are too common, and too often rewritten, to tell a swap
# A headline that writes a number in words or in kanji/hanzi numerals may get digits in its translation
# ("Two sailors" → 水兵2人, 一百五十 → 150): such a headline is not checked for numbers.
NUMBER_WORDS = re.compile(r'\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|'
                          r'sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|'
                          r'hundreds?|thousands?|millions?|billions?|dozens?|first|second|third)\b|[〇零一二三四五六七八九十百千万萬億亿兩两]',
                          re.IGNORECASE)


def numbers(text):
    """The digit runs of a text with at least MIN_DIGITS digits (full-width digits folded, separators dropped)."""
    text = (text or '').translate(str.maketrans('０１２３４５６７８９，．', '0123456789,.'))
    out = set()
    for n in NUMBER.findall(text):
        n = n.replace(',', '')
        if sum(c.isdigit() for c in n) >= MIN_DIGITS:
            out.add(n)
    return out


def match_batch(titles, content):
    """The translation for each title (None where it cannot be used), from the model's numbered answer.

    Each answer item is {"n": number of the headline (1-based), "ja": translation}. Items are
    taken by their number, never by their position; a number that is missing, repeated or out
    of range gives no translation, and so does a translation with a number that appears in
    another headline of the batch but not in its own (a sign that two answers were swapped; only
    numbers of MIN_DIGITS digits or more count, and a headline with numbers in words is not checked).
    Returns None when the answer is not the expected shape at all."""
    try:
        data = json.loads(content)
    except (TypeError, ValueError):
        return None
    items = data.get('items') if isinstance(data, dict) else None
    if not isinstance(items, list):
        return None
    by_n, dup = {}, set()
    for it in items:
        if not isinstance(it, dict):
            continue
        n = it.get('n')
        if isinstance(n, str) and n.strip().isdigit():
            n = int(n.strip())
        if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= len(titles):
            continue
        if n in by_n:
            dup.add(n)
        by_n[n] = it.get('ja')
    out = []
    own = [numbers(t) for t in titles]
    for i, t in enumerate(titles, 1):
        ja = by_n.get(i) if i not in dup else None
        if isinstance(ja, str) and not NUMBER_WORDS.search(t):
            others = set().union(*(own[j] for j in range(len(titles)) if j != i - 1)) - own[i - 1]
            if numbers(ja) & others:
                ja = None
        out.append(ja if isinstance(ja, str) else None)
    return out


def translate_batch(server, titles):
    """Translations of ``titles`` (None for each one that cannot be used), or None when the answer is unusable."""
    k = len(titles)
    schema = {'type': 'object', 'properties': {'items': {'type': 'array', 'minItems': k, 'maxItems': k, 'items': {
        'type': 'object', 'properties': {'n': {'type': 'integer', 'minimum': 1, 'maximum': k}, 'ja': {'type': 'string'}},
        'required': ['n', 'ja']}}}, 'required': ['items']}
    numbered = [{'n': i, 'title': t} for i, t in enumerate(titles, 1)]
    hints = glossary_hints(titles)
    body = {
        'messages': [
            {'role': 'system', 'content': SYSTEM + (('\n語の訳（この回の見出しに出る語の定訳）：' + '、'.join(hints)) if hints else '')},
            {'role': 'user', 'content': '次の番号つきの見出しをそれぞれ訳し、{"items": [{"n": 番号, "ja": "訳"}, ...]} の形で返してください。'
                                        'n には訳した見出しの番号をそのまま書き、1 つの番号に 1 つの訳だけを書きます。\n'
                                        + json.dumps(numbered, ensure_ascii=False)},
        ],
        'chat_template_kwargs': {'enable_thinking': False},
        'temperature': 0.1, 'max_tokens': 100 * k + 50,
        'response_format': {'type': 'json_object', 'schema': schema},
    }
    return match_batch(titles, chat(server, body))


def load(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return default


def write(path, value):
    """Write beside the file and rename, so a killed run never leaves half a file to publish."""
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(value, f, ensure_ascii=False, separators=(',', ':'))
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def read_token(path):
    """The upkeep token from the file the clock wrote (UPKEEP_TOKEN_FILE), or '' when there is none."""
    try:
        with open(path or '', encoding='utf-8') as f:
            return f.read().strip()
    except OSError:
        return ''


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # a redirect is an error: the token is not sent on to another address


OPENER = urllib.request.build_opener(NoRedirect)


class NotTheSite(ValueError):
    pass


def site_call(url, token, body=None, timeout=60):
    """GET (no body) or POST a JSON body to the site's translation endpoint with the upkeep token; the JSON answer."""
    if urllib.parse.urlsplit(url).hostname != TOKEN_HOST or not url.startswith('https://'):
        raise NotTheSite('the upkeep token goes to the site only')
    headers = {'Accept': 'application/json', 'User-Agent': 'observatory-data translator', 'x-upkeep-token': token}
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=data, headers=headers, method='POST' if data is not None else 'GET')
    with OPENER.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


REFUSED = (401, 403, 404)


def waiting_records(site, token):
    """(records, refused): the headlines the site still shows untranslated, read from the site itself right after a
    collection (its /api/feeds is rebuilt only every 15 minutes). records is None when the site did not give them;
    refused is True when it never will in this run (no token here, 401/403/404: no token on the site, another value,
    no such endpoint), False for a passing failure (network, 5xx, not JSON). The run then reads /api/feeds."""
    if not token:
        return None, True
    try:
        answer = site_call(site + PUSH_PATH, token)
    except urllib.error.HTTPError as e:
        refused = e.code in REFUSED
        print(f'::warning title=translate::the site did not give its untranslated headlines (HTTP {e.code}'
              + (': refused, check UPKEEP_TOKEN on both sides' if refused else '') + '); reading /api/feeds instead')
        return None, refused
    except NotTheSite as e:  # SITE is not the site: the token is never sent there
        print(f'::warning title=translate::{e}; reading /api/feeds instead')
        return None, True
    except Exception as e:  # network error, timeout
        print(f'::warning title=translate::the site did not give its untranslated headlines ({type(e).__name__}: {e}); '
              'reading /api/feeds instead')
        return None, False
    records = answer.get('records') if isinstance(answer, dict) else None
    if not isinstance(records, list):
        return None, False
    return [r for r in records if isinstance(r, dict)], False


def push(site, token, items, tries=3, pause=20):
    """Hands the translations to the site; the number it saved, or None when it never took them. Sent again after a
    pause when the site is busy (a step of the upkeep holds the lease, one minute at most), on a 5xx or a network
    error; not after 4xx. A save that failed on the site ('failed:...') counts as not taken."""
    for attempt in range(tries):
        try:
            answer = site_call(site + PUSH_PATH, token, {'items': items[:PUSH_MAX]})
        except urllib.error.HTTPError as e:
            print(f'::warning title=translate::the site did not take the translations (HTTP {e.code})')
            if e.code < 500:
                return None
            answer = None
        except Exception as e:
            print(f'::warning title=translate::the site did not take the translations ({type(e).__name__}: {e})')
            answer = None
        if isinstance(answer, dict):
            task = str(answer.get('task', ''))
            if task.startswith('failed'):
                print(f'::warning title=translate::the site could not save the translations ({task})')
                return None
            if task != 'busy':
                return answer.get('saved')
        if attempt + 1 < tries:
            time.sleep(pause)
    return None


def feed_records(feed):
    """The feed's records, or None when the answer is not a non-empty list of records."""
    records = feed.get('records') if isinstance(feed, dict) else None
    if not isinstance(records, list):
        return None
    records = [r for r in records if isinstance(r, dict)]
    return records or None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--server', default='http://127.0.0.1:8080')
    ap.add_argument('--model', default='')
    ap.add_argument('--minutes', type=float, default=40)
    ap.add_argument('--out', default=OUT_DIR)
    ap.add_argument('--site-only', action='store_true',
                    help='with --push: when the site does not give its headlines, stop instead of reading /api/feeds '
                         '(exit 4 when it refused: 401/403/404; exit 3 for a passing failure: network, 5xx)')
    ap.add_argument('--push', action='store_true',
                    help='read the untranslated headlines from the site and hand the translations to it at once '
                         '(the token is read from the file UPKEEP_TOKEN_FILE names)')
    a = ap.parse_args(argv)
    started, now = time.time(), int(time.time() * 1000)
    cache_path, pub_path = a.out + '/cache.json', a.out + '/headlines-ja.json'
    saved = load(cache_path, {'items': {}})
    cache, misses = saved.get('items', {}), saved.get('misses', {})
    # Saved translations get today's fixes (character forms, head labels); one that the checks now refuse (a name the
    # headline does not have, hangul) is made again.
    for v in cache.values():
        if isinstance(v.get('t'), str):
            v['t'] = update_mark(v.get('o', ''), labelled(v.get('o', ''), tidy(v['t'])))
    cache = {k: v for k, v in cache.items() if valid(v.get('o', ''), v.get('t'))}
    token = read_token(os.environ.get('UPKEEP_TOKEN_FILE')) if a.push else ''
    records, refused = waiting_records(SITE, token) if a.push else (None, True)
    pushing = records is not None
    if not pushing and a.site_only:
        return 4 if refused else 3
    if pushing and not records:
        print('::notice title=translate::the site has no untranslated headline')
        return 0
    if not pushing:
        try:
            records = feed_records(get_json(FEED))
        except Exception as e:  # network error, not JSON: nothing to do this run
            print(f'::error title=translate::the feed could not be read ({type(e).__name__}: {e}); the published translations are kept')
            return 2
        if records is None:
            print('::error title=translate::the feed returned no records; the published translations are kept')
            return 2
    titles = pending_titles(records)
    for t in titles:
        if key(t) in cache:
            cache[key(t)]['seen'] = now
    todo = [t for t in titles if key(t) not in cache and misses.get(key(t), {}).get('next', 0) <= now]
    made = failed = batches = answered = 0
    for i in range(0, len(todo), BATCH):
        if time.time() - started > a.minutes * 60:
            break
        chunk = todo[i:i + BATCH]
        batches += 1
        try:
            ja = translate_batch(a.server, [plain(t) for t in chunk])
        except Exception as e:  # one bad batch must not stop the rest
            print(f'batch failed: {type(e).__name__}: {e}', file=sys.stderr)
            ja = None
        if ja is None:
            failed += len(chunk)
            continue
        answered += 1
        for o, t in zip(chunk, ja):
            t = update_mark(o, labelled(o, tidy(t))) if isinstance(t, str) else t
            if valid(o, t):
                cache[key(o)] = {'o': o, 't': t, 'seen': now}
                misses.pop(key(o), None)
                made += 1
            else:
                failed += 1
                n = misses.get(key(o), {}).get('n', 0)
                wait = RETRY_AFTER[n] if n < len(RETRY_AFTER) else KEEP_DAYS * 86400000
                misses[key(o)] = {'n': n + 1, 'next': now + wait, 'seen': now}
    # Non-zero only when the model never gave a usable answer (an error or a wrong shape in every batch).
    # Translations dropped one by one (a headline like "HIMARS" that stays as it is, a swap) are normal:
    # the files are written (seen refreshed, old entries pruned) and the run ends with 0.
    if batches and not answered:
        print(f'::error title=translate::all {batches} batches failed ({failed} titles); the published translations are kept')
        return 1
    cutoff = now - KEEP_DAYS * 86400000
    cache = {k: v for k, v in cache.items() if v.get('seen', 0) >= cutoff}
    misses = {k: v for k, v in misses.items() if v.get('next', 0) > now or v.get('seen', 0) >= now - 86400000}
    items = [{'original': t, 'translated': cache[key(t)]['t']} for t in titles if key(t) in cache][:PUBLISH_MAX]
    write(cache_path, {'items': cache, 'misses': misses})
    write(pub_path, {'updatedAt': now, 'model': a.model, 'pending': len(titles), 'items': items})
    left = len([t for t in titles if key(t) not in cache])
    sent = push(SITE, token, items) if pushing and items else None
    print(f'::notice title=translate::pending {len(titles)}, translated now {made}, failed {failed}, published {len(items)}, '
          f'still untranslated {left}' + (f', saved by the site {sent}' if pushing else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
