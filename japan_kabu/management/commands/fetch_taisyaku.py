"""日証金（日本証券金融）の貸借取引残高CSVを取り込んで MarginBalance に蓄積する

    python manage.py fetch_taisyaku                 # サイトから取得（夜バッチ想定）
    python manage.py fetch_taisyaku --file x.csv    # 手元のCSVで取り込む（検証用）

CSVは1日分のスナップショットで毎日上書きされる（過去分は取れない）。
同じ申込日が速報→確報で再配信されるので (code, date) で上書き（冪等。何度流しても安全）。
"""
import csv
import io
from datetime import datetime

import requests
from django.core.management.base import BaseCommand, CommandError

from japan_kabu.models import MarginBalance

URL = 'https://www.taisyaku.jp/data/zandaka.csv'

# CSVの列名 → モデルのフィールド
COLS = {
    '融資新規株数': 'loan_new',
    '融資返済株数': 'loan_repay',
    '融資残高株数': 'loan_bal',
    '貸株新規株数': 'lend_new',
    '貸株返済株数': 'lend_repay',
    '貸株残高株数': 'lend_bal',
    '融資・残高回転日数': 'loan_days',
    '貸株・残高回転日数': 'lend_days',
    '融資残高金額': 'loan_amt',
    '貸株残高金額': 'lend_amt',
}
FLOAT_FIELDS = {'loan_days', 'lend_days'}


def _num(s, as_float):
    s = (s or '').strip().replace(',', '')
    if s == '':
        return None
    try:
        return float(s) if as_float else int(float(s))
    except ValueError:
        return None


def parse(text):
    """CSV文字列 → MarginBalance のリスト（未保存）"""
    reader = csv.DictReader(io.StringIO(text))
    missing = [c for c in ['申込日', '銘柄コード', *COLS] if c not in (reader.fieldnames or [])]
    if missing:
        raise CommandError(f'CSVの列が想定と違います（無い列: {missing}）。日証金の仕様変更を疑う')
    rows = {}
    for r in reader:
        code = (r['銘柄コード'] or '').strip()
        d = (r['申込日'] or '').strip()
        if not code or not d:
            continue
        obj = MarginBalance(
            code=code,
            date=datetime.strptime(d, '%Y/%m/%d').date(),
            status=(r.get('速報／確報') or '').strip()[:4],
            **{f: _num(r[c], f in FLOAT_FIELDS) for c, f in COLS.items()},
        )
        # 同じ銘柄が複数行ある場合は後勝ち（取引所区分違い等への保険）
        rows[(obj.code, obj.date)] = obj
    return list(rows.values())


class Command(BaseCommand):
    help = '日証金の貸借取引残高（日次・全銘柄）を取り込む'

    def add_arguments(self, parser):
        parser.add_argument('--file', help='サイトではなく手元のCSVから取り込む')

    def handle(self, *args, **opts):
        if opts['file']:
            with open(opts['file'], 'rb') as f:
                raw = f.read()
        else:
            res = requests.get(URL, timeout=60, headers={'User-Agent': 'Mozilla/5.0'})
            res.raise_for_status()
            raw = res.content
        objs = parse(raw.decode('cp932', errors='replace'))
        if not objs:
            raise CommandError('CSVにデータ行がありません')

        MarginBalance.objects.bulk_create(
            objs, batch_size=1000,
            update_conflicts=True,
            unique_fields=['code', 'date'],
            update_fields=['status', *COLS.values()],
        )
        dates = sorted({o.date for o in objs})
        self.stdout.write(f'日証金 残高: {len(objs)}件（申込日 {", ".join(d.isoformat() for d in dates)}）')
