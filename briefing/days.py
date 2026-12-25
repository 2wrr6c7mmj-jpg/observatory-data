"""公開中のまとめ（latest.json・latest.mp3）を、作成した日（日本時間）の名前で days/ に写し、30 日より古い日を消す。
共有のリンクから、その日のまとめを開けるようにするため（所有者の了承、2026-12-25）。

  python -m briefing.days docs/data/briefing
"""
import json
import os
import re
import shutil
import sys
from datetime import datetime, timedelta, timezone

KEEP = 30
JST = timezone(timedelta(hours=9))
NAME = re.compile(r'(\d{4}-\d\d-\d\d)\.(?:json|mp3)')


def keep_day(root):
    """写した日（YYYY-MM-DD）を返す。同じ日の 2 回目は上書きする。"""
    with open(os.path.join(root, 'latest.json'), encoding='utf-8') as f:
        created = json.load(f)['createdAt']
    made = datetime.fromtimestamp(created / 1000, JST).date()
    days = os.path.join(root, 'days')
    os.makedirs(days, exist_ok=True)
    for ext in ('mp3', 'json'):
        shutil.copyfile(os.path.join(root, f'latest.{ext}'), os.path.join(days, f'{made}.{ext}'))
    first = str(made - timedelta(days=KEEP - 1))
    for name in os.listdir(days):
        m = NAME.fullmatch(name)
        if m and m.group(1) < first:
            os.remove(os.path.join(days, name))
    return str(made)


if __name__ == '__main__':
    print(keep_day(sys.argv[1]))
