"""Named areas for the map. Events carry one area id, not coordinates: the site
draws one label per area at the point below (the user asked for the area,
not exact positions)."""

# id, Japanese name, latitude, longitude
REGIONS = [
    ("sea-of-japan", "日本海", 40.0, 134.5),
    ("okhotsk", "オホーツク海", 50.5, 148.0),
    ("hokkaido", "北海道周辺", 43.3, 143.5),
    ("tohoku-pacific", "東北・三陸沖", 39.0, 143.5),
    ("honshu-south", "関東南方・本州南方", 33.6, 139.6),
    ("shikoku-kii", "四国・紀伊半島沖", 32.6, 134.2),
    ("kyushu", "九州周辺", 32.2, 131.6),
    ("japan", "日本（各地）", 36.0, 138.5),
    ("nansei", "沖縄・南西諸島", 26.3, 127.6),
    ("east-china-sea", "東シナ海", 30.0, 125.5),
    ("yellow-sea", "黄海", 35.5, 123.6),
    ("bohai", "渤海", 38.8, 120.2),
    ("korea", "朝鮮半島", 37.2, 127.6),
    ("taiwan-strait", "台湾海峡", 24.4, 119.6),
    ("taiwan", "台湾周辺", 23.7, 121.0),
    ("taiwan-east", "台湾東方", 23.5, 123.4),
    ("bashi", "バシー海峡・ルソン海峡", 20.6, 121.0),
    ("south-china-sea", "南シナ海", 14.5, 114.5),
    ("spratly", "南沙諸島", 10.0, 114.5),
    ("philippines", "フィリピン", 13.0, 122.5),
    ("philippine-sea", "フィリピン海・西太平洋", 21.5, 132.0),
    ("guam", "グアム・マリアナ", 14.5, 145.0),
    ("hawaii", "ハワイ", 21.0, -157.8),
    ("australia-north", "豪州北部", -13.0, 132.0),
    ("australia", "豪州", -27.0, 147.0),
    ("indonesia", "インドネシア周辺", -3.0, 115.0),
    ("southeast-asia", "東南アジア", 12.0, 102.0),
    ("bay-of-bengal", "ベンガル湾・アンダマン海", 14.0, 89.0),
    ("india", "インド", 22.0, 79.0),
    ("indian-ocean", "インド洋", -5.0, 75.0),
    ("china", "中国本土", 34.0, 110.0),
    ("russia-far-east", "極東ロシア", 48.0, 135.0),
    ("russia", "ロシア（その他）", 55.0, 45.0),
    ("north-pacific", "北太平洋・アラスカ", 57.0, -155.0),
    ("us-mainland", "米本土", 37.0, -100.0),
    ("other", "その他", None, None),
]
BY_ID = {r[0]: r for r in REGIONS}
# The site's scope (user, 2026-11-15): East Asia, the western Pacific and the United States' joint training in the Pacific.
# Events of the other areas are not published (they stay in analyses.json).
OUT_OF_SCOPE = {"bay-of-bengal", "india", "indian-ocean", "russia", "us-mainland", "other"}
IN_SCOPE = [r[0] for r in REGIONS if r[0] not in OUT_OF_SCOPE]
IDS = [r[0] for r in REGIONS]


def name(region_id):
    r = BY_ID.get(region_id)
    return r[1] if r else BY_ID["other"][1]


def prompt_list():
    return "\n".join(f"- {r[0]}: {r[1]}" for r in REGIONS)


# The place words decide the area when they name one (the model's choice is only the fallback).
# Seas first: "沖縄本島北西の東シナ海" is the East China Sea, not Okinawa.
PLACE_WORDS = [
    ("taiwan-strait", r"台湾海峡|taiwan strait|台灣海峽|台湾海峡"),
    ("bashi", r"バシー海峡|ルソン海峡|bashi|luzon strait"),
    ("east-china-sea", r"東シナ海|東海|east china sea|东海"),
    ("south-china-sea", r"南シナ海|south china sea|南海|西沙|paracel|スカボロー|scarborough|黄岩|北部湾|北部灣|トンキン湾|gulf of tonkin|beibu"),
    ("spratly", r"南沙|spratly|スプラトリー|セカンド・トーマス|second thomas|仁愛"),
    ("sea-of-japan", r"日本海|sea of japan|east sea|日本海"),
    ("yellow-sea", r"黄海|yellow sea"),
    ("bohai", r"渤海|bohai"),
    ("okhotsk", r"オホーツク|okhotsk"),
    ("philippine-sea", r"フィリピン海|philippine sea|西太平洋|western pacific|太平洋上"),
    ("taiwan-east", r"台湾東|台湾以東|east of taiwan|台岛以东"),
    ("taiwan", r"台湾周辺|台湾本島|around taiwan|台岛"),
    ("guam", r"グアム|guam|マリアナ|mariana|テニアン|tinian"),
    ("hawaii", r"ハワイ|hawaii|真珠湾|pearl harbor"),
    ("nansei", r"沖縄|南西諸島|宮古|石垣|与那国|奄美|okinawa|ishigaki|yonaguni|miyako"),
    ("kyushu", r"九州|日向灘|佐世保|鹿児島|大分|長崎|熊本|宮崎|kyushu|sasebo"),
    ("shikoku-kii", r"四国|紀伊|土佐|shikoku"),
    ("honshu-south", r"関東南方|本州南方|房総|伊豆|相模|東京湾|横須賀|yokosuka"),
    ("tohoku-pacific", r"三陸|東北|八戸|tohoku"),
    ("hokkaido", r"北海道|hokkaido|津軽"),
    ("korea", r"朝鮮半島|韓国|korean peninsula|south korea|黄海道|群山|kunsan|烏山|osan|平沢|pyeongtaek|釜山|busan|浦項|pohang"),
    ("philippines", r"フィリピン|philippines|ルソン島|luzon|パラワン|palawan|ボリナオ|bolinao|フガ島|fuga island|バタネス|batanes|サンバレス|zambales|スービック|subic"),
    ("australia-north", r"ダーウィン|darwin|豪州北部|northern australia|northern territory"),
    ("australia", r"豪州|オーストラリア|australia|クイーンズランド|queensland"),
    ("indonesia", r"インドネシア|indonesia"),
    ("bay-of-bengal", r"ベンガル湾|アンダマン|bay of bengal|andaman"),
    ("india", r"インド本土|india\b"),
    ("russia-far-east", r"極東|沿海|ウラジオストク|カムチャツカ|vladivostok|kamchatka|primorye"),
    ("us-mainland", r"カリフォルニア|テキサス|california|texas|san diego|ルイジアナ|louisiana|ノースカロライナ|north carolina|ネバダ|nevada|アリゾナ|arizona"),
]


def from_place(place):
    """The first area (in the order above) that the place words name, or None."""
    import re
    if not place:
        return None
    if len(re.findall(r"[都道府県](?:、|及び|および|,|・)", place)) >= 2:
        return "japan"   # several prefectures (統幕: 「静岡県、愛知県、…宮崎県内」): Japan, not the first one's area
    for rid, pattern in PLACE_WORDS:
        if re.search(pattern, place, re.I):
            return rid
    for rid in ("china", "southeast-asia", "indian-ocean", "north-pacific", "russia-places"):
        if re.search(EXTRA_WORDS[rid], place, re.I):
            return "russia" if rid == "russia-places" else rid
    return None


# Words that let the model's own choice of area stand (the area must be named somewhere in the text).
EXTRA_WORDS = {
    "japan": r"日本|japan|自衛隊|jsdf",
    "china": r"中国本土|中国内陸|西北中国|中国西北|新疆|西藏|チベット|内モンゴル|内蒙古|甘粛|甘肃|青海|雲南|云南|四川|山東|山东|福建|浙江|広東|广东|広州|广州|"
             r"庫ルレ|库尔勒|大埕|大\s?cheng bay|dacheng bay|漳州|xinjiang|tibet|inner mongolia|province|省|軍区|军区|戦区|战区",
    "southeast-asia": r"タイ王国|タイ軍|カンボジア|ベトナム|マレーシア|シンガポール|ラオス|ミャンマー|ブルネイ|ブネイ|thailand|cambodia|vietnam|malaysia|singapore|myanmar|laos|"
                      r"brunei|越南|泰国|柬埔寨|马来西亚|新加坡|老挝|缅甸|文莱|汶萊|バンダル・?スリ・?ブガワン|バンドア・?セリ・?ベガワン|bandar seri begawan|"
                      r"雲壌|雲壤|云壤|リアム|ream|シハヌーク|西哈努克|西ハヌク|sihanouk|ハノイ|河内|hanoi",
    "indian-ocean": r"インド洋|indian ocean|印度洋",
    "north-pacific": r"アラスカ|アリューシャン|alaska|aleutian|エアレクソン|eareckson|シェミア|shemya",
    "russia": r"ロシア|russia|俄罗斯|россия|モスクワ|バルト|黒海|baltic|black sea",
    # places in Russia west of the Far East that the model writes as the place (中部-2026 at Chebarkul, 和平使命-2021 at Orenburg)
    "russia-places": r"オレンブルク|orenburg|チェリャビンスク|車里雅宾|车里雅宾|chelyabinsk|チェバルクリ|切巴尔库尔|chebarkul",
    "india": r"インド|india\b|印度(?!尼|洋)",
}


def supported(region_id, text):
    """True when the text names the area (so the model's choice of it can stand)."""
    import re
    pats = [p for rid, p in PLACE_WORDS if rid == region_id]
    if region_id in EXTRA_WORDS:
        pats.append(EXTRA_WORDS[region_id])
    return any(re.search(p, text or "", re.I) for p in pats)


# Neighbouring areas: reports of one activity often name different ones (around Taiwan / east of Taiwan / western Pacific).
GROUPS = [
    {"taiwan", "taiwan-east", "taiwan-strait", "bashi", "philippine-sea"},
    {"east-china-sea", "nansei", "yellow-sea"},
    {"south-china-sea", "spratly", "philippines"},
    {"japan", "kyushu", "shikoku-kii", "honshu-south", "tohoku-pacific", "hokkaido", "sea-of-japan"},
]


def near(a, b):
    return a == b or any(a in g and b in g for g in GROUPS)
