"""マクロ指標ページ「需給」タブ: 日証金の貸借取引残高を市場全体で集計する（2026-11-30）

個別銘柄ではなく市場全体の売り買いの偏りをひと目で見るためのタブ。
- 集計対象は**個別株のみ**（Stock マスタの日本株＝普通株式・国内3市場）。
  日経レバ(1570)などのETFは融資残が桁違いに大きく、混ぜると市場全体の数字が
  ETFの売買で動いてしまうため除外する。
- 株数は銘柄間で比べられないので**金額（円）**で足す。
- 貸借倍率 = 融資残（買い方）÷ 貸株残（売り方）。低いほど売り方が厚い＝踏み上げの燃料。
- データは fetch_taisyaku が毎晩蓄積した分だけ（過去分は取れない）。
"""
from django.db.models import Sum

from .models import IndexPrice, MarginBalance, Stock

OKU = 100_000_000   # 億円（チップの表示）
CHO = 1_000_000_000_000   # 兆円（グラフ。億円だと目盛りが「10000億円」と長くスマホで窮屈）


def _jp_codes():
    return Stock.objects.filter(country='JP').values('display_code')


def build():
    rows = list(MarginBalance.objects
                .filter(code__in=_jp_codes(), loan_amt__isnull=False, lend_amt__isnull=False)
                .values('date')
                .annotate(loan=Sum('loan_amt'), lend=Sum('lend_amt'))
                .order_by('date'))
    if not rows:
        return {'chips': [], 'charts': [], 'has_data': False}

    for r in rows:
        r['ratio'] = round(r['loan'] / r['lend'], 2) if r['lend'] else None
    label = lambda r: r['date'].isoformat()
    last = rows[-1]
    prev = rows[-2] if len(rows) >= 2 else None

    def chg(key):
        if not prev or not prev[key]:
            return ''
        return f'（前日比 {(last[key] / prev[key] - 1) * 100:+.1f}%）'

    # 貸借倍率の状態: 絶対水準の目安は持たず、自分の蓄積の平均（最大20日）と比べる
    hist = [r['ratio'] for r in rows[-21:-1] if r['ratio'] is not None]
    state, note = 'ok', '蓄積が少ないため比較なし（平均との比較は2日目以降）'
    if hist and last['ratio'] is not None:
        avg = sum(hist) / len(hist)
        dev = (last['ratio'] / avg - 1) * 100
        if dev <= -10:
            state, note = 'warn', f'直近平均{avg:.2f}倍より{-dev:.0f}%低い＝売り方が積み上がり中（踏み上げの燃料）'
        elif dev >= 10:
            state, note = 'alert', f'直近平均{avg:.2f}倍より{dev:.0f}%高い＝買い方に偏り（上値が重くなりやすい）'
        else:
            state, note = 'ok', f'直近平均{avg:.2f}倍と同程度（±10%以内）'

    chips = [
        {'label': '貸借倍率（市場全体・金額）', 'value': f"{last['ratio']:.2f}倍" if last['ratio'] else '—',
         'date': last['date'], 'date_fmt': 'day', 'date_suffix': '申込分', 'state': state, 'note': note},
        {'label': '貸株残（売り方）', 'value': f"{last['lend'] / OKU:,.0f}億円", 'date': last['date'],
         'date_fmt': 'day', 'date_suffix': '申込分', 'state': 'ok',
         'note': '空売りの元になる借り株。多いほど将来の買い戻し＝踏み上げ余地' + chg('lend')},
        {'label': '融資残（買い方）', 'value': f"{last['loan'] / OKU:,.0f}億円", 'date': last['date'],
         'date_fmt': 'day', 'date_suffix': '申込分', 'state': 'ok',
         'note': '信用買いの残り。多いほど将来の売り＝戻り売り予備軍' + chg('loan')},
    ]

    n225 = {p.date: p.close for p in IndexPrice.objects.filter(
        symbol='N225', date__gte=rows[0]['date']).order_by('date')}

    charts = [
        {'el': 'sd-ratio', 'title': '貸借倍率の推移（市場全体）', 'unit': '倍',
         'desc': '融資残÷貸株残（金額）。下がる＝売り方が増えている。株価が上がっているのに下がり続けるなら踏み上げに注意。',
         'series': [{'name': '貸借倍率', 'color': '#a78bfa',
                     'data': [[label(r), r['ratio']] for r in rows if r['ratio'] is not None]}],
         'zoom_all': True},
        {'el': 'sd-bal', 'title': '融資残・貸株残（市場全体・兆円）', 'unit': '兆円',
         'desc': '赤＝買い方（信用買いの残り）、青＝売り方（空売りの元の借り株）。',
         'series': [
             {'name': '融資残（買い）', 'color': '#f87171',
              'data': [[label(r), round(r['loan'] / CHO, 3)] for r in rows]},
             {'name': '貸株残（売り）', 'color': '#60a5fa',
              'data': [[label(r), round(r['lend'] / CHO, 3)] for r in rows]},
         ], 'zoom_all': True},
    ]
    if n225:
        charts.append({
            'el': 'sd-n225', 'title': '日経平均（同じ期間）', 'unit': '円',
            'desc': '上の需給と見比べる用。株価↑なのに貸株残↑なら踏み上げの燃料が溜まっている。',
            'series': [{'name': '日経平均', 'color': '#fcd34d',
                        'data': [[d.isoformat(), round(v, 0)] for d, v in n225.items()]}],
            'zoom_all': True})

    return {'chips': chips, 'charts': charts, 'has_data': True,
            'since': rows[0]['date'], 'n_days': len(rows)}
