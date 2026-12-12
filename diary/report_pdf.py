"""心情ログを PDF ファイルとして生成する（2026-12-12 ユーザー要望「ウェブ上のボタンで PDF を出力」）。

データの組み立ては report.build()（印刷用 HTML ページと共通）。ここは見た目だけ。
- ライブラリは reportlab（純 Python・システムライブラリ不要）
- 日本語は同梱の IPAex ゴシック（diary/fonts/ipaexg.ttf・IPA フォントライセンス）を埋め込む（サブセット化されるので PDF は小さい）。
  ⚠️ reportlab 内蔵の CID フォント（HeiseiKakuGo）は埋め込まれず、閲覧環境によって文字化けするので使わない
- A4 縦。1ページ目に一覧、以降は1銘柄1ページ（長い銘柄は次ページへ続く）
"""
from __future__ import annotations

import io
from pathlib import Path

from reportlab.graphics.shapes import Circle, Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)
from xml.sax.saxutils import escape

FONT = 'IPAexGothic'
_FONT_PATH = Path(__file__).resolve().parent / 'fonts' / 'ipaexg.ttf'

GREEN = colors.HexColor('#127a3a')
RED = colors.HexColor('#c62828')
GRAY = colors.HexColor('#57606a')
LIGHT = colors.HexColor('#d0d7de')
PURPLE = colors.HexColor('#6f42c1')
BLUE = colors.HexColor('#0969da')

PAGE_W, PAGE_H = A4
MARGIN_X, MARGIN_Y = 12 * mm, 12 * mm
CONTENT_W = PAGE_W - 2 * MARGIN_X


def _font():
    if FONT not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(FONT, str(_FONT_PATH)))
        # 太字の書体は無いので <b> も同じ書体に割り当てる（割り当てが無いと <b> で例外になる）
        from reportlab.lib.fonts import addMapping
        for bold in (0, 1):
            for italic in (0, 1):
                addMapping(FONT, bold, italic, FONT)


def _styles():
    base = ParagraphStyle('base', fontName=FONT, fontSize=9.5, leading=14, wordWrap='CJK')
    return {
        'base': base,
        'small': ParagraphStyle('small', parent=base, fontSize=8, leading=11, textColor=GRAY),
        'h1': ParagraphStyle('h1', parent=base, fontSize=18, leading=24),
        'h2': ParagraphStyle('h2', parent=base, fontSize=14, leading=19),
        'h3': ParagraphStyle('h3', parent=base, fontSize=10.5, leading=15, spaceBefore=6, spaceAfter=2,
                             textColor=colors.HexColor('#1f2328')),
        'cell': ParagraphStyle('cell', parent=base, fontSize=8.5, leading=12),
        'cellr': ParagraphStyle('cellr', parent=base, fontSize=8.5, leading=12, alignment=TA_RIGHT),
        'text': ParagraphStyle('text', parent=base, fontSize=9.5, leading=14),
    }


def _p(text, style) -> Paragraph:
    return Paragraph(text, style)


def _t(s) -> str:
    """本文のエスケープ（改行は <br/>）。フォントに無い文字（絵文字など）は □ になって読みにくいので落とす"""
    cmap = pdfmetrics.getFont(FONT).face.charToGlyph
    s = ''.join(ch for ch in (s or '') if ch in '\n\t' or ord(ch) in cmap)
    return escape(s).replace('\n', '<br/>')


def _pct(v, digits=1, sign=True) -> str:
    if v is None:
        return '—'
    s = f'{v:+.{digits}f}%' if sign else f'{v:.{digits}f}%'
    return s.replace('-', '−')


def _color_pct(v, text=None) -> str:
    text = text if text is not None else _pct(v)
    if v is None or v == 0:
        return text
    return f'<font color="{"#127a3a" if v > 0 else "#c62828"}">{text}</font>'


def _money(unit: str, v) -> str:
    if v is None:
        return '—'
    return f'${v:,.2f}' if unit == '$' else f'{v:,.2f}円'


def _md(d) -> str:
    return f'{d.month}/{d.day}' if d else '—'


def _ymd(d) -> str:
    return f'{d.year}/{d.month}/{d.day}' if d else '—'


# ---- チャート（report.build が作った座標をそのまま縮尺して描く） -------------------------------
def _chart(c: dict, width: float, height: float = 52 * mm) -> Drawing:
    top_pad, bottom_pad = 14, 12          # 上=心情の番号、下=日付
    d = Drawing(width, height + top_pad + bottom_pad)
    sx = width / c['W']
    sy = height / c['H']

    def X(v):
        return v * sx

    def Y(v):                               # SVG 座標（上が0）→ PDF 座標（下が0）
        return bottom_pad + height - v * sy

    d.add(Rect(0, bottom_pad, width, height, strokeColor=LIGHT, fillColor=None, strokeWidth=0.6))
    if c.get('x0'):
        d.add(Rect(0, bottom_pad, X(c['x0']), height, strokeColor=None, fillColor=colors.HexColor('#f3f4f6')))
    if c.get('exit_x') is not None:
        d.add(Rect(X(c['exit_x']), bottom_pad, X(c['after_w']), height, strokeColor=None,
                   fillColor=colors.HexColor('#eef4fc')))
    d.add(Line(0, Y(c['target_y']), width, Y(c['target_y']), strokeColor=GREEN, strokeWidth=0.8))
    d.add(Line(0, Y(c['stop_y']), width, Y(c['stop_y']), strokeColor=RED, strokeWidth=0.8))
    d.add(Line(0, Y(c['entry_y']), width, Y(c['entry_y']), strokeColor=colors.black, strokeWidth=0.6,
               strokeDashArray=[3, 2]))
    if c.get('x0'):
        d.add(Line(X(c['x0']), bottom_pad, X(c['x0']), bottom_pad + height, strokeColor=GRAY,
                   strokeWidth=0.5, strokeDashArray=[1.5, 1.5]))
    for k in c['items']:
        col = colors.HexColor('#2da44e') if k['up'] else colors.HexColor('#cf222e')
        if k.get('after') or k.get('before'):
            col = colors.Color(col.red, col.green, col.blue, alpha=0.35)
        d.add(Line(X(k['cx']), Y(k['hi']), X(k['cx']), Y(k['lo']), strokeColor=col, strokeWidth=0.6))
        bh = max(0.6, k['body_h'] * sy)
        d.add(Rect(X(k['x']), Y(k['body_y']) - bh, max(0.8, X(k['w'])), bh, strokeColor=None, fillColor=col))
    if c.get('exit_x') is not None:
        d.add(Line(X(c['exit_x']), bottom_pad, X(c['exit_x']), bottom_pad + height, strokeColor=BLUE, strokeWidth=1.1))
    for dt in c.get('dates', []):
        x = width * dt['pos'] / 100
        anchor = 'end' if dt['pos'] > 96 else ('start' if dt['pos'] < 3 else 'middle')
        d.add(String(x, 2, dt['label'], fontName=FONT, fontSize=6.5, fillColor=GRAY, textAnchor=anchor))
    for m in c.get('marks', []):
        x = max(5, min(width - 5, width * m['pos'] / 100))
        y = bottom_pad + height + 7 + m['stack'] * 0      # 同じ日は横にずらす（縦は余白が無い）
        x += m['stack'] * 10
        d.add(Circle(x, y, 5, fillColor=PURPLE, strokeColor=None))
        d.add(String(x, y - 2.3, str(m['no']), fontName=FONT, fontSize=6.5, fillColor=colors.white,
                     textAnchor='middle'))
    return d


def _table(rows, widths, style_cmds) -> Table:
    t = Table(rows, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([('FONTNAME', (0, 0), (-1, -1), FONT), ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                           ('TOPPADDING', (0, 0), (-1, -1), 2.5), ('BOTTOMPADDING', (0, 0), (-1, -1), 2.5),
                           ('LEFTPADDING', (0, 0), (-1, -1), 3), ('RIGHTPADDING', (0, 0), (-1, -1), 3)]
                          + style_cmds))
    return t


def _boxed(flowables, bg, bar) -> Table:
    t = Table([[flowables]], colWidths=[CONTENT_W])
    t.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), bg), ('LINEBEFORE', (0, 0), (0, -1), 2.5, bar),
                           ('LEFTPADDING', (0, 0), (-1, -1), 8), ('RIGHTPADDING', (0, 0), (-1, -1), 6),
                           ('TOPPADDING', (0, 0), (-1, -1), 4), ('BOTTOMPADDING', (0, 0), (-1, -1), 5)]))
    return t


# ---- ページ ---------------------------------------------------------------------------------
def _cover(ctx, S) -> list:
    sm = ctx['summary']
    out = [_p(f'心情ログ — {escape(ctx["strategy_label"])}', S['h1']),
           _p(f'{ctx["status_label"]}・{_ymd(sm["first"])} 〜 {_ymd(sm["last"])}・出力 '
              f'{ctx["generated"]:%Y/%m/%d %H:%M}', S['small']), Spacer(1, 6)]
    kpi = [[_p(f'<font size="8" color="#57606a">取引</font><br/><font size="15">{sm["n"]}</font> 件<br/>'
               f'<font size="7.5" color="#57606a">決済 {sm["closed"]}・保有中 {sm["open"]}</font>', S['base']),
            _p(f'<font size="8" color="#57606a">勝ち／負け</font><br/><font size="15">{sm["wins"]} / {sm["losses"]}</font><br/>'
               f'<font size="7.5" color="#57606a">コスト込み損益の符号</font>', S['base']),
            _p(f'<font size="8" color="#57606a">心情の記録</font><br/><font size="15">{sm["notes"]}</font> 件<br/>'
               f'<font size="7.5" color="#57606a">含み益のとき {sm["notes_gain"]}・含み損のとき {sm["notes_loss"]}</font>',
               S['base'])]]
    kt = Table(kpi, colWidths=[CONTENT_W / 3] * 3)
    kt.setStyle(TableStyle([('BOX', (0, 0), (0, 0), 0.6, LIGHT), ('BOX', (1, 0), (1, 0), 0.6, LIGHT),
                            ('BOX', (2, 0), (2, 0), 0.6, LIGHT), ('TOPPADDING', (0, 0), (-1, -1), 5),
                            ('BOTTOMPADDING', (0, 0), (-1, -1), 6)]))
    out += [kt, Spacer(1, 10)]
    rows = [[_p(h, S['cell']) for h in ('#', '銘柄', '取得 → 決済', '日数', '結果')]
            + [_p('損益', S['cellr']), _p('心情', S['cellr'])]]
    for i, it in enumerate(ctx['items'], start=1):
        t = it['t']
        rows.append([_p(str(i), S['cell']), _p(f'<b>{escape(t.ticker)}</b> {escape(t.stock_name[:22])}', S['cell']),
                     _p(f'{_ymd(t.entry_date)} → {_md(t.exit_date) if it["closed"] else "保有中"}', S['cell']),
                     _p(f'{t.days_held}日', S['cell']),
                     _p(t.get_exit_reason_display() if it['closed'] else '—', S['cell']),
                     _p(_color_pct(it['pct']), S['cellr']), _p(f'{len(it["feelings"])}件', S['cellr'])])
    if len(rows) == 1:
        rows.append([_p('該当する取引がありません。', S['cell'])] + [''] * 6)
    w = CONTENT_W
    out.append(_table(rows, [w * .05, w * .33, w * .22, w * .08, w * .12, w * .11, w * .09],
                      [('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#f6f8fa')),
                       ('LINEBELOW', (0, 0), (-1, -1), 0.4, colors.HexColor('#e1e4e8'))]))
    out += [Spacer(1, 6), _p(
        f'損益は決済済みがコスト込み（片道 {ctx["cost_pct"]}%×往復）、保有中は最新の終値での含み損益。'
        '心情の「その時の株価」は、コメントを書いた日以前で最新の日足の終値（米国株は日本時間の夜に書くと前営業日の終値）。'
        '「前回から」は1つ前の心情を書いた時点（1件目は取得価格）からの値動き。', S['small'])]
    return out


def _trade(no, it, S) -> list:
    t, unit, c = it['t'], it['unit'], it['chart']
    res = (t.get_exit_reason_display() if it['closed'] else '保有中') + ' ' + _pct(it['pct'])
    head = Table([[_p(f'<font color="#8c959f" size="11">#{no}</font> <b>{escape(t.ticker)}</b> '
                      f'<font size="11">{escape(t.stock_name)}</font>', S['h2']),
                   _p(_color_pct(it['pct'], res), ParagraphStyle('r', parent=S['h2'], alignment=TA_RIGHT))]],
                 colWidths=[CONTENT_W * .68, CONTENT_W * .32])
    head.setStyle(TableStyle([('LINEBELOW', (0, 0), (-1, 0), 1.2, colors.black), ('LEFTPADDING', (0, 0), (-1, -1), 0),
                              ('RIGHTPADDING', (0, 0), (-1, -1), 0), ('BOTTOMPADDING', (0, 0), (-1, -1), 4)]))
    peak = c.get('peak') if c else None
    facts = [
        ['取得', f'{_ymd(t.entry_date)}  {_money(unit, t.entry_price)} × {t.shares}株',
         '決済', f'{_ymd(t.exit_date)}  {_money(unit, t.exit_price)}' if it['closed'] else '—',
         '保有', f'{t.days_held}日'],
        ['利確線', f'{_money(unit, t.target_price)}（+{t.target_pct:.0f}%）',
         '損切り線', f'{_money(unit, t.stop_price)}（−{t.stop_pct:.0f}%）',
         '期間内高値', (f'{_money(unit, peak["price"])}（{_pct(peak["pct"])}・{_md(peak["date"])}）' if peak else '—')],
    ]
    w = CONTENT_W
    ft = _table([[_p(x, S['small'] if i % 2 == 0 else S['cell']) for i, x in enumerate(r)] for r in facts],
                [w * .07, w * .27, w * .08, w * .22, w * .09, w * .27],
                [('LINEBELOW', (0, 0), (-1, -1), 0.4, colors.HexColor('#eaeef2'))])
    out = [head, Spacer(1, 3), ft, Spacer(1, 8)]

    if c:
        legend = ('緑＝利確線　黒の点線＝取得価格　赤＝損切り線'
                  + ('　青の縦線＝売却日（右の薄い足は売却後）' if c.get('exit_x') is not None else '')
                  + ('　左の薄い足＝購入前' if c.get('x0') else '') + '　丸数字＝下の心情の番号')
        out += [KeepTogether([_chart(c, CONTENT_W), _p(legend, S['small'])]), Spacer(1, 6)]
    else:
        out += [_p('日足がまだありません。', S['small'])]

    plan = [_p('■ 購入時の想定', S['h3'])]
    lines = [n.text for n in it['entry_notes']] or it['reasons']
    plan += [_p('・' + _t(x), S['text']) for x in lines] or [_p('記録なし', S['small'])]
    if t.risk_scenario:
        plan.append(_p(f'<font color="#9a6700"><b>マイナスになる想定</b></font>　{_t(t.risk_scenario)}', S['text']))
    out += [_boxed(plan, colors.HexColor('#f0f7ff'), BLUE), Spacer(1, 4)]

    fe = it['feelings']
    title = f'■ その後の心情（{len(fe)}件' + (f'・含み益のとき {it["n_gain"]}・含み損のとき {it["n_loss"]}' if fe else '') + '）'
    out.append(_p(title, S['h3']))
    if fe:
        rows = [[_p(h, S['cell']) for h in ('#', '日付', '経過')]
                + [_p(h, S['cellr']) for h in ('その時の株価', '建値比', '前回から')] + [_p('心情・判断', S['cell'])]]
        cmds = [('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#f6f8fa')),
                ('LINEBELOW', (0, 0), (-1, -1), 0.4, colors.HexColor('#e1e4e8'))]
        for i, r in enumerate(fe, start=1):
            price = _money(unit, r['close'])
            if r['close'] and r['bar_date'] and r['bar_date'] != r['date']:
                price += f'<br/><font size="6.5" color="#6a737d">（{_md(r["bar_date"])}終値）</font>'
            mv = r['move']
            mv_s = '—' if mv is None else ('▲' if mv > 0 else '▼' if mv < 0 else '') + f'{abs(mv):.1f}%'
            rows.append([_p(f'<font color="#6f42c1"><b>{r["no"]}</b></font>', S['cell']), _p(_md(r['date']), S['cell']),
                         _p('売却後' if r['after_exit'] else f'{r["day"]}日目', S['cell']),
                         _p(price, S['cellr']), _p(f'<b>{_color_pct(r["pct"])}</b>', S['cellr']),
                         _p(_color_pct(mv, mv_s), S['cellr']), _p(_t(r['n'].text), S['text'])])
            bar = GREEN if r['phase'] == 'gain' else RED if r['phase'] == 'loss' else None
            if bar:
                cmds.append(('LINEBEFORE', (0, i), (0, i), 2.5, bar))
            if r['after_exit']:
                cmds.append(('BACKGROUND', (0, i), (-1, i), colors.HexColor('#f6f8fa')))
        out.append(_table(rows, [w * .04, w * .07, w * .08, w * .13, w * .09, w * .09, w * .50], cmds))
    else:
        out.append(_p('記録なし', S['small']))

    if t.exit_note:
        out += [Spacer(1, 6), _boxed([_p('■ 売却時の復習', S['h3']), _p(_t(t.exit_note), S['text'])],
                                     colors.HexColor('#fff8e6'), colors.HexColor('#bf8700'))]
    if it['reviews']:
        out.append(_p('■ 日記の振り返り', S['h3']))
        for r in it['reviews']:
            out.append(_p(f'<font size="7.5" color="#57606a">{r["when"]:%Y/%m/%d}・{r["side"]}'
                          f'{"・" + escape(r["result"]) if r["result"] else ""}</font><br/>{_t(r["note"])}', S['text']))

    memo = [_p('■ 手書きメモ（局面ごとの感情の動き・次にどうするか）', S['h3'])]
    lines_t = Table([['']] * 4, colWidths=[CONTENT_W], rowHeights=[8 * mm] * 4)
    lines_t.setStyle(TableStyle([('LINEBELOW', (0, 0), (-1, -1), 0.5, LIGHT)]))
    out += [Spacer(1, 6), KeepTogether(memo + [lines_t])]
    return out


def render(ctx: dict) -> bytes:
    _font()
    S = _styles()
    buf = io.BytesIO()

    def _footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(FONT, 7.5)
        canvas.setFillColor(GRAY)
        canvas.drawString(MARGIN_X, 7 * mm, f'心情ログ — {ctx["strategy_label"]}')
        canvas.drawRightString(PAGE_W - MARGIN_X, 7 * mm, f'{doc.page}')
        canvas.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=MARGIN_X, rightMargin=MARGIN_X,
                            topMargin=MARGIN_Y, bottomMargin=MARGIN_Y,
                            title=f'心情ログ {ctx["strategy_label"]}', author='KABU ANALYZE')
    story = _cover(ctx, S)
    for i, it in enumerate(ctx['items'], start=1):
        story.append(PageBreak())
        story += _trade(i, it, S)
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buf.getvalue()
