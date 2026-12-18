from django.db import models

from japan_kabu.models import Stock


class DiaryEntry(models.Model):
    """売買日記の1エントリ

    記録時の判断（理由・心理）は後から編集しない方針。
    振り返り（review_*）だけを後日追記して、当時の判断と比較する。
    """
    ACTION_CHOICES = [
        ('buy', '買い'),
        ('sell', '売り'),
        ('pass', '見送り'),
    ]
    RESULT_CHOICES = [
        ('success', '成功'),
        ('failure', '失敗'),
        ('lesson', '学びあり'),
    ]

    stock = models.ForeignKey(Stock, on_delete=models.SET_NULL, null=True, blank=True)
    stock_name = models.CharField(max_length=100)        # 上場廃止後も表示できるよう名前を保存
    stock_code = models.CharField(max_length=5, blank=True)
    recorded_at = models.DateTimeField()                 # 判断した日時
    price = models.FloatField(null=True, blank=True)     # その時点の株価
    shares = models.IntegerField(null=True, blank=True)  # 購入（売却）株数
    target_price = models.FloatField(null=True, blank=True)  # 目標株価（出口計画）
    stop_price = models.FloatField(null=True, blank=True)    # 損切りライン（出口計画）
    action = models.CharField(max_length=10, choices=ACTION_CHOICES)
    tags = models.CharField(max_length=200, blank=True)  # 判断理由タグ（カンマ区切り）
    mood = models.CharField(max_length=20, blank=True)   # 記録時の心理状態
    reason = models.TextField()                          # 判断理由
    impression = models.TextField(blank=True)            # 感想・メモ

    # 売りの記録（2026-09-19 ユーザー指示で売りフォームを一新）: 分類は「利益確定／損切り」だけ、
    # 「ルールどおりにできたか」を必ず記録する。判断理由タグ・心理・想定内/外は売りでは使わない
    SELL_KINDS = [('profit', '利益確定'), ('loss', '損切り')]
    sell_kind = models.CharField(max_length=10, blank=True, choices=SELL_KINDS)
    rule_followed = models.BooleanField(null=True, blank=True)   # True=できた / False=できなかった / None=未記録（売り以外）

    # 振り返り（後日追記）
    review_note = models.TextField(blank=True)
    review_result = models.CharField(max_length=10, blank=True, choices=RESULT_CHOICES)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    # 戦略タグと、短期取引（Trade）への紐付け（2026-09-09）。短期の買い/売りは
    # Trade 側から自動で日記にも書かれるので、日記は「全部の記録」として読める
    strategy = models.CharField(max_length=10, blank=True, default='')
    trade = models.ForeignKey('Trade', null=True, blank=True, on_delete=models.SET_NULL,
                              related_name='diary_entries')

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-recorded_at']

    def __str__(self):
        return f"{self.recorded_at:%Y-%m-%d} {self.stock_name} {self.get_action_display()}"


class DiaryReview(models.Model):
    """振り返り（2026-09-22 から複数回・追記式。ユーザー指示「何度も積み重ねて保存」）

    1回の振り返り＝1行。古い順に並べてカードに全部出す。DiaryEntry.review_* は
    「最新の振り返り」の写し（一覧表の評価列など、1件だけ欲しい所で使う）。
    """
    entry = models.ForeignKey(DiaryEntry, on_delete=models.CASCADE, related_name='reviews')
    result = models.CharField(max_length=10, blank=True, choices=DiaryEntry.RESULT_CHOICES)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'id']

    def __str__(self):
        return f'{self.entry_id} {self.created_at:%Y-%m-%d} {self.result}'


class ContraSetting(models.Model):
    """短期トレード／練習の設定（kind ごとに1行）。資金は手入力（遊び・学習目的、ユーザー方針）

    kind='contra' が短期トレード（実際の取引）、'practice' が練習（仮想・2026-09-10）。
    練習は「買ったつもり」でルールを追う先輩直伝の練習法で、日記とは一切つながない
    """
    KINDS = [('contra', '短期'), ('practice', '練習')]
    kind = models.CharField(max_length=10, choices=KINDS, default='contra', unique=True)
    # ⚠️ 為替は考えない（ユーザー決定 2026-09-09）。一度ドルに替えたら円に戻さず運用するので、
    # 資金も損益も取引の通貨（米国株ならドル）のまま扱う。戦略そのものの精度を見るのが目的
    capital = models.IntegerField(default=10_000, help_text='資金全体（取引の通貨のまま。米国株ならドル）。1〜2%ルールの分母')
    risk_pct = models.FloatField(default=2.0, help_text='1回の損失の上限（資金の%）')
    default_stop_pct = models.FloatField(default=5.0, help_text='損切り幅の既定（%）')
    default_target_pct = models.FloatField(default=10.0, help_text='利確幅の既定（%）')
    # 建値ストップ（2026-09-24 ユーザー採用）: 高値がこの%に届いたら損切りを建値へ上げる。0 で無効。
    # 根拠: ユーザー銘柄15の10年検証で +7%到達→建値 が +7%全利確・+10%全利確より期待値が高かった
    be_trigger_pct = models.FloatField(default=7.0, help_text='建値ストップの発動（%）。0で無効')
    # moomoo証券ベーシックコースの米国株手数料 = 約定金額の 0.12%（税込 0.132%）・上限 22 米ドル
    # （2026-09-09 実測・ユーザー指定「moomoo に近しい値」）。上限は未考慮（$16,700 超の注文で効く）
    cost_pct = models.FloatField(default=0.132, help_text='片道の手数料（%）。moomoo ベーシック 税込 0.132%')
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return '短期設定'

    @classmethod
    def get(cls, kind='contra'):
        obj, _ = cls.objects.get_or_create(kind=kind)
        return obj


class Trade(models.Model):
    """1往復の取引（エントリー〜イグジット）。短期ルールの機械的な運用と成績集計の単位。

    日記（DiaryEntry）は「判断の記録」で編集しない。こちらは帳簿で、損切り・利確ラインを
    エントリー時に確定して持つ。価格は銘柄の通貨のまま（米国株はドル。指値を入れる基準が
    ドルなので、円換算して混ぜない）。1〜2%ルールも同じ通貨で判定する（為替は考えない方針）。
    """
    STRATEGY = [('contra', '短期'), ('practice', '練習'), ('long', '長期'), ('div', '配当')]
    # early=早期利確: +10% に届く前に利益で降りた（勝率には入れず、損益だけ積算。ユーザー決定 2026-09-09）
    EXIT = [('stop', '損切り'), ('target', '利確'), ('early', '早期利確'), ('breakeven', '建値撤退'),
            ('manual', '裁量'), ('time', '期限')]

    stock = models.ForeignKey(Stock, null=True, blank=True, on_delete=models.SET_NULL)
    stock_name = models.CharField(max_length=100)
    ticker = models.CharField(max_length=20)            # 表示コード（US: 'RGTI' / JP: '6758'）
    country = models.CharField(max_length=2, default='US')
    currency = models.CharField(max_length=3, default='USD')
    strategy = models.CharField(max_length=10, choices=STRATEGY, default='contra')

    entry_date = models.DateField()
    entry_price = models.FloatField()
    shares = models.IntegerField()
    stop_pct = models.FloatField()
    target_pct = models.FloatField()
    stop_price = models.FloatField()                    # エントリー時に確定（指値の基準）
    target_price = models.FloatField()
    entry_note = models.TextField(blank=True)               # なぜ買ったか（1行1理由で列挙）
    # マイナスになるシナリオ想定（2026-09-10）。損切りのとき「想定内だったか、寝耳に水か」を学ぶため
    risk_scenario = models.TextField(blank=True)
    fx_at_entry = models.FloatField(null=True, blank=True)   # 未使用（為替は考えない方針。互換のため残す）
    risk_jpy = models.FloatField(null=True, blank=True)      # 計画時の最大損失（取引の通貨。列名は歴史的事情）
    over_risk = models.BooleanField(default=False)          # 1〜2%ルールを超えて入った（裁量）
    # 建値ストップ（2026-09-24）: 追跡開始時に設定から固定。高値が建値+この%に届いたら損切りを建値へ上げる。
    # be_moved_at = 本人が証券会社で逆指値を建値に変更した日（「変更した」ボタンで記録）
    be_trigger_pct = models.FloatField(null=True, blank=True)
    be_moved_at = models.DateField(null=True, blank=True)
    # フィボナッチの手動アンカー（2026-10-08 ユーザー決定「解釈の余地のある上端・下端の
    # 設定は人間側が行う」）。未設定なら contra._fib の自動（直近レグ）が初期値として働く
    fib_high = models.FloatField(null=True, blank=True)
    fib_low = models.FloatField(null=True, blank=True)
    fib_dir = models.CharField(max_length=4, blank=True,
                               choices=[('down', '下落波の戻り'), ('up', '上昇波の押し')])

    exit_date = models.DateField(null=True, blank=True)
    exit_price = models.FloatField(null=True, blank=True)
    exit_reason = models.CharField(max_length=10, blank=True, choices=EXIT)
    exit_note = models.TextField(blank=True)
    # 決済（主に損切り）が想定どおりだったか。リスクシナリオと突き合わせて学ぶ
    EXPECTED = [('expected', '想定内'), ('unexpected', '想定外')]
    exit_expected = models.CharField(max_length=10, blank=True, choices=EXPECTED)

    entry_diary = models.ForeignKey(DiaryEntry, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name='+')
    exit_diary = models.ForeignKey(DiaryEntry, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-entry_date', '-id']

    def __str__(self):
        return f'{self.entry_date} {self.ticker} {self.get_strategy_display()}'

    @property
    def is_open(self):
        return self.exit_date is None

    @property
    def pnl_pct(self):
        """粗利（%）。未決済は None"""
        if self.exit_price is None or not self.entry_price:
            return None
        return (self.exit_price / self.entry_price - 1) * 100

    def pnl_pct_net(self, cost_pct):
        p = self.pnl_pct
        return None if p is None else p - 2 * cost_pct

    @property
    def pnl_amount(self):
        if self.exit_price is None:
            return None
        return (self.exit_price - self.entry_price) * self.shares

    @property
    def days_held(self):
        from datetime import date
        end = self.exit_date or date.today()
        return (end - self.entry_date).days


class TradeExit(models.Model):
    """売り1回（一部売却を含む）。2026-12-18 ユーザー決定（案B）: 同じ銘柄の買い増し（ナンピン）は1つの玉に
    まとめて平均取得単価で持ち、売りは1回ずつ「その時の売却価格 − その時点の平均取得単価」で損益を出す。
    **勝率・損益の集計の単位はこの1回の売り**（銘柄でまとめない・ユーザー指示）。

    avg_cost はその売りの時点の平均取得単価（買い増し・修正のたびに contra.rebuild_position が付け直す）。
    reason は決済理由。reason_fixed=False なら価格から自動判定（rebuild のたびに平均に合わせて判定し直す）
    """
    trade = models.ForeignKey(Trade, on_delete=models.CASCADE, related_name='exits')
    at = models.DateTimeField()                        # 売った日時（日記の売りの日時）
    price = models.FloatField()
    shares = models.IntegerField()
    avg_cost = models.FloatField()
    reason = models.CharField(max_length=10, blank=True, choices=Trade.EXIT)
    reason_fixed = models.BooleanField(default=False)  # True=日記で「損切り」を選んだ等で理由が決まっている
    note = models.TextField(blank=True)
    diary = models.ForeignKey(DiaryEntry, null=True, blank=True, on_delete=models.SET_NULL, related_name='trade_exits')

    class Meta:
        ordering = ['at', 'id']

    def pnl_pct(self):
        return (self.price / self.avg_cost - 1) * 100 if self.avg_cost else 0.0

    def pnl_pct_net(self, cost_pct):
        return self.pnl_pct() - 2 * cost_pct

    def amount_net(self, cost_pct):
        """コスト込みの損益（取引の通貨）。コスト＝約定金額×片道%を買い・売りの両方で"""
        gross = (self.price - self.avg_cost) * self.shares
        return gross - (self.avg_cost + self.price) * self.shares * cost_pct / 100

    def amount(self):
        return (self.price - self.avg_cost) * self.shares


class TradeNote(models.Model):
    """保有中に書き足すコメント（下がってショック・上がって高揚 など。2026-09-10）。
    日記の振り返りと同じ発想で、当時の心理を時系列で残す。編集はしない（追記のみ）"""
    # 好材料=緑／悪材料=赤／情報=白。購入時の理由も同じ表に入れて時系列で並べる（2026-09-10）
    # 心情（2026-09-29 追加）: 日々の気持ちの記録。保有中の各玉の下に常時出す入力欄の既定
    KINDS = [('feel', '心情'), ('good', '好材料'), ('bad', '悪材料'), ('info', '情報')]
    trade = models.ForeignKey(Trade, on_delete=models.CASCADE, related_name='notes')
    created_at = models.DateTimeField(auto_now_add=True)
    text = models.TextField()
    mood = models.CharField(max_length=20, blank=True)      # 旧: 心理（未使用）
    kind = models.CharField(max_length=10, blank=True, choices=KINDS)   # 好材料=緑／悪材料=赤／情報=白（2026-09-10）
    at_entry = models.BooleanField(default=False)   # 購入時の理由（左端に日付ではなく「購入時」と出す）
    # チャートのスクリーンショット（2026-09-10）。ブラウザで Ctrl+V → canvas で縮小 → data URL を
    # そのまま DB に持つ（/media/ は nginx が認証なしで配信するため使わない。1枚 数十〜数百KB）
    image = models.TextField(blank=True)

    class Meta:
        ordering = ['-created_at']


class PracticeMeta(models.Model):
    """練習取引の判断タグ・心理（日記を使わないので取引に直付け・2026-09-10）"""
    trade = models.OneToOneField(Trade, on_delete=models.CASCADE, related_name='practice_meta')
    tags = models.CharField(max_length=200, blank=True)
    mood = models.CharField(max_length=20, blank=True)


class TradeBar(models.Model):
    """取引中の日足（生の OHLC・調整なし）。ザラ場の安値/高値で損切り・利確に触れたかを見る。

    ⚠️ DailyPrice（調整後終値）は使わない。指値は生の価格に置くので判定も生の価格で行う。
    """
    trade = models.ForeignKey(Trade, on_delete=models.CASCADE, related_name='bars')
    date = models.DateField()
    open = models.FloatField()
    high = models.FloatField()
    low = models.FloatField()
    close = models.FloatField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['trade', 'date'], name='uniq_trade_bar')]
        ordering = ['date']


class LimitOrder(models.Model):
    """指値の買い注文（2026-09-30 ユーザー要望: 指値を入れた段階で記録し、約定しなかった注文からも学ぶ）。

    - 当日限りのみ・指値の変更なし・一部約定なし（ユーザー決定）。買いのみ。練習ページには入れない
    - **約定するまで DiaryEntry は作らない**。約定したら通常の買いの日記（DiaryEntry）を作って entry に紐付け、
      以降は今までどおり（ポートフォリオの保有数・短期の追跡・実現損益）。指値中／約定しなかった注文は
      日記・保有数・短期のどこにも混ざらない
    - 約定の判定は画面が目安を出すだけ（その日の安値が指値以下か）。確定はユーザーが押す（自動では確定しない）
    - 注文日の OHLC と「その後」は update_limit_orders（毎日の日足更新に同梱・yfinance）が埋める
    """
    STATUS = [('pending', '指値中'), ('filled', '約定'), ('unfilled', '約定せず')]

    stock = models.ForeignKey(Stock, on_delete=models.SET_NULL, null=True, blank=True)
    stock_name = models.CharField(max_length=100)
    stock_code = models.CharField(max_length=20, blank=True)
    placed_at = models.DateTimeField()                      # 注文を入れた日時（記録フォームの日時）
    session_date = models.DateField()                       # その注文が有効な取引日（米国株は米国の日付）
    limit_price = models.FloatField()
    shares = models.IntegerField()
    target_price = models.FloatField(null=True, blank=True)
    stop_price = models.FloatField(null=True, blank=True)
    reason = models.TextField()
    # 約定したら短期トレードとして追跡するか（注文時に選ぶ。追跡は約定時に約定価格で始める）
    track_contra = models.BooleanField(default=False)
    track_target = models.FloatField(null=True, blank=True)
    risk_scenario = models.TextField(blank=True)

    status = models.CharField(max_length=10, choices=STATUS, default='pending')
    resolved_at = models.DateTimeField(null=True, blank=True)
    note = models.TextField(blank=True)                     # 約定しなかったときの一言
    entry = models.ForeignKey(DiaryEntry, null=True, blank=True, on_delete=models.SET_NULL,
                              related_name='limit_orders')  # 約定して作った買いの日記

    # 注文日の日足（生の OHLC・auto_adjust なし）。引けた後に入る
    bar_date = models.DateField(null=True, blank=True)
    day_open = models.FloatField(null=True, blank=True)
    day_high = models.FloatField(null=True, blank=True)
    day_low = models.FloatField(null=True, blank=True)
    day_close = models.FloatField(null=True, blank=True)
    # その後（注文日の翌営業日から AFTER_BARS 本）。約定しなかった注文の答え合わせ用
    after_n = models.IntegerField(default=0)
    after_high = models.FloatField(null=True, blank=True)
    after_high_date = models.DateField(null=True, blank=True)
    after_low = models.FloatField(null=True, blank=True)
    after_low_date = models.DateField(null=True, blank=True)
    after_close = models.FloatField(null=True, blank=True)
    after_close_date = models.DateField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-placed_at']

    def __str__(self):
        return f'{self.session_date} {self.stock_name} 指値 {self.limit_price:g} ({self.get_status_display()})'
