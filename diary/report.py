"""短期トレード・練習の「心情ログ」印刷用レポート（2026-12-12 ユーザー要望）。

全取引について、ローソク足と、購入時の想定 → その後の心情（時系列）→ 売却時の復習 → 振り返り を
1銘柄1ページで並べる。各コメントには「書いた時点の直近終値・建値比・前回コメントからの値動き」を
添えて、上昇／下落の局面で感情・判断がどう動いたかを紙の上で突き合わせられるようにする。

PDF はサーバーで作らない（依存を増やさない）。印刷用に整えた HTML をブラウザの「印刷 → PDF に保存」で出す。
⚠️ 実データ（contra）と練習（practice）は混ぜない（strategy で必ず絞る）
"""
from __future__ import annotations

from bisect import bisect_right
from datetime import date

from django.utils import timezone

from . import contra as C
from .models import ContraSetting, Trade

STRATEGIES = {'contra': '短期トレード', 'practice': '練習'}
STATUSES = {'all': 'すべて', 'closed': '決済済みのみ', 'open': '保有中のみ'}


def _note_date(n, t: Trade) -> date:
    return t.entry_date if n.at_entry else timezone.localtime(n.created_at).date()


def _price_at(bar_dates: list[date], bars: list[dict], d: date) -> dict | None:
    """d 以前で一番新しい日足（コメントを書いた時点で見えていた終値）"""
    i = bisect_right(bar_dates, d)
    return bars[i - 1] if i else None


def _feeling_rows(t: Trade, feelings: list, bars: list[dict]) -> list[dict]:
    """心情1件ごとに、その時点の値動きを添える"""
    held = [b for b in bars if b['date'] >= t.entry_date and b['close'] is not None]
    dates = [b['date'] for b in held]
    rows, prev_close = [], t.entry_price
    for no, n in enumerate(feelings, start=1):
        d = _note_date(n, t)
        b = _price_at(dates, held, d)
        close = b['close'] if b else None
        pct = (close / t.entry_price - 1) * 100 if close else None
        move = (close / prev_close - 1) * 100 if (close and prev_close) else None
        if pct is None:
            phase = ''
        elif pct >= 0:
            phase = 'gain'
        else:
            phase = 'loss'
        rows.append({'no': no, 'n': n, 'date': d, 'day': (d - t.entry_date).days,
                     'bar_date': b['date'] if b else None, 'close': close, 'pct': pct, 'move': move,
                     'phase': phase, 'after_exit': bool(t.exit_date and d > t.exit_date)})
        if close:
            prev_close = close
    return rows


def _reviews(t: Trade) -> list[dict]:
    """売買日記側の振り返り（買い・売りの日記に追記したもの）"""
    out = []
    for label, e in (('買い', t.entry_diary), ('売り', t.exit_diary)):
        if not e:
            continue
        for r in e.reviews.all():
            out.append({'side': label, 'when': timezone.localtime(r.created_at),
                        'result': r.get_result_display() if r.result else '', 'note': r.note})
    return sorted(out, key=lambda r: r['when'])


def build(strategy: str = 'contra', status: str = 'all') -> dict:
    strategy = strategy if strategy in STRATEGIES else 'contra'
    status = status if status in STATUSES else 'all'
    setting = ContraSetting.get(strategy)
    qs = Trade.objects.filter(strategy=strategy).select_related('entry_diary', 'exit_diary')
    if status == 'closed':
        qs = qs.filter(exit_date__isnull=False)
    elif status == 'open':
        qs = qs.filter(exit_date__isnull=True)
    trades = list(qs.order_by('entry_date', 'id'))   # 古い順（時間の流れで読む）

    items = []
    sum_gain = sum_loss = 0
    for t in trades:
        bars = list(t.bars.order_by('date').values('date', 'open', 'high', 'low', 'close'))
        closed = t.exit_date is not None
        chart = C.review_candles(t, bars) if closed else C.candles(t, bars)
        notes = C.timeline(t)
        entry_notes, feelings = C.split_notes(notes)
        C.chart_overlay(t, chart, feelings)
        frows = _feeling_rows(t, feelings, bars)
        sum_gain += sum(1 for r in frows if r['phase'] == 'gain')
        sum_loss += sum(1 for r in frows if r['phase'] == 'loss')
        if closed:
            pct = t.pnl_pct_net(setting.cost_pct)
        else:
            last = next((b for b in reversed(bars) if b['date'] >= t.entry_date and b['close']), None)
            pct = (last['close'] / t.entry_price - 1) * 100 if last else None
        e = t.entry_diary
        reasons = ([x.strip() for x in e.reason.splitlines() if x.strip()] if e else C.reasons_of(t))
        items.append({
            't': t, 'closed': closed, 'pct': pct, 'unit': '$' if t.currency == 'USD' else '円',
            'chart': chart, 'entry_notes': entry_notes, 'reasons': reasons,
            'feelings': frows, 'reviews': _reviews(t),
            'n_gain': sum(1 for r in frows if r['phase'] == 'gain'),
            'n_loss': sum(1 for r in frows if r['phase'] == 'loss'),
        })

    closed_items = [i for i in items if i['closed'] and i['pct'] is not None]
    return {
        'strategy': strategy, 'strategy_label': STRATEGIES[strategy],
        'status': status, 'status_label': STATUSES[status],
        'strategies': STRATEGIES, 'statuses': STATUSES,
        'items': items, 'generated': timezone.localtime(),
        'summary': {
            'n': len(items), 'closed': len(closed_items), 'open': len(items) - len(closed_items),
            'wins': sum(1 for i in closed_items if i['pct'] > 0),
            'losses': sum(1 for i in closed_items if i['pct'] <= 0),
            'notes': sum(len(i['feelings']) for i in items),
            'notes_gain': sum_gain, 'notes_loss': sum_loss,
            'first': trades[0].entry_date if trades else None,
            'last': max((t.exit_date or timezone.localdate()) for t in trades) if trades else None,
        },
        'cost_pct': setting.cost_pct,
    }
