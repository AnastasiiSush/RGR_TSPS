"""Заповнення бази тестовими даними: python manage.py seed_data"""
from datetime import time, timedelta
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from restaurant import models as m

USERS = [
    # username, password, first, last, role, superuser
    ('admin', 'admin123', 'Олена', 'Коваль', m.ROLE_ADMIN, True),
    ('maitre', 'maitre123', 'Андрій', 'Мельник', m.ROLE_MAITRE, False),
    ('waiter1', 'waiter123', 'Ірина', 'Шевченко', m.ROLE_WAITER, False),
    ('waiter2', 'waiter123', 'Дмитро', 'Бондар', m.ROLE_WAITER, False),
    ('chef', 'chef123', 'Сергій', 'Ткаченко', m.ROLE_CHEF, False),
]

TABLES = [(1, 2, 'Біля вікна'), (2, 2, 'Біля вікна'), (3, 4, 'Основний зал'), (4, 4, 'Основний зал'),
          (5, 4, 'Основний зал'), (6, 6, 'Основний зал'), (7, 6, 'VIP-зал'), (8, 8, 'VIP-зал'),
          (9, 2, 'Тераса'), (10, 4, 'Тераса')]

PRODUCTS = [  # назва, од., залишок, мінімум
    ('Картопля', 'кг', 40, 10), ('Цибуля', 'кг', 15, 3), ('Морква', 'кг', 12, 3),
    ('Буряк', 'кг', 10, 3), ('Капуста', 'кг', 12, 3), ('Помідори', 'кг', 8, 3),
    ('Огірки', 'кг', 8, 3), ('Свинина', 'кг', 20, 5), ('Яловичина', 'кг', 15, 5),
    ('Куряче філе', 'кг', 18, 5), ('Лосось', 'кг', 1.5, 2), ('Сир твердий', 'кг', 5, 1),
    ('Сметана', 'кг', 6, 2), ('Борошно', 'кг', 25, 5), ('Яйця', 'шт', 120, 30),
    ('Вершкове масло', 'кг', 5, 1), ('Салат айсберг', 'кг', 4, 1), ('Кава зерно', 'кг', 3, 1),
    ('Молоко', 'л', 15, 5), ('Цукор', 'кг', 10, 2), ('Лимони', 'кг', 3, 1),
    ('Чорний чай', 'кг', 1, 0.3), ('Вишня', 'кг', 0, 2),
]

DISHES = [  # назва, категорія, ціна, опис, [(продукт, кількість на порцію)]
    ('Салат «Цезар» з куркою', 'salad', 185, 'Куряче філе, салат айсберг, сир, соус',
     [('Куряче філе', 0.12), ('Салат айсберг', 0.08), ('Сир твердий', 0.03), ('Яйця', 1)]),
    ('Овочевий салат', 'salad', 120, 'Свіжі помідори, огірки, цибуля, сметана',
     [('Помідори', 0.12), ('Огірки', 0.1), ('Цибуля', 0.02), ('Сметана', 0.03)]),
    ('Борщ український', 'soup', 140, 'Зі сметаною та пампушками',
     [('Буряк', 0.1), ('Капуста', 0.08), ('Картопля', 0.08), ('Свинина', 0.07), ('Сметана', 0.03)]),
    ('Курячий бульйон', 'soup', 110, 'З локшиною та яйцем',
     [('Куряче філе', 0.08), ('Морква', 0.03), ('Яйця', 1), ('Борошно', 0.03)]),
    ('Деруни зі сметаною', 'main', 150, 'Картопляні деруни, сметана',
     [('Картопля', 0.25), ('Цибуля', 0.03), ('Яйця', 1), ('Борошно', 0.02), ('Сметана', 0.05)]),
    ('Стейк з яловичини', 'main', 420, 'Стейк медіум, картопля по-селянськи',
     [('Яловичина', 0.25), ('Картопля', 0.15), ('Вершкове масло', 0.02)]),
    ('Свиняча відбивна', 'main', 260, 'З картопляним пюре',
     [('Свинина', 0.2), ('Картопля', 0.2), ('Яйця', 1), ('Борошно', 0.02), ('Молоко', 0.05)]),
    ('Лосось на грилі', 'main', 480, 'Філе лосося з лимоном',
     [('Лосось', 0.2), ('Лимони', 0.03), ('Вершкове масло', 0.02)]),
    ('Вареники з вишнею', 'dessert', 130, 'Домашні вареники зі сметаною',
     [('Борошно', 0.1), ('Вишня', 0.1), ('Яйця', 1), ('Цукор', 0.02), ('Сметана', 0.03)]),
    ('Сирники', 'dessert', 125, 'Зі сметаною',
     [('Сир твердий', 0.05), ('Яйця', 1), ('Борошно', 0.03), ('Цукор', 0.02), ('Сметана', 0.04)]),
    ('Капучино', 'drink', 65, '', [('Кава зерно', 0.018), ('Молоко', 0.15)]),
    ('Чай чорний з лимоном', 'drink', 45, '', [('Чорний чай', 0.005), ('Лимони', 0.02), ('Цукор', 0.01)]),
]

SUPPLIERS = [
    ('ТОВ «Фермер-Агро»', 'Петро Іванюк', '+380671112233', 'agro@example.com', 'Овочі, фрукти, ягоди'),
    ('М\'ясний двір', 'Оксана Литвин', '+380502223344', 'meat@example.com', "М'ясо, птиця"),
    ('Молочна ферма «Зоря»', 'Василь Гнатюк', '+380633334455', 'milk@example.com', 'Молоко, сир, сметана, масло, яйця'),
    ('Ocean Fish', 'Марія Савчук', '+380934445566', 'fish@example.com', 'Риба та морепродукти'),
]


class Command(BaseCommand):
    help = 'Створює ролі, користувачів і тестові дані ресторану'

    def add_arguments(self, parser):
        parser.add_argument('--no-demo', action='store_true',
                            help='Не створювати демонстраційні відвідування та оплати')

    @transaction.atomic
    def handle(self, *args, **opts):
        groups = {name: Group.objects.get_or_create(name=name)[0] for name in m.ALL_ROLES}
        users = {}
        for username, pwd, first, last, role, su in USERS:
            u, created = User.objects.get_or_create(username=username, defaults={
                'first_name': first, 'last_name': last, 'is_staff': su, 'is_superuser': su})
            if created:
                u.set_password(pwd)
                u.save()
            u.groups.add(groups[role])
            users[username] = u

        for number, seats, loc in TABLES:
            m.Table.objects.get_or_create(number=number, defaults={'seats': seats, 'location': loc})

        products = {}
        for name, unit, qty, min_qty in PRODUCTS:
            products[name] = m.Product.objects.get_or_create(name=name, defaults={
                'unit': unit, 'quantity': Decimal(str(qty)), 'min_quantity': Decimal(str(min_qty))})[0]

        dishes = []
        for name, cat, price, descr, ingredients in DISHES:
            dish, created = m.Dish.objects.get_or_create(name=name, defaults={
                'category': cat, 'price': Decimal(price), 'description': descr})
            if created:
                for pname, amount in ingredients:
                    m.DishIngredient.objects.create(dish=dish, product=products[pname],
                                                    amount=Decimal(str(amount)))
            dishes.append(dish)

        for name, person, phone, email, note in SUPPLIERS:
            m.Supplier.objects.get_or_create(name=name, defaults={
                'contact_person': person, 'phone': phone, 'email': email, 'products_note': note})

        today = timezone.localdate()
        menu, created = m.Menu.objects.get_or_create(date=today, defaults={'created_by': users['chef']})
        if created:
            menu.dishes.set([d for d in dishes if d.can_cook()])

        tables = {t.number: t for t in m.Table.objects.all()}
        for day, table_no, name, phone, hh, guests in [
            (today, 7, 'Сидоренко Віктор', '+380671234567', 19, 6),
            (today, 3, 'Ковальчук Анна', '+380501234567', 20, 3),
            (today + timedelta(days=1), 8, 'ТОВ «Альфа» (корпоратив)', '+380441112233', 18, 8),
            (today + timedelta(days=1), 1, 'Гриценко Олег', '+380931112233', 19, 2),
        ]:
            m.Reservation.objects.get_or_create(table=tables[table_no], date=day, time=time(hh), defaults={
                'client_name': name, 'phone': phone, 'guests': guests, 'created_by': users['maitre']})

        if not opts['no_demo'] and not m.Payment.objects.exists():
            self._demo(users, tables, dishes)

        if not m.SupplyOrder.objects.exists():
            s = m.SupplyOrder.objects.create(created_by=users['chef'],
                                             comment='Для вареників та лосося')
            m.SupplyOrderItem.objects.create(supply_order=s, product=products['Вишня'], quantity=5)
            m.SupplyOrderItem.objects.create(supply_order=s, product=products['Лосось'], quantity=4)

        self.stdout.write(self.style.SUCCESS('Тестові дані створено. Користувачі:'))
        for username, pwd, first, last, role, _ in USERS:
            self.stdout.write(f'  {username:8} / {pwd:10} — {role} ({first} {last})')

    def _demo(self, users, tables, dishes):
        """Два завершені обслуговування сьогодні — щоб у звіті була виручка."""
        by_name = {d.name: d for d in dishes}
        now = timezone.now()
        demo = [
            (tables[4], 'Гість', 2, users['waiter1'], m.Payment.CASH,
             [('Борщ український', 2), ('Деруни зі сметаною', 2), ('Капучино', 2)], Decimal('1000')),
            (tables[9], 'Гість', 2, users['waiter2'], m.Payment.CARD,
             [('Салат «Цезар» з куркою', 1), ('Стейк з яловичини', 1), ('Чай чорний з лимоном', 2)], None),
        ]
        for i, (table, name, guests, waiter, method, items, received) in enumerate(demo):
            started = now - timedelta(hours=3 - i)
            visit = m.Visit.objects.create(table=table, client_name=name, guests=guests, waiter=waiter,
                                           maitre=users['maitre'], status=m.Visit.PAID,
                                           started_at=started, finished_at=started + timedelta(hours=1),
                                           coat_returned=True, coat_ticket=10 + i)
            order = m.Order.objects.create(visit=visit, waiter=waiter, status=m.Order.SERVED)
            for dish_name, qty in items:
                dish = by_name[dish_name]
                m.OrderItem.objects.create(order=order, dish=dish, quantity=qty, price=dish.price)
            order.write_off_products()
            amount = visit.total()
            m.Payment.objects.create(visit=visit, amount=amount, method=method,
                                     received=received or amount, cashier=waiter,
                                     created_at=started + timedelta(hours=1))
