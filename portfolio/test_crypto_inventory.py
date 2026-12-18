from datetime import date

from django.test import TestCase, RequestFactory

from .crypto_inventory import inventory
from .models import Holding, ProductPrice
from .views import register


class InventoryTest(TestCase):
    def test_update(self):
        inventory({'btc-quantity': '0.00000001', 'btc-total': '1',
                   'xrp-quantity': '100.5', 'eth-quantity': '0.002'})
        btc = Holding.objects.get(product__crypto='btc')
        self.assertEqual(btc.quantity, 1e-8)
        self.assertEqual(btc.avg_cost, 100000000)
        btc.account = '暗号'
        btc.save()
        inventory({'btc-quantity': '0.02', 'xrp-quantity': '', 'eth-quantity': '0.01', 'eth-total': '1200'})
        btc.refresh_from_db()
        self.assertEqual((btc.account, btc.quantity, btc.avg_cost), ('暗号', 0.02, 100000000))
        self.assertEqual(Holding.objects.count(), 3)
        self.assertEqual(Holding.objects.get(product__crypto='xrp').quantity, 100.5)
        self.assertEqual(Holding.objects.get(product__crypto='eth').avg_cost, 120000)

    def test_errors(self):
        for invalid in [{'eth-total': '100'}, {'eth-quantity': '-1'}, {'eth-quantity': '0'},
                        {'eth-quantity': '0.000000001'}]:
            self.assertEqual(inventory({'btc-quantity': '1', **invalid})[1], 0)
        self.assertFalse(Holding.objects.exists())
        inventory({'btc-quantity': '1'})
        h = Holding.objects.get()
        self.assertEqual(h.avg_cost, 0)
        Holding.objects.create(product=h.product, account='Moo', quantity=2, avg_cost=0, baseline_date=date.today())
        self.assertEqual(inventory({'btc-quantity': '4'})[1], 0)

    def test_page(self):
        inventory({'btc-quantity': '0.00000001'})
        ProductPrice.objects.create(product=Holding.objects.get().product, price=12345678, date=date.today())
        response = register(RequestFactory().get('/portfolio/register/'))
        self.assertContains(response, 'value="0.00000001"')
        for code in ('btc', 'eth', 'xrp'):
            self.assertContains(response, f'name="{code}-quantity"', count=1)
        self.assertContains(response, 'data-price="12345678')

    def test_post(self):
        from django.contrib.messages.storage.fallback import FallbackStorage
        req = RequestFactory().post('/portfolio/register/', {
            'form_id': 'crypto_inventory', 'btc-quantity': '0.01', 'eth-quantity': '0.12'})
        req.session = {}
        req._messages = FallbackStorage(req)
        self.assertEqual(register(req).status_code, 302)
        self.assertEqual(Holding.objects.count(), 2)
