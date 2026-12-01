"""Автоматичні тести: python manage.py test"""
from datetime import time, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import models as m


class BaseTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_data', '--no-demo', verbosity=0)
        cls.today = timezone.localdate()

    def login(self, username):
        self.client.force_login(User.objects.get(username=username))


class ModelTests(BaseTest):
    def test_dish_without_products_cannot_be_cooked(self):
        self.assertFalse(m.Dish.objects.get(name='Вареники з вишнею').can_cook())
        self.assertTrue(m.Dish.objects.get(name='Борщ український').can_cook())

    def test_reservation_conflict_within_two_hours(self):
        table = m.Table.objects.get(number=7)  # заброньовано на 19:00 сьогодні
        r = m.Reservation(table=table, client_name='Тест', phone='1', date=self.today,
                          time=time(20), guests=2)
        with self.assertRaises(ValidationError):
            r.full_clean()

    def test_reservation_guests_more_than_seats(self):
        r = m.Reservation(table=m.Table.objects.get(number=1), client_name='Тест', phone='1',
                          date=self.today, time=time(12), guests=5)
        with self.assertRaises(ValidationError):
            r.full_clean()

    def test_supply_delivery_increases_stock(self):
        supply = m.SupplyOrder.objects.first()
        cherry = m.Product.objects.get(name='Вишня')
        supply.receive()
        cherry.refresh_from_db()
        self.assertEqual(cherry.quantity, Decimal('5'))
        self.assertEqual(supply.status, m.SupplyOrder.DELIVERED)


class AccessTests(BaseTest):
    def test_anonymous_redirected_to_login(self):
        resp = self.client.get(reverse('hall'))
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse('login'), resp.url)

    def test_waiter_cannot_open_report(self):
        self.login('waiter1')
        self.assertEqual(self.client.get(reverse('day_report')).status_code, 403)

    def test_chef_cannot_seat_clients(self):
        self.login('chef')
        self.assertEqual(self.client.get(reverse('seat_client')).status_code, 403)

    def test_all_pages_open_for_admin(self):
        self.login('admin')
        for name in ['dashboard', 'hall', 'reservation_list', 'reservation_create', 'seat_client',
                     'cloakroom', 'waiter_home', 'show_menu', 'kitchen', 'product_list', 'menu_list',
                     'menu_edit', 'supply_create', 'supply_list', 'supplier_list', 'day_report',
                     'report_history']:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)


class FullScenarioTest(BaseTest):
    """Повний сценарій: розміщення → замовлення → кухня → подача → оплата → звіт."""

    def test_full_service_cycle(self):
        waiter = User.objects.get(username='waiter1')
        table = m.Table.objects.get(number=5)

        self.login('maitre')
        resp = self.client.post(reverse('seat_client'), {
            'table': table.pk, 'client_name': 'Іван', 'guests': 2, 'coat_ticket': 1,
            'waiter': waiter.pk})
        self.assertEqual(resp.status_code, 302)
        visit = m.Visit.objects.get(table=table)
        self.assertEqual(visit.status, m.Visit.SEATED)

        self.login('waiter1')
        borsch = m.Dish.objects.get(name='Борщ український')
        coffee = m.Dish.objects.get(name='Капучино')
        self.client.post(reverse('order_create', args=[visit.pk]),
                         {f'qty_{borsch.pk}': 2, f'qty_{coffee.pk}': 1})
        order = visit.orders.get()
        self.assertEqual(order.total(), borsch.price * 2 + coffee.price)

        beet_before = m.Product.objects.get(name='Буряк').quantity
        self.login('chef')
        self.client.post(reverse('order_status', args=[order.pk]), {'action': 'cook'})
        self.client.post(reverse('order_status', args=[order.pk]), {'action': 'ready'})
        order.refresh_from_db()
        self.assertEqual(order.status, m.Order.READY)
        self.assertEqual(m.Product.objects.get(name='Буряк').quantity, beet_before - Decimal('0.2'))

        self.login('waiter1')
        self.client.post(reverse('order_serve', args=[order.pk]))
        resp = self.client.post(reverse('visit_pay', args=[visit.pk]),
                                {'method': 'cash', 'received': '1000'})
        payment = m.Payment.objects.get(visit=visit)
        self.assertRedirects(resp, reverse('receipt', args=[payment.pk]))
        visit.refresh_from_db()
        self.assertEqual(visit.status, m.Visit.PAID)

        self.login('admin')
        self.client.post(reverse('day_report'))
        report = m.DailyReport.objects.get(date=self.today)
        self.assertEqual(report.revenue, payment.amount)

    def test_waiter_cannot_order_unavailable_dish(self):
        visit = m.Visit.objects.create(table=m.Table.objects.get(number=2), guests=1,
                                       waiter=User.objects.get(username='waiter1'))
        dish = m.Dish.objects.get(name='Лосось на грилі')  # лосося 1.5 кг → 7 порцій
        menu = m.Menu.objects.get(date=self.today)
        menu.dishes.add(dish)
        self.login('waiter1')
        self.client.post(reverse('order_create', args=[visit.pk]), {f'qty_{dish.pk}': 20})
        self.assertFalse(visit.orders.exists())

    def test_menu_rejects_dish_without_products(self):
        self.login('chef')
        dish = m.Dish.objects.get(name='Вареники з вишнею')
        tomorrow = self.today + timedelta(days=1)
        self.client.post(f"{reverse('menu_edit')}?date={tomorrow:%Y-%m-%d}", {'dishes': [dish.pk]})
        self.assertFalse(m.Menu.objects.filter(date=tomorrow).exists())


class CsrfTests(BaseTest):
    def test_stale_form_redirects_instead_of_403(self):
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        client.force_login(User.objects.get(username='maitre'))
        resp = client.post(reverse('reservation_create'), {'csrfmiddlewaretoken': 'stale'},
                           HTTP_REFERER='http://testserver/reservations/new/')
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.url, 'http://testserver/reservations/new/')

    def test_stale_logout_still_logs_out(self):
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        client.force_login(User.objects.get(username='maitre'))
        resp = client.post(reverse('logout'))
        self.assertRedirects(resp, reverse('login'), fetch_redirect_response=False)
        self.assertEqual(client.get(reverse('hall')).status_code, 302)


class ApiTests(BaseTest):
    def test_api_requires_auth(self):
        self.assertEqual(self.client.get('/api/tables/').status_code, 401)

    def test_api_basic_auth_and_reservation_create(self):
        import base64
        auth = 'Basic ' + base64.b64encode(b'maitre:maitre123').decode()
        resp = self.client.get('/api/tables/', HTTP_AUTHORIZATION=auth)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.json()['tables']), 10)
        resp = self.client.post('/api/reservations/', {
            'table_number': 4, 'client_name': 'API', 'phone': '1',
            'date': str(self.today + timedelta(days=2)), 'time': '18:00', 'guests': 2},
            content_type='application/json', HTTP_AUTHORIZATION=auth)
        self.assertEqual(resp.status_code, 201)
