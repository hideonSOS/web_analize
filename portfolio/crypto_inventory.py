"""暗号資産の一括棚卸し。入力があった行だけを更新。"""
from datetime import date

from django import forms
from django.db import transaction
from django.utils import timezone

from .models import Holding, Product
from .services import latest_product_prices


class Balance(forms.Form):
    quantity = forms.DecimalField(required=False, min_value=0, max_digits=22, decimal_places=8)
    total = forms.DecimalField(required=False, min_value=0, max_digits=20, decimal_places=4)


def plain(value):
    from decimal import Decimal
    return format(Decimal(str(value)).normalize(), 'f')


@transaction.atomic
def inventory(data=None):
    if data is not None:
        # 初回登録でも同時送信が別商品を作らないよう既存の設定行で直列化
        from .models import PortfolioSetting
        PortfolioSetting.objects.select_for_update().first()
    prices = latest_product_prices()
    rows, changes = [], []
    valid = True
    for code in ('btc', 'eth', 'xrp'):
        name = dict(Product.CRYPTO_CHOICES)[code]
        form = Balance(data, prefix=code)
        products = list(Product.objects.filter(category='crypto', crypto=code))
        product = products[0] if products else None
        holdings = list(Holding.objects.filter(product=product)) if product else []
        h = holdings[0] if holdings else None
        price, day = prices.get(product.pk, (None, None)) if product else (None, None)
        blocked = len(products) > 1 or len(holdings) > 1
        rows.append(dict(code=code, name=name, form=form, blocked=blocked,
                         current=plain(h.quantity) if h else '0',
                         cost=h.quantity * h.avg_cost if h else None, price=price, day=day))
        if data is None:
            continue
        if not form.is_valid():
            valid = False
            continue
        qty, total = form.cleaned_data['quantity'], form.cleaned_data['total']
        if qty is None and total is None:
            continue
        if blocked:
            form.add_error(None, '登録が複数あります。一覧で確認してください。')
        elif qty is None or qty == 0:
            form.add_error('quantity', '保有数量を0より大きい値で入力してください。')
        else:
            avg = float(total / qty) if total is not None else (h.avg_cost if h else 0)
            changes.append((code, name, h, float(qty), avg))
            continue
        valid = False
    if not valid or not changes:
        return rows, 0
    for code, name, h, qty, avg in changes:
        if h is None:
            product, _ = Product.objects.get_or_create(category='crypto', crypto=code,
                                                        defaults={'name': name})
            h = Holding(product=product)
        h.quantity, h.avg_cost = qty, avg
        h.baseline_date, h.baseline_at = date.today(), timezone.now()
        h.save()
    return rows, len(changes)
