from django.db import models


class Stock(models.Model):
    """銘柄マスタ + 時価総額計算用データ

    日本株(country='JP')は update_marketcap 管理コマンドで J-Quants API から更新する。
    market_cap = close(調整前終値) × shares(期末発行済株式数・自己株含む)
    米国株(country='US')は import_us_master でティッカー一覧を取り込み、
    update_us_prices で「日記に登場したティッカーだけ」株価を更新する。
    """
    COUNTRY_CHOICES = [('JP', '日本株'), ('US', '米国株')]

    code = models.CharField(max_length=16, primary_key=True)      # JP:J-Quants5桁 / US:US-<ティッカー>
    display_code = models.CharField(max_length=12)                # JP:4桁 / US:ティッカー
    country = models.CharField(max_length=2, default='JP', choices=COUNTRY_CHOICES, db_index=True)
    name = models.CharField(max_length=100)
    market = models.CharField(max_length=30, blank=True)          # プライム/スタンダード/グロース、US:取引所
    sector33 = models.CharField(max_length=40, blank=True)        # 33業種名
    sector17 = models.CharField(max_length=40, blank=True)        # 17業種名（フィルタ用）

    shares = models.BigIntegerField(null=True, blank=True)        # 発行済株式数（ShOutFY）
    shares_disc_date = models.DateField(null=True, blank=True)    # その開示日
    close = models.FloatField(null=True, blank=True)              # 終値
    price_date = models.DateField(null=True, blank=True)          # 終値の日付
    market_cap = models.BigIntegerField(null=True, blank=True)    # 時価総額（円）

    # 前日比（セクターヒートマップ用。update_jp_ranking / update_us_ranking で更新）
    change_pct = models.FloatField(null=True, blank=True)         # 前日終値比（%）

    # 出来高異常度（update_volume 管理コマンドで更新）
    volume = models.BigIntegerField(null=True, blank=True)        # 最新営業日の出来高（株）
    volume_date = models.DateField(null=True, blank=True)         # その日付
    volume_ratio = models.FloatField(null=True, blank=True)       # 過去20日平均比（倍率）
    volume_z = models.FloatField(null=True, blank=True)           # 対数出来高のz-score

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-market_cap']

    def __str__(self):
        return f"{self.display_code} {self.name}"


class FinancialReport(models.Model):
    """決算サマリー（通期FY + 四半期1Q/2Q/3Q）。銘柄別指標ページの計算元データ

    update_marketcap の決算走査時に蓄積される。同一決算期の訂正開示は
    開示日が新しいもので上書きする。四半期の損益（sales/op/np/eps）は
    期初からの累計値である点に注意（TTM計算時に単四半期へ変換する）。
    """
    stock = models.ForeignKey(Stock, on_delete=models.CASCADE, related_name='reports')
    per_type = models.CharField(max_length=2, default='FY')       # FY / 1Q / 2Q / 3Q
    per_end = models.DateField(null=True)                         # 当期末（CurPerEn）
    fy_end = models.DateField()                                   # 通期決算期末（CurFYEn）
    disc_date = models.DateField()                                # 開示日
    sales = models.BigIntegerField(null=True, blank=True)         # 売上高（円）
    op = models.BigIntegerField(null=True, blank=True)            # 営業利益（円）
    np = models.BigIntegerField(null=True, blank=True)            # 純利益（円）
    # デュポン5分解の税負担率・金利負担率用（2026-09-27）。
    # pretax = 税引前利益。米国株は EDGAR（IncomeLossFromContinuingOperationsBeforeIncomeTaxes…）、20-F は
    #   ProfitLossBeforeTax、日本株は yfinance の Pretax Income（通期・直近4〜5期。update_jp_pretax）
    # ordinary = 経常利益（日本株・J-Quants の OdP）。⚠️ IFRS 採用企業（ソニー・トヨタ・アサヒ等）には無い。
    #   J-Quants に税引前利益の項目が無いので、pretax が取れない年だけ代わりに使う（画面に「経常利益で代用」と出す）
    pretax = models.BigIntegerField(null=True, blank=True)
    ordinary = models.BigIntegerField(null=True, blank=True)
    eps = models.FloatField(null=True, blank=True)
    bps = models.FloatField(null=True, blank=True)
    total_assets = models.BigIntegerField(null=True, blank=True)  # 総資産（TA）
    equity = models.BigIntegerField(null=True, blank=True)        # 自己資本（Eq）
    equity_ratio = models.FloatField(null=True, blank=True)       # 自己資本比率（EqAR）
    div_ann = models.FloatField(null=True, blank=True)            # 年間配当実績（DivAnn）
    nx_div_ann = models.FloatField(null=True, blank=True)         # 来期予想年間配当（NxFDivAnn）
    nx_np = models.BigIntegerField(null=True, blank=True)         # 来期予想純利益（NxFNp）
    shares = models.BigIntegerField(null=True, blank=True)        # 期末発行済株式数（ShOutFY）
    close = models.FloatField(null=True, blank=True)              # 当期末（直近営業日）の終値。PER/PBR推移用
    close_date = models.DateField(null=True, blank=True)          # その株価の日付
    # 財務数値の通貨（2026-09-16・0012）。日本株は空=円、米国株は EDGAR なら USD。
    # ⚠️ 米国上場でも日本企業の ADR（PayPay 等）は yfinance の財務が JPY で返る。空は USD 扱いにしない
    # こと（indicators.py は「US で空」を USD とみなす。yfinance 経路は必ず financialCurrency を書く）
    fin_currency = models.CharField(max_length=3, blank=True, default='')
    # 出典（0013・2026-09-16）: '' = J-Quants（日本株）/ 'edgar' = companyfacts / 'edgar20f' = 20-F の XBRL
    # （外国企業の通期公表値）/ 'yf' = yfinance（Yahoo が組み替えた推定値。公表値とズレることがある）
    source = models.CharField(max_length=10, blank=True, default='')

    class Meta:
        constraints = [
            # 米国株は FY と Q4 の期末日が同じなので per_type も含める（0011・2026-09-16）。
            # 日本株は FY/1Q/2Q/3Q で期末日が重ならないので影響なし
            models.UniqueConstraint(fields=['stock', 'per_end', 'per_type'], name='uniq_report_stock_perend_type'),
        ]
        ordering = ['per_end']

    def __str__(self):
        return f"{self.stock_id} {self.per_type} {self.per_end}"


class DailyPrice(models.Model):
    """日次終値の履歴（カルテ/売買日記に登録した銘柄のみ・約3年分）

    高値からの下落率（ドローダウン）とレンジ内位置の算出に使う。

    設計上の決めごと:
    - **終値ベースで保持する**。日中の高値/安値（ヒゲ）を使うと、たった1日の
      瞬間的な値で高安が決まり数字が不安定になるため採用しない。
    - **必ず調整後終値を入れる**（JP:AdjC / US:auto_adjust）。未調整のまま
      1年をまたぐと、株式分割時に株価が数分の1に飛び、高値が実態の数倍という
      壊れた数字になる（例: NVDAの10:1分割）。
    - 全銘柄ではなく登録銘柄のみ。12銘柄×3年でも約9,000行にしかならない。
    """
    stock = models.ForeignKey(Stock, on_delete=models.CASCADE, related_name='daily_prices')
    date = models.DateField(db_index=True)
    close = models.FloatField()                                   # 調整後終値

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['stock', 'date'], name='uniq_dailyprice_stock_date'),
        ]
        ordering = ['date']

    def __str__(self):
        return f"{self.stock_id} {self.date} {self.close}"


class DailyVolume(models.Model):
    """日次出来高の履歴（出来高異常度の計算用に直近分だけローリング保持する）"""
    stock = models.ForeignKey(Stock, on_delete=models.CASCADE, related_name='daily_volumes')
    date = models.DateField(db_index=True)
    volume = models.BigIntegerField()                             # 出来高（株）
    turnover = models.BigIntegerField()                           # 売買代金（円）。薄商い除外フィルタ用

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['stock', 'date'], name='uniq_dailyvolume_stock_date'),
        ]

    def __str__(self):
        return f"{self.stock_id} {self.date} {self.volume}"


class IndexPrice(models.Model):
    """市場指数の日次終値（下落上等ページの下落メーター用）

    下落上等ページ（/portfolio/drill/）が「52週高値から現在何%下か」を出すための
    指数そのものの終値。DailyPrice は Stock マスタ必須のため指数を入れられず、
    別テーブルにした。`update_index_prices` が yfinance から差分同期で蓄積する。

    設計上の決めごと:
    - **調整後終値**（auto_adjust=True）。DailyPrice と同じ理由
    - symbol は yfinance のティッカーから ^ を除いたもの（N225 / GSPC）
    - 52週高値の算出には約1年強の履歴が必要。初回は --days 480 でバックフィルする
    """
    symbol = models.CharField(max_length=10, db_index=True)   # N225 / GSPC
    date = models.DateField()
    close = models.FloatField()                               # 調整後終値

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['symbol', 'date'], name='uniq_indexprice_symbol_date'),
        ]
        ordering = ['date']

    def __str__(self):
        return f"{self.symbol} {self.date} {self.close}"


class MacroIndicator(models.Model):
    """米国マクロ経済指標の月次系列（CPI・失業率など）

    FRED（セントルイス連銀）の公開CSV（fredgraph.csv・APIキー不要）から
    `update_us_macro` が取得して蓄積する。マクロ指標ページ（/japan_kabu/macro/）用。

    設計上の決めごと:
    - **指数の原数値のまま保存する**（CPIは1982-84=100の指数値）。前年比などの
      加工はビューで計算する。季節調整済み系列は**過去分も遡って改定される**ため、
      バッチは毎回全期間を取得して差分を上書きする（月次×約80年でも1,000行未満）。
    - series は FRED の系列ID（CPIAUCSL=総合CPI / CPILFESL=コアCPI / UNRATE=失業率）。
    """
    series = models.CharField(max_length=20, db_index=True)   # FRED系列ID
    date = models.DateField()                                 # 対象月（月初日付）
    value = models.FloatField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['series', 'date'], name='uniq_macro_series_date'),
        ]
        ordering = ['date']

    def __str__(self):
        return f"{self.series} {self.date} {self.value}"


class MarginBalance(models.Model):
    """日証金（日本証券金融）の貸借取引残高・日次（全銘柄を毎晩蓄積・2026-11-29）

    出典: https://www.taisyaku.jp/data/zandaka.csv（cp932・1日分のスナップショットで毎日上書き）
    → **過去分は取れない**ので fetch_taisyaku で毎晩貯める。グラフは蓄積開始日から伸びる。

    設計上の決めごと:
    - 銘柄は display_code（4桁/英数4桁）で持ち、Stock への FK にしない。
      ETF・未登録銘柄も含む全行をそのまま保存するため（マスタに無い銘柄で取り込みが落ちない）。
    - 日付は「申込日」。同じ申込日が速報→確報で再配信されるので (code, date) で上書きする。
    - これは**貸借取引（制度信用のうち日証金経由の分）**の残高で、東証の週次信用残
      （一般信用を含む全体）とは定義が違う。週次の信用倍率と数字は一致しない。
    """
    code = models.CharField(max_length=12, db_index=True)        # display_code（例 1301 / 130A）
    date = models.DateField(db_index=True)                        # 申込日
    status = models.CharField(max_length=4, blank=True)           # 速報 / 確報
    loan_new = models.BigIntegerField(null=True)                  # 融資新規株数（買い方）
    loan_repay = models.BigIntegerField(null=True)                # 融資返済株数
    loan_bal = models.BigIntegerField(null=True)                  # 融資残高株数
    lend_new = models.BigIntegerField(null=True)                  # 貸株新規株数（売り方）
    lend_repay = models.BigIntegerField(null=True)                # 貸株返済株数
    lend_bal = models.BigIntegerField(null=True)                  # 貸株残高株数
    loan_days = models.FloatField(null=True)                      # 融資・残高回転日数（買いのしこり）
    lend_days = models.FloatField(null=True)                      # 貸株・残高回転日数（売りのしこり）
    # 金額（円）。市場全体の集計は株数だと銘柄間で比べられないため金額で足す（2026-11-30）
    loan_amt = models.BigIntegerField(null=True)                  # 融資残高金額
    lend_amt = models.BigIntegerField(null=True)                  # 貸株残高金額

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['code', 'date'], name='uniq_marginbalance_code_date'),
        ]
        ordering = ['date']

    def __str__(self):
        return f"{self.code} {self.date} 融資{self.loan_bal} 貸株{self.lend_bal}"
