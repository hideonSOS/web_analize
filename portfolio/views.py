import math
from datetime import date

from django.contrib import messages
from django.utils import timezone
from django.shortcuts import redirect, render

from .crypto_inventory import inventory
from .forms import (
    CashBaselineForm, CashFlowForm, CryptoHoldingForm, FundHoldingForm, MetalHoldingForm,
    ProductEditForm, StockHoldingForm,
)
from .models import (
    CashFlow, DrillNote, Holding, PortfolioSetting, Product, TargetAllocation,
)
from .services import build_portfolio, register_current_values

# ドーナツ・棒グラフの大分類カラー（モックと同じ配色）
CLASS_COLORS = {
    'stock_jp': '#1e90ff',
    'stock_us': '#63b3ff',
    'fund': '#8b5cf6',
    'metal': '#fbbf24',
    'crypto': '#f97316',   # 橙。貴金属の黄と隣り合うので彩度で分ける
    'cash': '#94a3b8',
}

# クラス内訳ドーナツ用のパレット（銘柄数ぶん循環して使う）
SUB_PALETTE = ['#1e90ff', '#8b5cf6', '#34d399', '#fbbf24', '#f87171',
               '#63b3ff', '#c4b5fd', '#f9a8d4', '#5eead4', '#fdba74']


def _class_breakdown(items, kinds):
    """指定した大分類（複数指定で合算）内の銘柄別内訳を組む。

    kinds はタプル。('stock_jp', 'stock_us') のように渡すと日米合算になる。
    該当資産が無ければ None（テンプレート側でカードごと非表示にする）。
    """
    subset = sorted((i for i in items if i['kind'] in kinds),
                    key=lambda x: -x['value'])
    total = sum(i['value'] for i in subset)
    if not subset or total <= 0:
        return None
    rows = []
    for idx, i in enumerate(subset):
        color = SUB_PALETTE[idx % len(SUB_PALETTE)]
        rows.append({'name': i['name'], 'value': i['value'],
                     'pct': i['value'] / total * 100, 'color': color})
    return {'rows': rows, 'total': total}


def index(request):
    """資産ダッシュボード

    POSTは「日記の株数・約定価格の補記」のみ受け付ける（警告からその場で直すため）。
    日記の設計思想（判断=理由・タグ・心理は編集不可）は守り、事実データである
    株数・価格だけを update_fields 限定で保存する。
    """
    if request.method == 'POST' and request.POST.get('form_id') == 'diary_fix':
        from diary.models import DiaryEntry
        entry = DiaryEntry.objects.filter(pk=request.POST.get('entry_id')).first()
        if entry:
            try:
                shares = int(request.POST.get('shares', ''))
            except ValueError:
                shares = None
            try:
                price = float(request.POST.get('price', ''))
            except ValueError:
                price = None
            fields = []
            if shares is not None:
                entry.shares = shares
                fields.append('shares')
            if price is not None:
                entry.price = price
                fields.append('price')
            if fields:
                entry.save(update_fields=fields)
                messages.success(
                    request, f'{entry.stock_name} の{"・".join("株数" if f == "shares" else "約定価格" for f in fields)}を補記しました。')
            else:
                messages.error(request, '株数または約定価格を入力してください。')
        return redirect('portfolio:index')

    data = build_portfolio()
    items = data['items']

    # 大分類の凡例（値が0の分類は出さない）
    class_rows = [
        {**data['by_class'][key], 'color': CLASS_COLORS[key]}
        for key in CLASS_COLORS if data['by_class'][key]['value'] > 0
    ]

    # 保有額ランキング横棒: 最大値を100%とした相対幅
    # （現金がマイナスの場合など、負の幅はCSSとして無効なので0に丸める）
    max_value = max((i['value'] for i in items), default=0)
    bars = [
        {**i, 'width': max(0.0, i['value'] / max_value * 100) if max_value > 0 else 0,
         'color': CLASS_COLORS[i['kind']]}
        for i in items
    ]

    # 目標比較（TargetAllocation が設定されているときだけ）
    # 目標の大分類 'stock' は現状の stock_jp + stock_us を合算して比べる
    targets = list(TargetAllocation.objects.all())
    target_rows = []
    if targets:
        current_by_target = {
            'stock': data['by_class']['stock_jp']['pct'] + data['by_class']['stock_us']['pct'],
            'fund': data['by_class']['fund']['pct'],
            'metal': data['by_class']['metal']['pct'],
            'crypto': data['by_class']['crypto']['pct'],
            'cash': data['by_class']['cash']['pct'],
        }
        for t in targets:
            cur = current_by_target.get(t.asset_class, 0)
            diff = t.ratio - cur
            target_rows.append({
                'label': t.get_asset_class_display(),
                'current': cur,
                'target': t.ratio,
                'diff': diff,
                'diff_yen': data['total'] * diff / 100 if data['total'] else 0,
            })

    # 大分類の中の銘柄別内訳（該当資産が無いものは出さない）。
    # 個別株系のドーナツはクリック/タイトルから対応する分析ページへ遷移できる
    from django.urls import reverse
    breakdowns = [
        {'title': title, 'link': link, 'data': _class_breakdown(items, kinds)}
        for kinds, title, link in [
            (('fund',), '投資信託の内訳', None),
            (('stock_jp', 'stock_us'), '個別株の内訳（日米合算）',
             reverse('portfolio:stock_focus', args=['all'])),
            (('stock_jp',), '日本株の内訳', reverse('portfolio:stock_focus', args=['jp'])),
            (('stock_us',), '米国株の内訳', reverse('portfolio:stock_focus', args=['us'])),
        ]
    ]
    breakdowns = [b for b in breakdowns if b['data']]

    # ECharts用のドーナツ仕様（描画・ツールチップはdashboard.jsがスペック駆動で行う。
    # macroページと同じ「ビューが仕様を組み、JSは触らない」方針）
    donut_spec = {
        'main': {
            'rows': [{'name': r['label'], 'value': round(r['value']), 'color': r['color']}
                     for r in class_rows],
            'center_label': '現金比率',
            'center_value': f"{data['cash_ratio']:.0f}%",
        },
        'subs': [
            {'rows': [{'name': r['name'], 'value': round(r['value']), 'color': r['color']}
                      for r in b['data']['rows']],
             'link': b['link']}
            for b in breakdowns
        ],
    }

    context = {
        'data': data,
        'items': items,
        'bars': bars,
        'class_rows': class_rows,
        'target_rows': target_rows,
        'breakdowns': breakdowns,
        'donut_spec': donut_spec,
        'has_assets': bool(items),
    }
    return render(request, 'portfolio/dashboard.html', context)


# 投資スタイルの表示色（積み上げバー・凡例で共通に使う）
STYLE_COLORS = {
    'グロース': '#1e90ff',
    '大型': '#63b3ff',
    '配当狙い': '#fbbf24',
    'バリュー': '#34d399',
    '（未分類）': '#6b7280',
}

# 個別株分析ページの3軸（総合 / 日本株 / 米国株）
STOCK_SCOPES = {
    'all': {'label': '総合（日本＋米国）', 'kinds': ('stock_jp', 'stock_us')},
    'jp': {'label': '日本株', 'kinds': ('stock_jp',)},
    'us': {'label': '米国株', 'kinds': ('stock_us',)},
}


def stocks(request):
    """個別株の分析ページ（ポートフォリオの「攻め」部分の専用分析）

    ?scope=all|jp|us で 総合/日本株/米国株 の3軸を切り替える（既存の国別タブと同じ流儀）。
    入力データはダッシュボードと共通（build_portfolio）。構成比・集計はスコープ内で再計算する。
    """
    from japan_kabu.models import Stock
    from japan_kabu.prices import bulk_price_stats
    from karte.models import StockKarte

    scope = request.GET.get('scope', 'all')
    if scope not in STOCK_SCOPES:
        scope = 'all'
    kinds = STOCK_SCOPES[scope]['kinds']

    data = build_portfolio()
    stock_items = [i for i in data['items'] if i['kind'] in kinds]

    total_value = sum(i['value'] for i in stock_items)
    total_pnl = sum(i['pnl'] for i in stock_items if i['pnl'] is not None)
    total_cost = total_value - total_pnl

    # ドローダウン統計（DailyPrice履歴のある銘柄のみ。履歴は夜間バッチが自動蓄積）
    codes = [i['master_code'] for i in stock_items]
    stats = bulk_price_stats(list(Stock.objects.filter(code__in=codes)))

    # カルテ作成済み銘柄（明細からカルテへ深掘りリンクを出すため）
    karte_codes = set(StockKarte.objects.values_list('stock_id', flat=True))

    rows = []
    for i in sorted(stock_items, key=lambda x: -x['value']):
        st = stats.get(i['master_code'])
        rows.append({
            **i,
            'weight': i['value'] / total_value * 100 if total_value else 0,
            'dd1y': st['1y']['drawdown'] if st and st.get('1y') else None,
            'dd3y': st['3y']['drawdown'] if st and st.get('3y') else None,
            'has_karte': i['master_code'] in karte_codes,
        })

    def _aggregate(field, empty_label):
        """rows を指定フィールドで集計し、評価額・構成比・損益率の横棒データを返す"""
        agg_map = {}
        for r in rows:
            key = r[field] or empty_label
            agg = agg_map.setdefault(key, {'name': key, 'value': 0.0, 'pnl': 0.0, 'has_pnl': False})
            agg['value'] += r['value']
            if r['pnl'] is not None:
                agg['pnl'] += r['pnl']
                agg['has_pnl'] = True
        groups = sorted(agg_map.values(), key=lambda x: -x['value'])
        max_value = groups[0]['value'] if groups else 0
        for g in groups:
            g['weight'] = g['value'] / total_value * 100 if total_value else 0
            g['width'] = g['value'] / max_value * 100 if max_value else 0
            cost = g['value'] - g['pnl']
            g['pnl_pct'] = g['pnl'] / cost * 100 if (g['has_pnl'] and cost) else None
        return groups

    # セクター別（市場の軸: インパルス逆引き→公式業種）と
    # 投資スタイル別（自分の戦略の軸: グロース/大型/配当狙い…・手動分類）
    sectors = _aggregate('sector', '（未分類）')
    styles = _aggregate('style', '（未分類）')

    # 散布図スペック（横軸=スコープ内の構成比% / 縦軸=損益率% / 点の大きさ=評価額）。
    # 点をクリックすると銘柄別指標ページへ遷移する（url）
    from django.urls import reverse
    scatter_spec = {
        'points': [
            {'name': r['name'], 'code': r['code'], 'weight': round(r['weight'], 2),
             'pnl_pct': round(r['pnl_pct'], 2), 'value': round(r['value']),
             'url': reverse('japan_kabu:stock_detail', args=[r['code']])}
            for r in rows if r['pnl_pct'] is not None
        ],
        # 区画の縦線: 全銘柄を均等に持ったときの構成比（これより右＝主力として多めに持っている）
        'equal_weight': round(100 / len(rows), 2) if rows else 0,
    }

    # 押し目度ランキング（深い順。履歴なしは末尾。Noneを含むdictsortは使えない）
    dd_rows = sorted(rows, key=lambda r: r['dd1y'] if r['dd1y'] is not None else 999)

    context = {
        'data': data,
        'rows': rows,
        'dd_rows': dd_rows,
        'sectors': sectors,
        'styles': styles,
        'total_value': total_value,
        'total_pnl': total_pnl,
        'total_pnl_pct': total_pnl / total_cost * 100 if total_cost else None,
        'offense_ratio': total_value / data['total'] * 100 if data['total'] else 0,
        'scatter_spec': scatter_spec,
        'has_stocks': bool(rows),
        'missing_dd': sum(1 for r in rows if r['dd1y'] is None and r['dd3y'] is None),
        'scope': scope,
        'scope_label': STOCK_SCOPES[scope]['label'],
        'scope_tabs': [(key, cfg['label']) for key, cfg in STOCK_SCOPES.items()],
    }
    return render(request, 'portfolio/stocks.html', context)


def stock_focus(request, scope):
    """3軸（総合/日本株/米国株）の個別分析ページ（拡充中）

    ダッシュボードの「クラス内の保有割合」ドーナツのクリック、および
    タイトルリンクからここへ遷移する。分析ブロックはユーザーと定義しながら
    順次追加していく（現在: 投資スタイル構成の積み上げバー）。
    """
    if scope not in STOCK_SCOPES:
        from django.http import Http404
        raise Http404

    data = build_portfolio()
    kinds = STOCK_SCOPES[scope]['kinds']
    stock_items = [i for i in data['items'] if i['kind'] in kinds]
    total_value = sum(i['value'] for i in stock_items)

    # 投資スタイル構成（積み上げ100%横棒。円グラフより省スペースというユーザー要望）
    style_map = {}
    for i in stock_items:
        key = i['style'] or '（未分類）'
        agg = style_map.setdefault(key, {'name': key, 'value': 0.0, 'pnl': 0.0, 'has_pnl': False})
        agg['value'] += i['value']
        if i['pnl'] is not None:
            agg['pnl'] += i['pnl']
            agg['has_pnl'] = True
    style_bar = sorted(style_map.values(), key=lambda x: -x['value'])
    for s in style_bar:
        s['pct'] = s['value'] / total_value * 100 if total_value else 0
        s['color'] = STYLE_COLORS.get(s['name'], '#8b5cf6')
        cost = s['value'] - s['pnl']
        s['pnl_pct'] = s['pnl'] / cost * 100 if (s['has_pnl'] and cost) else None

    # 個別株の保有額ランキング（横棒・円換算・評価額順。色は日本株/米国株で塗り分け）
    ranked = sorted(stock_items, key=lambda x: -x['value'])
    max_value = ranked[0]['value'] if ranked else 0
    stock_bars = [
        {**i,
         'width': i['value'] / max_value * 100 if max_value else 0,
         'pct': i['value'] / total_value * 100 if total_value else 0,
         'color': CLASS_COLORS[i['kind']]}
        for i in ranked
    ]

    context = {
        'scope': scope,
        'scope_label': STOCK_SCOPES[scope]['label'],
        'scope_tabs': [(key, cfg['label']) for key, cfg in STOCK_SCOPES.items()],
        'total_value': total_value,
        'style_bar': style_bar,
        'stock_bars': stock_bars,
        'fx_rate': data['fx_rate'],
        'has_stocks': bool(stock_items),
    }
    return render(request, 'portfolio/stock_focus.html', context)


# ══════════════════════════════════════════════════════════════════
# 下落上等（爆下げプログラム）
# ══════════════════════════════════════════════════════════════════

# 下落の段階定義（52週高値からの下落率）。頻度は実測値:
# S&P500 1950〜(77年) / 日経平均 1965〜(62年) の日次終値から、
# 「一度-5%圏内へ回復してから再度割り込んだら別イベント」として集計した。
# ⚠️ しきい値を変えたら頻度・過去例も再集計すること（数字だけの独り歩きを防ぐ）
DRILL_LEVELS = [
    {'th': 10, 'name': '調整', 'tone': 'watch',
     'freq': '1〜2年に1回', 'note': '日常の範囲。ここで大きく投じない（弾切れになる）'},
    {'th': 20, 'name': '弱気相場', 'tone': 'fire',
     'freq': '3〜7年に1回', 'note': '発動ライン。予定された行動に入る'},
    {'th': 30, 'name': '暴落', 'tone': 'crash',
     'freq': '12年に1回', 'note': 'コロナ・ブラックマンデー級'},
    {'th': 40, 'name': '歴史的暴落', 'tone': 'epic',
     'freq': '20〜40年に1回', 'note': 'リーマン・ITバブル・オイルショック級'},
]
DRILL_METER_MAX = 50   # メーターの右端（-50%）

# 発動ライン(-20%)の歴史的実測（このページの合言葉に説得力を持たせる根拠）。
# 出典: 上記と同じ集計。発動日に買った場合の「その後の追加下落」と「1年後リターン」
DRILL_EVIDENCE = {
    'JP': {'label': '日経平均（1965〜の62年間）', 'fires': 20, 'freq': '3.1年に1回',
           'add_fall': '-4.3%', 'worst': '-53.6%', 'ret1y': '+17.8%', 'win': '65%'},
    'US': {'label': 'S&P500（1950〜の77年間）', 'fires': 11, 'freq': '7.0年に1回',
           'add_fall': '-6.3%', 'worst': '-45.6%', 'ret1y': '+23.0%', 'win': '73%'},
}

# 底の付き方の2型（2026-08-31実測: S&P500 11・日経8エピソードの底形成を集計）。
# だまし底 = 10%以上戻してから更に安値を割った回数（zigzag 10%基準）。
# ⚠️ 数値を変えるときは同じ定義で再集計すること（scratchpadの bottom_analysis.py 相当）
DRILL_BOTTOM_TYPES = [
    {'name': '急落型（ショック型）', 'tone': 'fire',
     'trigger': 'きっかけが単一イベント（ブラックマンデー・コロナ・関税）',
     'points': [
         '底まで1〜3ヶ月と速い',
         '二番底は来ないか、来ても一番底の数%以内の「再テスト」（1〜2ヶ月後）',
         '最悪の1日 ≈ 底（0〜7日前）。セリクラ直後は買ってよい',
         '底圏（最終底+10%以内）の滞在は1週間程度。二番底を待ちすぎると置いていかれる',
     ]},
    {'name': '景気後退型（じわ下げ型）', 'tone': 'crash',
     'trigger': '信用収縮・景気後退を伴う（オイルショック・IT・リーマン・日本の90年代）',
     'points': [
         '底まで17〜37ヶ月と長い',
         '+10%超の戻りが2〜11回失敗する。戻りを信じて全弾投入しない',
         '「二番底」は再テストではなく新たな下落脚。直前の底より10%以上深いことも'
         '（リーマン-17% / オイルショック-31%）',
         '最悪の1日は底の数ヶ月〜数年前。「史上最大の下げ幅」は底のサインではない',
         '底圏の滞在は数週間〜5ヶ月。本底の近くでは時間はたっぷりある',
     ]},
]

# 底形成の実測テーブル（エピソード, 指数, 型, 深さ, 底まで, だまし底, 二番底, 最悪の1日→底）
DRILL_BOTTOMS = [
    ('オイルショック 1973-74', 'S&P500', '後退', '-48%', '21ヶ月', '2回', '-31%（7.7ヶ月後）', '87日前'),
    ('ブラックマンデー 1987', 'S&P500', '急落', '-34%', '3ヶ月', '2回', '-1.6%（1.3ヶ月後）', '46日前'),
    ('ITバブル崩壊 2000-02', 'S&P500', '後退', '-49%', '31ヶ月', '6回', '-6.9%（2.1ヶ月後）', '908日前'),
    ('リーマン 2007-09', 'S&P500', '後退', '-57%', '17ヶ月', '5回', '-17%（3.2ヶ月後）', '145日前'),
    ('コロナ 2020', 'S&P500', '急落', '-34%', '1ヶ月', '0回', 'なし（一発底）', '7日前'),
    ('利上げ 2022', 'S&P500', '後退', '-25%', '9ヶ月', '2回', '-2.4%（3.9ヶ月後）', '29日前'),
    ('関税ショック 2025', 'S&P500', '急落', '-19%', '2ヶ月', '0回', 'なし（一発底）', '4日前'),
    ('バブル崩壊第1波 1990-92', '日経平均', '後退', '-63%', '32ヶ月', '8回', '-14%（4.3ヶ月後）', '869日前'),
    ('金融危機 1996-98', '日経平均', '後退', '-43%', '27ヶ月', '5回', '-13%（3.8ヶ月後）', '1日前'),
    ('IT崩壊→りそな 2000-03', '日経平均', '後退', '-64%', '37ヶ月', '8回', '-8.4%（5.4ヶ月後）', '1,106日前'),
    ('リーマン 2007-09', '日経平均', '後退', '-61%', '20ヶ月', '11回', '-14%（2.9ヶ月後）', '145日前'),
    ('コロナ 2020', '日経平均', '急落', '-31%', '2ヶ月', '0回', 'なし（一発底）', '6日前'),
    ('植田→関税 2024-25', '日経平均', '後退', '-26%', '9ヶ月', '3回', '-13%（6.8ヶ月後）', '245日前'),
]

# 過去の主要エピソード（学習用の静的データ。深さは52週高値でなく高値→底の実測）
DRILL_EPISODES = [
    ('リーマン・ショック', 'S&P500', '2007-2009', '-57%', '下落17ヶ月・回復49ヶ月'),
    ('ITバブル崩壊', 'S&P500', '2000-2002', '-49%', '下落31ヶ月・回復56ヶ月'),
    ('コロナ・ショック', 'S&P500', '2020', '-34%', '下落1ヶ月・回復5ヶ月（例外的な速さ）'),
    ('利上げ相場', 'S&P500', '2022', '-25%', '下落9ヶ月・回復15ヶ月'),
    ('植田ショック→関税ショック', '日経平均', '2024-2025', '-26%', '下落9ヶ月・回復4ヶ月'),
    ('関税ショック', 'S&P500', '2025', '-19%', '下落2ヶ月・回復3ヶ月。-20%には届かず'),
]

# 初回アクセス時にスローガン欄へ入れる初期値（1行=1項目。ユーザーが自由に編集する）
DRILL_DEFAULT_SLOGAN = """売らない。下落で売った瞬間、この訓練は失敗する
暴落は異常事態ではない。数年に1回必ず来る「予定されたイベント」
底は当てられない。発動後もさらに下がるのが普通。慌てず段階的に
現金は攻めの弾薬。平時に貯めた者だけが暴落で買える
下落は数ヶ月かけて進む。今日ぜんぶ買う必要はない"""


DRILL_CHART_DAYS = 30   # 下落推移チャートの表示営業日数


def _dd_series(symbol, days=DRILL_CHART_DAYS):
    """直近days営業日それぞれの「その日時点の52週高値からのDD%」系列（昇順）"""
    from japan_kabu.models import IndexPrice

    rows = list(IndexPrice.objects.filter(symbol=symbol)
                .order_by('-date').values_list('date', 'close')[:252 + days])
    if len(rows) < 30:
        return []
    asc = rows[::-1]
    n = len(asc)
    out = []
    for i in range(max(0, n - days), n):
        hi = max(c for _, c in asc[max(0, i - 251):i + 1])
        out.append((asc[i][0], (asc[i][1] / hi - 1) * 100))
    return out


def _drill_dd_chart():
    """日経・S&P500のDD推移を1枚に重ねるラインチャートのSVG座標を組む

    「今の下落率」だけでは文脈（下落中か戻り局面か）が読めない、というユーザー要望。
    描画はテンプレートの <svg> に座標を渡すだけ（このページのJSなし方針を維持）。
    横軸は暦日ベース（日米で休場日が違っても日付が揃う）。
    """
    from datetime import timedelta

    data = []
    for symbol, label, key in [('GSPC', 'S&P500', 'us'), ('N225', '日経平均', 'jp')]:
        s = _dd_series(symbol)
        if len(s) >= 2:
            data.append((label, key, s))
    if not data:
        return None

    W, H, PT, PB = 600, 200, 8, 8
    all_dates = [d for _, _, s in data for d, _ in s]
    start, end = min(all_dates), max(all_dates)
    span = max((end - start).days, 1)
    # 縦軸の下端。-10%ライン（調整）が常に文脈として見えるよう最低でも-12%まで取る
    ymin = min(min(v for _, _, s in data for _, v in s) - 2, -12.0)

    def y(v):
        return round(PT + (v / ymin) * (H - PT - PB), 1)

    series = []
    for label, key, s in data:
        pts = ' '.join(f'{round((d - start).days / span * W, 1)},{y(v)}' for d, v in s)
        low_date, low = min(s, key=lambda t: t[1])
        series.append({'label': label, 'key': key, 'points': pts,
                       'low': low, 'low_date': low_date})

    # 横グリッド: 0%から5%刻み。段階ライン（-10/-20…）は該当色の点線にする
    tones = {lv['th']: lv['tone'] for lv in DRILL_LEVELS}
    grid = []
    t = 0.0
    while t >= ymin:
        yy = y(t)
        grid.append({'y': yy, 'top': round(yy / H * 100, 1),
                     'label': f'{t:.0f}%', 'tone': tones.get(-t)})
        t -= 5
    # 横軸の日付ラベル（両端含む5点・等間隔の暦日）
    xlabs = [start + timedelta(days=span * i / 4) for i in range(5)]
    return {'series': series, 'grid': grid, 'xlabs': xlabs}


def _drill_meters():
    """日経・S&P500の「52週高値からの下落率」メーターを組む

    IndexPrice（update_index_prices が蓄積）から直近252営業日の高値と最新終値で算出。
    データ未取得なら None を返し、テンプレートで案内を出す。
    """
    from japan_kabu.models import IndexPrice

    meters = []
    # 米国株が主戦場のため S&P500 を上に置く（ユーザー要望）。
    # key は色分け用（推移チャートと同じ配色: US=オレンジ / JP=青系）
    for symbol, label, key in [('GSPC', 'S&P500', 'us'), ('N225', '日経平均', 'jp')]:
        rows = list(IndexPrice.objects.filter(symbol=symbol)
                    .order_by('-date').values_list('date', 'close')[:252])
        if len(rows) < 30:
            meters.append({'symbol': symbol, 'label': label, 'key': key, 'ok': False})
            continue
        latest_date, latest = rows[0]
        high_date, high = max(reversed(rows), key=lambda r: r[1])
        dd = (latest / high - 1) * 100 if high else 0
        depth = min(max(-dd, 0), DRILL_METER_MAX)

        # 現在どの段階か（超えた最深ライン）。どれも超えていなければ平時
        level = None
        for lv in DRILL_LEVELS:
            if -dd >= lv['th']:
                level = lv
        meters.append({
            'symbol': symbol, 'label': label, 'key': key, 'ok': True,
            'latest': latest, 'latest_date': latest_date,
            'high': high, 'high_date': high_date,
            'dd': dd,
            'pos': depth / DRILL_METER_MAX * 100,   # メーター上のマーカー位置(%)
            'level': level,
            'fired': level is not None and level['th'] >= 20,
        })
    return meters


def drill(request):
    """下落上等（爆下げプログラム）

    暴落が来た日にパニックにならないための「毎日読む」ページ。
    数字の管理ではなく心構えの反復訓練が主目的（ユーザー要望）:
    1. スローガン（合言葉）を毎日読む
    2. 下落メーターで「いま歴史のどの位置か」を毎日見る
    3. 弾薬（現金）ゲージで確保のモチベーションを保つ
    """
    note = DrillNote.get()
    if not note.slogan:
        # 初回だけ雛形を入れる（空のテキストエリアでは何を書くべきか分からないため）
        note.slogan = DRILL_DEFAULT_SLOGAN
        note.save(update_fields=['slogan'])

    if request.method == 'POST':
        form_id = request.POST.get('form_id')
        if form_id == 'drill_note':
            note.slogan = request.POST.get('slogan', '').strip()
            note.lessons = request.POST.get('lessons', '').strip()
            note.save()
            messages.success(request, 'スローガンと教訓を保存しました。')
            return redirect('portfolio:drill')
        if form_id == 'drill_cash_target':
            try:
                note.cash_target = max(0.0, float(request.POST.get('cash_target', '') or 0))
                note.save(update_fields=['cash_target'])
                messages.success(request, '現金の目標額を保存しました。')
            except ValueError:
                messages.error(request, '目標額は数値で入力してください。')
            return redirect('portfolio:drill')

    data = build_portfolio()
    cash = data['by_class']['cash']['value']

    # 弾薬の目標額は目標ポートフォリオ（TargetAllocation）の現金比率と連動する
    # （ユーザー要望: 目標を二重に持たない）。比率が未設定のときだけ
    # DrillNote.cash_target の手動入力にフォールバックする
    cash_alloc = TargetAllocation.objects.filter(asset_class='cash').first()
    ammo_linked = bool(cash_alloc and cash_alloc.ratio > 0 and data['total'] > 0)
    if ammo_linked:
        ammo_target = data['total'] * cash_alloc.ratio / 100
    else:
        ammo_target = note.cash_target
    ammo_pct = (cash / ammo_target * 100) if ammo_target > 0 else None
    ammo_remaining = max(0.0, ammo_target - cash)

    # 支出分析で「やる」と決めた節約が、そのまま毎月の入金力になる。
    # ⚠️ ここが支出分析の出口。目的は入金力の向上で、可視化はその手段なので、
    # 「節約を決めた → 弾薬が何か月で満タンになるか」まで繋がって初めて話が閉じる。
    # spending は独立したアプリなので、未導入でも落ちないように遅延 import する。
    savings_monthly, months_to_fill = 0, None
    try:
        from spending.models import SavingsPlan
        savings_monthly = SavingsPlan.monthly_capacity()
    except Exception:      # noqa: BLE001  支出分析が無い環境でも下落上等は動くべき
        savings_monthly = 0
    if savings_monthly > 0 and ammo_remaining > 0:
        months_to_fill = int(math.ceil(ammo_remaining / savings_monthly))

    context = {
        'note': note,
        'slogans': [s for s in note.slogan.splitlines() if s.strip()],
        'meters': _drill_meters(),
        'chart': _drill_dd_chart(),
        'levels': DRILL_LEVELS,
        'meter_max': DRILL_METER_MAX,
        'evidence': DRILL_EVIDENCE,
        'episodes': DRILL_EPISODES,
        'bottom_types': DRILL_BOTTOM_TYPES,
        'bottoms': DRILL_BOTTOMS,
        'cash': cash,
        'cash_ratio': data['cash_ratio'],
        'total': data['total'],
        'ammo_pct': ammo_pct,
        'ammo_width': min(ammo_pct, 100) if ammo_pct is not None else 0,
        'ammo_target': ammo_target,
        'ammo_linked': ammo_linked,
        'ammo_ratio': cash_alloc.ratio if ammo_linked else None,
        'ammo_remaining': ammo_remaining,
        'savings_monthly': savings_monthly,
        'months_to_fill': months_to_fill,
    }
    return render(request, 'portfolio/drill.html', context)


def _group_css(account):
    """口座区分 -> 登録画面の表（積立=tsumitate・成長=growth・それ以外=other）"""
    return {'積立投資枠': 'tsumitate', '成長投資枠': 'growth'}.get(account, 'other')


def _holding_groups(holdings, diary_only, setting):
    """登録画面の保有一覧を口座区分ごとの表に分ける（上から 積立 → 成長 → 区分なし）

    区分なしの表には、日記だけで持っている銘柄と現金（期首）も入る。空の表は出さない
    （区分なしの表は日記のみ銘柄か現金があれば出す）
    """
    groups = []
    # css: 見出しの色（積立=シアン・成長=緑・区分なし=黄。2026-09-27 ユーザー指示）
    for key, css in [('積立投資枠', 'tsumitate'), ('成長投資枠', 'growth')]:
        rows = [h for h in holdings if h.account == key]
        if rows:
            groups.append({'key': key, 'label': key, 'css': css, 'rows': rows, 'count': len(rows)})
    rest = [h for h in holdings if h.account not in ('積立投資枠', '成長投資枠')]
    count = len(rest) + len(diary_only) + (1 if setting.baseline_cash else 0)
    if count:
        groups.append({'key': 'none', 'label': '区分なし（NISA以外）', 'css': 'other', 'rows': rest,
                       'count': count})
    return groups


def register(request):
    """資産の登録（棚卸し）と入出金の記録

    1ページに小フォームを並べ、hidden の form_id でどのフォームの送信か判定する。
    タブUI（JS）は後回しにして、まず全タイプを縦に並べて動くものにする。
    """
    setting = PortfolioSetting.get()
    today = date.today()

    is_inventory = request.method == 'POST' and request.POST.get('form_id') == 'crypto_inventory'
    crypto_rows, saved = inventory(request.POST if is_inventory else None)
    if saved:
        messages.success(request, f'暗号資産を{saved}件保存しました。')
        return redirect('portfolio:register')

    forms_map = {
        'stock': StockHoldingForm(),
        'fund': FundHoldingForm(),
        'metal': MetalHoldingForm(),
        'crypto': CryptoHoldingForm(),
        'cash': CashBaselineForm(initial={
            # 100000.0 のような小数表示を避ける（整数なら整数で見せる）
            'amount': (int(setting.baseline_cash)
                       if setting.baseline_cash and float(setting.baseline_cash).is_integer()
                       else setting.baseline_cash or None),
        }),
        'cashflow': CashFlowForm(initial={'date': today}),
    }

    if request.method == 'POST':
        form_id = request.POST.get('form_id')

        if form_id == 'stock':
            form = StockHoldingForm(request.POST)
            if form.is_valid():
                stock = form.cleaned_data['stock']
                Holding.objects.update_or_create(
                    stock=stock,
                    account=form.cleaned_data.get('account') or '',
                    defaults={
                        'quantity': form.cleaned_data['quantity'],
                        'avg_cost': form.cleaned_data['avg_cost'],
                        'baseline_date': today,
                        'baseline_at': timezone.now(),
                        'style': form.cleaned_data.get('style') or '',
                        # sector は触らない（自動判定に任せる。手動値があれば保持される）
                    })
                messages.success(request, f'{stock.display_code} {stock.name} を登録しました。')
                return redirect('portfolio:register')
            forms_map['stock'] = form

        elif form_id == 'fund':
            form = FundHoldingForm(request.POST)
            if form.is_valid():
                product = form.cleaned_data['product']
                Holding.objects.update_or_create(
                    product=product,
                    account=form.cleaned_data.get('account') or '',
                    defaults={
                        'quantity': form.cleaned_data['quantity'],
                        'avg_cost': form.cleaned_data['avg_cost'],
                        'baseline_date': today,
                        'baseline_at': timezone.now(),
                    })
                messages.success(request, f'{product.display_name} を登録しました。')
                return redirect('portfolio:register')
            forms_map['fund'] = form

        elif form_id == 'metal':
            form = MetalHoldingForm(request.POST)
            if form.is_valid():
                product = form.get_or_create_product()
                Holding.objects.update_or_create(
                    product=product,
                    account=form.cleaned_data.get('account') or '',
                    defaults={
                        'quantity': form.cleaned_data['quantity'],
                        'avg_cost': form.cleaned_data['avg_cost'],
                        'baseline_date': today,
                        'baseline_at': timezone.now(),
                    })
                messages.success(request, f'{product.display_name} を登録しました。')
                return redirect('portfolio:register')
            forms_map['metal'] = form

        elif form_id == 'crypto':
            form = CryptoHoldingForm(request.POST)
            if form.is_valid():
                product = form.get_or_create_product()
                # 暗号資産は NISA 対象外。登録画面で区分（例: 暗号）を付け替えた行があれば、それを上書きする
                # （区分 '' で探すと別の行ができて二重計上になる）
                existing = Holding.objects.filter(product=product).first()
                Holding.objects.update_or_create(
                    product=product,
                    account=existing.account if existing else '',
                    defaults={
                        'quantity': form.cleaned_data['quantity'],
                        # 入力は「払った合計」。円/枚に直して保存する（貴金属と同じ列で扱うため）
                        'avg_cost': form.avg_cost_per_unit(),
                        'baseline_date': today,
                        'baseline_at': timezone.now(),
                    })
                messages.success(request, f'{product.display_name} を登録しました。')
                return redirect('portfolio:register')
            forms_map['crypto'] = form

        elif form_id == 'cash':
            form = CashBaselineForm(request.POST)
            if form.is_valid():
                setting.baseline_cash = form.cleaned_data['amount']
                setting.baseline_cash_date = today
                setting.save()
                messages.success(request, '現金の期首残高を保存しました。')
                return redirect('portfolio:register')
            forms_map['cash'] = form

        elif form_id == 'cashflow':
            form = CashFlowForm(request.POST)
            if form.is_valid():
                form.save()
                messages.success(request, '入出金を記録しました。')
                return redirect('portfolio:register')
            forms_map['cashflow'] = form

        elif form_id == 'product_edit':
            product = Product.objects.filter(pk=request.POST.get('product_id')).first()
            if product:
                form = ProductEditForm(request.POST, instance=product)
                if form.is_valid():
                    form.save()
                    messages.success(request, f'{product.display_name} の商品情報を更新しました。')
                    return redirect('portfolio:register')
                messages.error(request, '商品情報の更新に失敗しました。入力を確認してください。')

        elif form_id == 'targets':
            total = 0.0
            values = {}
            for key, _label in TargetAllocation.ASSET_CLASS_CHOICES:
                try:
                    v = float(request.POST.get(f'target_{key}', '') or 0)
                except ValueError:
                    v = 0.0
                values[key] = max(0.0, v)
                total += values[key]
            for key, v in values.items():
                TargetAllocation.objects.update_or_create(
                    asset_class=key, defaults={'ratio': v})
            if abs(total - 100) < 0.01:
                messages.success(request, '目標ポートフォリオを保存しました（合計100%）。')
            else:
                messages.success(
                    request,
                    f'目標ポートフォリオを保存しました。⚠ 合計が{total:g}%です'
                    '（100%になるよう調整をおすすめします）。')
            return redirect('portfolio:register')

        elif form_id == 'link_settings':
            setting.link_diary_to_holdings = bool(request.POST.get('link_holdings'))
            setting.link_diary_to_cash = bool(request.POST.get('link_cash'))
            setting.save()
            messages.success(request, '売買日記との連動設定を保存しました。')
            return redirect('portfolio:register')

        elif form_id == 'product_delete':
            product = Product.objects.filter(pk=request.POST.get('product_id')).first()
            if product:
                if product.holdings.exists():
                    messages.error(request,
                                   f'{product.display_name} は保有登録があるため削除できません。'
                                   '先に保有行を削除してください。')
                else:
                    name = product.display_name
                    product.delete()  # 価格履歴(ProductPrice)もCASCADEで消える
                    messages.success(request, f'商品「{name}」を削除しました。')
            return redirect('portfolio:register')

        elif form_id == 'holding_edit':
            # 登録済み一覧のインライン編集（数量・取得単価・口座区分・スタイル）。
            # 保存ボタンは fetch で送り（X-Requested-With: fetch）、JSON を返して画面遷移させない
            # （2026-09-27 ユーザー要望）。JS が無いときは従来どおり messages＋リダイレクト
            is_ajax = request.headers.get('X-Requested-With') == 'fetch'
            holding = Holding.objects.filter(pk=request.POST.get('holding_id')).first()
            ok, msg = False, 'この行は見つかりませんでした（別の画面で削除された可能性があります）。'
            if holding:
                try:
                    holding.quantity = float(request.POST.get('quantity', ''))
                    holding.avg_cost = float(request.POST.get('avg_cost', ''))
                except ValueError:
                    holding = None
                    msg = '数量と取得単価は数値で入力してください。'
            if holding:
                account = request.POST.get('account', holding.account)
                if account in dict(Holding.ACCOUNT_CHOICES):
                    holding.account = account
                style = request.POST.get('style', holding.style)
                if style in dict(Holding.STYLE_CHOICES):
                    holding.style = style
                # 入力欄には日記を反映した「いま」の数量が出ている。保存＝その時点の棚卸し
                # なので、ここまでの日記は数量に含まれたとみなす（二重計上の防止）
                holding.baseline_date = today
                holding.baseline_at = timezone.now()
                from django.db import IntegrityError
                try:
                    holding.save()
                    ok, msg = True, f'{holding} を更新しました。'
                except IntegrityError:
                    msg = ('同じ銘柄・同じ口座区分の行が既にあります。片方を削除するか、'
                           '既存の行の数量を編集してください。')
            if is_ajax:
                from django.http import JsonResponse
                data = {'ok': ok, 'message': msg}
                if ok:
                    data.update({
                        'group': _group_css(holding.account),
                        'date': f'{today.year}/{today.month}/{today.day}',
                    })
                return JsonResponse(data, status=200 if ok else 400)
            (messages.success if ok else messages.error)(request, msg)
            return redirect('portfolio:register')

        elif form_id == 'holding_adopt':
            # 日記だけで持っている銘柄（登録画面に行が無い）を、その場の数量で棚卸しに加える
            from japan_kabu.models import Stock
            stock = Stock.objects.filter(code=request.POST.get('stock_code', '')).first()
            try:
                quantity = float(request.POST.get('quantity', ''))
                avg_cost = float(request.POST.get('avg_cost', ''))
            except ValueError:
                stock = None
            if stock and not Holding.objects.filter(stock=stock).exists():
                account = request.POST.get('account', '')
                style = request.POST.get('style', '')
                Holding.objects.create(
                    stock=stock, quantity=quantity, avg_cost=avg_cost,
                    account=account if account in dict(Holding.ACCOUNT_CHOICES) else '',
                    style=style if style in dict(Holding.STYLE_CHOICES) else '',
                    baseline_date=today, baseline_at=timezone.now())
                messages.success(request, f'{stock.display_code} {stock.name} を登録しました。')
            else:
                messages.error(request, '登録できませんでした（数量・取得単価を確認してください）。')
            return redirect('portfolio:register')

        elif form_id == 'holding_delete':
            holding = Holding.objects.filter(pk=request.POST.get('holding_id')).first()
            if holding:
                name = str(holding)
                holding.delete()
                messages.success(request, f'{name} を削除しました。')
            return redirect('portfolio:register')

    holdings = list(Holding.objects
                    .select_related('stock', 'product')
                    .order_by('id'))
    # 登録画面は日記に従属する: 数量・取得単価は日記を反映した「いま」の値を出す
    current, diary_only = register_current_values(holdings, setting)
    for h in holdings:
        h.cur = current[h.pk]
    recent_flows = CashFlow.objects.all()[:5]

    # 目標ポートフォリオ入力フォームの現在値（未設定の分類は空欄）
    target_values = {t.asset_class: t.ratio for t in TargetAllocation.objects.all()}
    target_fields = [
        {'key': key, 'label': label, 'value': target_values.get(key, '')}
        for key, label in TargetAllocation.ASSET_CLASS_CHOICES
    ]
    target_total = sum(target_values.values())

    fund_products = list(Product.objects.filter(category='fund'))
    # 商品情報の編集フォーム（ISIN・協会コードを後から追記して自動取得へ乗せる）
    product_edit_forms = [(p, ProductEditForm(instance=p)) for p in fund_products]

    context = {
        'crypto_rows': crypto_rows, 'inventory_error': is_inventory,
        'forms': forms_map,
        'holdings': holdings,
        'diary_only': diary_only,
        'holding_count': len(holdings) + len(diary_only),
        'holding_groups': _holding_groups(holdings, diary_only, setting),
        'account_choices': Holding.ACCOUNT_CHOICES,
        'style_choices': Holding.STYLE_CHOICES,
        'recent_flows': recent_flows,
        'setting': setting,
        # 商品が0件のときは「登録済みから選ぶ」プルダウンを出さない
        # （空のプルダウンが先頭にあると初回登録の導線が分からなくなるため）
        'has_fund_products': bool(fund_products),
        'product_edit_forms': product_edit_forms,
        'target_fields': target_fields,
        'target_total': target_total,
    }
    return render(request, 'portfolio/register.html', context)


def dividends(request):
    """配当金ページ（2026-09-27）: 投資スタイル「配当狙い」の保有株だけの配当・支払状況。
    POST form_id=refresh で update_dividends をその場で実行（対象は数銘柄なので数秒〜十数秒）"""
    from django.core.management import call_command

    from . import dividends as D
    from .services import current_stock_holdings, latest_fx_rate

    if request.method == 'POST' and request.POST.get('form_id') == 'refresh':
        try:
            call_command('update_dividends')
            messages.success(request, '配当情報を更新しました。')
        except Exception as e:   # noqa: BLE001
            messages.error(request, f'更新に失敗: {e}')
        return redirect('portfolio:dividends')
    rows, _ = current_stock_holdings()
    fx, fx_date = latest_fx_rate()
    data = D.build(rows, fx)
    data['fx_date'] = fx_date
    data['style_name'] = D.DIV_STYLE
    return render(request, 'portfolio/dividends.html', data)


# ── 棚卸し用CSV書き出し（2026-12-18 ユーザー依頼） ──
# 証券会社の保有・取引履歴CSVと突き合わせるため、サイト側の登録内容を
# そのままCSVで出す。読み取り専用で、データは一切変更しない。
import csv as _csv

from django.contrib.auth.decorators import login_required as _login_required
from django.http import HttpResponse as _HttpResponse


def _csv_response(filename, header, rows):
    resp = _HttpResponse(content_type='text/csv; charset=utf-8')
    resp['Content-Disposition'] = f'attachment; filename="{filename}"'
    resp.write('\ufeff')  # Excelで開いても文字化けしないようBOM付き
    writer = _csv.writer(resp)
    writer.writerow(header)
    writer.writerows(rows)
    return resp


@_login_required
def export_holdings_csv(request):
    """保有（棚卸し登録）＋現金の書き出し。数量・単価は日記反映後の「いま」の値も併記する。"""
    from .services import cash_balance

    setting = PortfolioSetting.get()
    holdings = list(Holding.objects.select_related('stock', 'product'))
    values, diary_only = register_current_values(holdings, setting)
    rows = []
    for h in holdings:
        if h.stock_id:
            kind = '国内株式' if h.stock.country == 'JP' else '米国株式'
            code, name = h.stock.display_code, h.stock.name
        else:
            kind = h.product.get_category_display()
            code, name = '', h.product.name
        v = values.get(h.pk, {})
        rows.append([kind, code, name, h.account, h.quantity, h.avg_cost,
                     v.get('quantity', h.quantity), v.get('avg_cost', h.avg_cost),
                     h.baseline_date, h.sector, h.style])
    for d in diary_only:
        s = d['stock']
        kind = '国内株式' if s.country == 'JP' else '米国株式'
        rows.append([kind, s.display_code, s.name, '(日記のみ)', 0, 0,
                     d['quantity'], d['avg_cost'], '', '', ''])
    rows.append(['現金', '', '現金残高（導出値）', '', cash_balance(setting), '',
                 '', '', setting.baseline_cash_date or '', '', ''])
    for f in CashFlow.objects.order_by('date', 'id'):
        rows.append(['入出金', '', f.get_kind_display(), '', f.signed_amount, '',
                     '', '', f.date, '', f.memo])
    stamp = timezone.localdate().strftime('%Y%m%d')
    return _csv_response(
        f'site_holdings_{stamp}.csv',
        ['種別', 'コード', '銘柄名', '口座区分', '棚卸し数量', '棚卸し平均取得単価',
         '現在数量（日記反映）', '現在平均取得単価（日記反映）', '棚卸し日/日付',
         'セクター', 'スタイル/メモ'],
        rows)


@_login_required
def export_diary_csv(request):
    """売買日記の全件書き出し（古い順）。"""
    from diary.models import DiaryEntry

    rows = []
    for e in DiaryEntry.objects.order_by('recorded_at', 'id'):
        rows.append([
            timezone.localtime(e.recorded_at).strftime('%Y-%m-%d %H:%M'),
            e.stock_code, e.stock_name, e.get_action_display(), e.shares,
            e.price, e.strategy, e.tags, e.mood, e.reason, e.impression,
            e.sell_kind, e.rule_followed, e.review_result, e.review_note,
        ])
    stamp = timezone.localdate().strftime('%Y%m%d')
    return _csv_response(
        f'site_diary_{stamp}.csv',
        ['日時', 'コード', '銘柄名', '売買', '株数', '価格', '戦略', 'タグ',
         '心理', '理由', '感想', '売り分類', 'ルール順守', '振り返り評価', '振り返り'],
        rows)


# ── 棚卸し修正CSVの取り込み（2026-12-18 ユーザー依頼） ──
# 証券会社CSVを正として作った修正値リストを取り込み、プレビュー確認後に反映する。
# 反映前に保有・現金設定のバックアップJSONをサーバーの data/backups/ に残す。
import io as _io
import json as _json
import os as _os

from django.conf import settings as _settings
from django.db import transaction as _transaction
from django.shortcuts import redirect as _redirect, render as _render


def _parse_fix_csv(uploaded):
    text = uploaded.read().decode('utf-8-sig')
    rows = []
    for r in _csv.DictReader(_io.StringIO(text)):
        if r.get('操作') == '変更なし':
            continue
        if r.get('口座区分') == '(日記のみ)':
            continue  # 日記のみの行は触らない
        if r.get('口座区分') == 'Moo' and r.get('操作') == '要確認':
            continue  # 楽天CSVの対象外口座は、明示的な登録行以外触らない
        rows.append({
            'action': r['操作'], 'kind': r['種別'], 'code': r['コード'],
            'name': r['銘柄名'], 'account': r['口座区分'],
            'qty': float(r['設定する数量']),
            'avg': float(r['設定する平均取得単価']) if r['設定する平均取得単価'] else None,
        })
    return rows


@_login_required
def import_fix_csv(request):
    if request.method == 'POST' and request.POST.get('apply'):
        rows = request.session.pop('fix_rows', None)
        if not rows:
            messages.error(request, 'プレビューが切れています。もう一度CSVを選んでください。')
            return _redirect('portfolio:import_fix')
        from japan_kabu.models import Stock
        from .models import Product

        backup_dir = _os.path.join(_settings.BASE_DIR, 'data', 'backups')
        _os.makedirs(backup_dir, exist_ok=True)
        stamp = timezone.localtime().strftime('%Y%m%d_%H%M%S')
        setting = PortfolioSetting.get()
        backup = {
            'holdings': list(Holding.objects.values(
                'stock_id', 'product_id', 'account', 'quantity', 'avg_cost',
                'baseline_date')),
            'baseline_cash': setting.baseline_cash,
            'baseline_cash_date': str(setting.baseline_cash_date),
        }
        with open(_os.path.join(backup_dir, f'holdings_before_fix_{stamp}.json'),
                  'w', encoding='utf-8') as f:
            _json.dump(backup, f, ensure_ascii=False, default=str)

        today = timezone.localdate()
        now = timezone.now()
        applied = 0
        with _transaction.atomic():
            for r in rows:
                if r['kind'] == '現金':
                    setting.baseline_cash = r['qty']
                    setting.baseline_cash_date = today
                    setting.save()
                    applied += 1
                    continue
                if r['kind'] == '投資信託':
                    product = Product.objects.filter(name=r['name']).first()
                    if product is None:
                        continue
                    holding, _ = Holding.objects.get_or_create(
                        product=product, account=r['account'],
                        defaults={'quantity': 0, 'avg_cost': 0,
                                  'baseline_date': today})
                else:
                    code = r['code'].strip().upper()
                    if len(code) == 4 and code[0].isdigit():
                        stock = Stock.objects.filter(
                            code=code + '0', country='JP').first()
                    else:
                        stock = Stock.objects.filter(
                            code=f'US-{code}', country='US').first()
                    if stock is None:
                        continue
                    holding, _ = Holding.objects.get_or_create(
                        stock=stock, account=r['account'],
                        defaults={'quantity': 0, 'avg_cost': 0,
                                  'baseline_date': today})
                holding.quantity = r['qty']
                if r['avg'] is not None:
                    holding.avg_cost = r['avg']
                holding.baseline_date = today
                holding.baseline_at = now
                holding.save()
                applied += 1
        messages.success(
            request,
            f'棚卸し修正を{applied}件反映しました（バックアップ: holdings_before_fix_{stamp}.json）。')
        return _redirect('portfolio:register')

    rows = None
    if request.method == 'POST' and request.FILES.get('csv'):
        try:
            rows = _parse_fix_csv(request.FILES['csv'])
            request.session['fix_rows'] = rows
        except Exception as e:
            messages.error(request, f'CSVを読めませんでした: {e}')
    return _render(request, 'portfolio/import_fix.html', {'rows': rows})


# ── 個別株の見直し（2026-12-18 ユーザー依頼） ──
# 対象は個別株（米国株・日本株）のみ。インデックス・金銀・暗号資産は出さない。
# 配当狙い以外: 初回保有日からの保有期間と含み損益率。1年以上保有して含み損なら色を付ける。
# 配当狙い: 株価損益ではなく利回り（取得単価ベース主・現在値ベース従）だけを見る。
@_login_required
def review(request):
    from datetime import date as _date

    from django.db.models import Min as _Min

    from diary.models import DiaryEntry

    from . import dividends as _D
    from .services import (current_stock_holdings, latest_fx_rate,
                           register_current_values)

    if request.method == 'POST' and request.POST.get('form_id') == 'first_date':
        code = request.POST.get('stock_code', '')
        raw = request.POST.get('first_acquired_date', '')
        try:
            value = _date.fromisoformat(raw) if raw else None
        except ValueError:
            value = None
        Holding.objects.filter(stock_id=code).update(first_acquired_date=value)
        messages.success(request, '初回保有日を保存しました。')
        return _redirect('portfolio:review')

    rows, _ = current_stock_holdings()
    fx, _fx_date = latest_fx_rate()
    div = {i['stock'].code: i for i in _D.build(rows, fx)['items']}
    diary_first = {
        r['stock_code']: r['first']
        for r in DiaryEntry.objects.filter(action='buy')
        .values('stock_code').annotate(first=_Min('recorded_at'))
    }
    manual_first = {}
    for h in Holding.objects.filter(stock__isnull=False,
                                    first_acquired_date__isnull=False):
        cur = manual_first.get(h.stock_id)
        if cur is None or h.first_acquired_date < cur:
            manual_first[h.stock_id] = h.first_acquired_date

    # NISA枠（楽天）と課税枠（moomoo・SBI）を分けるため、銘柄合算ではなく保有行単位で作る
    # （2026-12-18 ユーザー指示。楽天の個別株はNISA、moomoo・SBIは課税枠）
    holdings = list(Holding.objects.filter(stock__isnull=False).select_related('stock'))
    values, diary_only = register_current_values(holdings)
    account_label = {'積立投資枠': '楽天NISA・積立', '成長投資枠': '楽天NISA・成長',
                     'Moo': 'moomoo・課税', 'SBI': 'SBI・課税', '楽天': '楽天・課税'}
    raw_rows = []
    for h in holdings:
        v = values[h.pk]
        if v['quantity'] <= 0:
            continue
        raw_rows.append({'stock': h.stock, 'quantity': v['quantity'],
                         'avg_cost': v['avg_cost'], 'style': h.style or '',
                         'account': h.account,
                         'account_label': account_label.get(h.account, h.account or '口座未設定'),
                         'frame': 'nisa' if h.account in _D.NISA_ACCOUNTS else
                                  ('taxable' if h.account in ('Moo', 'SBI', '楽天') else 'unknown')})
    for d in diary_only:
        raw_rows.append({'stock': d['stock'], 'quantity': d['quantity'],
                         'avg_cost': d['avg_cost'], 'style': '', 'account': '',
                         'account_label': '日記のみ・口座未設定', 'frame': 'unknown'})

    today = timezone.localdate()
    items = []
    for r in raw_rows:
        s = r['stock']
        if s is None:
            continue
        first = manual_first.get(s.code)
        source = '手入力' if first else ''
        if first is None:
            d = diary_first.get(s.display_code) or diary_first.get(s.code)
            if d:
                first = timezone.localtime(d).date()
                source = '日記'
        days = (today - first).days if first else None
        if days is None:
            period = '不明'
        elif days < 31:
            period = f'{days}日'
        elif days < 365:
            period = f'{days // 30}か月'
        else:
            period = f'{days // 365}年{(days % 365) // 30}か月'
        pnl_pct = None
        pnl_jpy = None
        if s.close and r['avg_cost']:
            pnl_pct = (s.close / r['avg_cost'] - 1) * 100
            rate = fx if (s.country == 'US' and fx) else 1.0
            pnl_jpy = (s.close - r['avg_cost']) * r['quantity'] * rate
        is_div = r.get('style') == _D.DIV_STYLE
        items.append({
            'stock': s, 'quantity': r['quantity'], 'avg_cost': r['avg_cost'],
            'style': r.get('style') or '', 'first': first, 'source': source,
            'period': period, 'days': days, 'pnl_pct': pnl_pct, 'pnl_jpy': pnl_jpy,
            'is_div': is_div, 'div': div.get(s.code),
            'account_label': r['account_label'], 'frame': r['frame'],
            'stale': (not is_div and days is not None and days >= 365
                      and pnl_pct is not None and pnl_pct < 0),
        })
    # 配当狙いと売却益狙い（配当狙い以外）は分けて表示し、どちらも金額の大きい順（降順）に並べる。
    # 率だけだと少額銘柄が最下位に居座って判断に資さないため金額ベース（2026-12-18 ユーザー指示）。
    # 売却益=含み損益額（円）、配当=年間受取見込み（税引後・円）。棒はグループ内最大金額比
    for i in items:
        d = i['div']
        if d and d.get('dps'):
            s = i['stock']
            tax = _D.TAX[(s.country if s.country in ('JP', 'US') else 'US',
                          i['frame'] == 'nisa')]
            rate = fx if (s.country == 'US' and fx) else 1.0
            i['annual_net_jpy'] = d['dps'] * i['quantity'] * rate * (1 - tax)
            i['yield_cost'] = (d['dps'] / i['avg_cost'] * 100) if i['avg_cost'] else None
        else:
            i['annual_net_jpy'] = None
            i['yield_cost'] = None

    def section(is_div, frame):
        sel = [i for i in items if i['is_div'] == is_div and i['frame'] == frame]
        key = (lambda x: -(x['annual_net_jpy'] or 0)) if is_div else \
              (lambda x: -(x['pnl_jpy'] if x['pnl_jpy'] is not None else -1e18))
        sel.sort(key=key)
        mx = max((abs((i['annual_net_jpy'] if is_div else i['pnl_jpy']) or 0)
                  for i in sel), default=0) or 1
        for i in sel:
            v = i['annual_net_jpy'] if is_div else i['pnl_jpy']
            i['bar'] = abs(v) / mx * 100 if v is not None else 0
        return sel

    sections = [
        {'kind': 'gain', 'frame': 'nisa', 'title': '売却益狙い',
         'frame_label': 'NISA枠（楽天証券）', 'items': section(False, 'nisa')},
        {'kind': 'gain', 'frame': 'taxable', 'title': '売却益狙い',
         'frame_label': '課税枠（moomoo・SBI）', 'items': section(False, 'taxable')},
        {'kind': 'div', 'frame': 'nisa', 'title': '配当狙い',
         'frame_label': 'NISA枠（楽天証券）', 'items': section(True, 'nisa')},
        {'kind': 'div', 'frame': 'taxable', 'title': '配当狙い',
         'frame_label': '課税枠（moomoo・SBI）', 'items': section(True, 'taxable')},
    ]
    unknown = section(False, 'unknown') + section(True, 'unknown')
    if unknown:
        sections.append({'kind': 'gain', 'frame': 'unknown', 'title': '口座未設定',
                         'frame_label': '資産登録で口座区分を設定してください',
                         'items': unknown})
    return _render(request, 'portfolio/review.html', {'sections': sections})
