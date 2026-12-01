"""Моделі предметної області «Робота ресторану»."""
from datetime import datetime, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Sum
from django.utils import timezone

User = settings.AUTH_USER_MODEL

# Назви ролей (груп Django)
ROLE_MAITRE = 'Метрдотель'
ROLE_WAITER = 'Офіціант'
ROLE_CHEF = 'Шеф-кухар'
ROLE_ADMIN = 'Адміністратор'
ALL_ROLES = [ROLE_MAITRE, ROLE_WAITER, ROLE_CHEF, ROLE_ADMIN]


# ---------------------------------------------------------------- Зал
class Table(models.Model):
    number = models.PositiveIntegerField('Номер столика', unique=True)
    seats = models.PositiveIntegerField('Кількість місць')
    location = models.CharField('Розташування', max_length=50, blank=True)
    is_active = models.BooleanField('Доступний', default=True)

    class Meta:
        ordering = ['number']
        verbose_name = 'Столик'
        verbose_name_plural = 'Столики'

    def __str__(self):
        return f'Столик №{self.number} ({self.seats} місць)'

    def current_visit(self):
        return self.visits.filter(status__in=Visit.ACTIVE_STATUSES).first()

    def reservations_on(self, date):
        return self.reservations.filter(date=date, status=Reservation.ACTIVE).order_by('time')

    def state(self, date=None):
        """Стан столика на сьогодні: free / reserved / occupied."""
        date = date or timezone.localdate()
        if self.current_visit():
            return 'occupied'
        if self.reservations_on(date).exists():
            return 'reserved'
        return 'free'


class Reservation(models.Model):
    ACTIVE, ARRIVED, CANCELLED = 'active', 'arrived', 'cancelled'
    STATUS_CHOICES = [
        (ACTIVE, 'Активне'),
        (ARRIVED, 'Клієнт прибув'),
        (CANCELLED, 'Скасоване'),
    ]
    table = models.ForeignKey(Table, on_delete=models.CASCADE, related_name='reservations',
                              verbose_name='Столик')
    client_name = models.CharField("Ім'я клієнта", max_length=100)
    phone = models.CharField('Телефон', max_length=20)
    date = models.DateField('Дата')
    time = models.TimeField('Час')
    guests = models.PositiveIntegerField('Кількість гостей', default=2)
    comment = models.CharField('Коментар', max_length=200, blank=True)
    status = models.CharField('Статус', max_length=10, choices=STATUS_CHOICES, default=ACTIVE)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                   verbose_name='Ким створено')
    created_at = models.DateTimeField('Створено', auto_now_add=True)

    class Meta:
        ordering = ['date', 'time']
        verbose_name = 'Бронювання'
        verbose_name_plural = 'Бронювання'

    def __str__(self):
        return f'{self.client_name} — {self.table}, {self.date:%d.%m.%Y} {self.time:%H:%M}'

    def clean(self):
        if self.table_id and self.guests and self.guests > self.table.seats:
            raise ValidationError({'guests': f'За столиком лише {self.table.seats} місць.'})
        if self.table_id and self.date and self.time:
            start = datetime.combine(self.date, self.time)
            others = Reservation.objects.filter(table=self.table, date=self.date,
                                                status=self.ACTIVE).exclude(pk=self.pk)
            for other in others:
                delta = abs(datetime.combine(other.date, other.time) - start)
                if delta < timedelta(hours=2):
                    raise ValidationError(
                        f'Столик уже заброньовано на {other.time:%H:%M} ({other.client_name}). '
                        'Між бронюваннями має бути щонайменше 2 години.')


class Visit(models.Model):
    """Обслуговування клієнта: від розміщення за столиком до розрахунку."""
    SEATED, SERVING, PAID = 'seated', 'serving', 'paid'
    STATUS_CHOICES = [
        (SEATED, 'Очікує офіціанта'),
        (SERVING, 'Обслуговується'),
        (PAID, 'Розраховано'),
    ]
    ACTIVE_STATUSES = [SEATED, SERVING]

    table = models.ForeignKey(Table, on_delete=models.PROTECT, related_name='visits',
                              verbose_name='Столик')
    reservation = models.ForeignKey(Reservation, on_delete=models.SET_NULL, null=True, blank=True,
                                    verbose_name='Бронювання')
    client_name = models.CharField("Ім'я клієнта", max_length=100, blank=True)
    guests = models.PositiveIntegerField('Кількість гостей', default=1)
    coat_ticket = models.PositiveIntegerField('Номерок гардеробу', null=True, blank=True)
    coat_returned = models.BooleanField('Одяг видано', default=False)
    waiter = models.ForeignKey(User, on_delete=models.PROTECT, related_name='waiter_visits',
                               verbose_name='Офіціант')
    maitre = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name='maitre_visits', verbose_name='Метрдотель')
    status = models.CharField('Статус', max_length=10, choices=STATUS_CHOICES, default=SEATED)
    started_at = models.DateTimeField('Початок', default=timezone.now)
    finished_at = models.DateTimeField('Завершення', null=True, blank=True)

    class Meta:
        ordering = ['-started_at']
        verbose_name = 'Обслуговування'
        verbose_name_plural = 'Обслуговування'

    def __str__(self):
        return f'Візит #{self.pk} — столик №{self.table.number}'

    @property
    def is_active(self):
        return self.status in self.ACTIVE_STATUSES

    def total(self):
        return sum((o.total() for o in self.orders.exclude(status=Order.CANCELLED)), Decimal('0'))

    def clean(self):
        if self.table_id and self.guests and self.guests > self.table.seats:
            raise ValidationError({'guests': f'За столиком лише {self.table.seats} місць.'})
        if self.table_id:
            busy = Visit.objects.filter(table=self.table, status__in=self.ACTIVE_STATUSES)
            if busy.exclude(pk=self.pk).exists():
                raise ValidationError({'table': 'Цей столик зараз зайнятий.'})
        if self.coat_ticket:
            taken = Visit.objects.filter(coat_ticket=self.coat_ticket, coat_returned=False)
            if taken.exclude(pk=self.pk).exists():
                raise ValidationError({'coat_ticket': 'Цей номерок гардеробу вже видано.'})


# ---------------------------------------------------------------- Кухня
class Product(models.Model):
    UNIT_CHOICES = [('кг', 'кг'), ('л', 'л'), ('шт', 'шт')]
    name = models.CharField('Назва', max_length=100, unique=True)
    unit = models.CharField('Од. виміру', max_length=5, choices=UNIT_CHOICES, default='кг')
    quantity = models.DecimalField('Залишок', max_digits=10, decimal_places=3, default=0)
    min_quantity = models.DecimalField('Мінімальний залишок', max_digits=10, decimal_places=3,
                                       default=0)

    class Meta:
        ordering = ['name']
        verbose_name = 'Продукт'
        verbose_name_plural = 'Продукти'

    def __str__(self):
        return f'{self.name} ({self.unit})'

    @property
    def is_low(self):
        return self.quantity <= self.min_quantity


class Dish(models.Model):
    CATEGORY_CHOICES = [
        ('salad', 'Салати'),
        ('soup', 'Супи'),
        ('main', 'Основні страви'),
        ('dessert', 'Десерти'),
        ('drink', 'Напої'),
    ]
    name = models.CharField('Назва', max_length=100, unique=True)
    category = models.CharField('Категорія', max_length=10, choices=CATEGORY_CHOICES)
    price = models.DecimalField('Ціна, грн', max_digits=8, decimal_places=2)
    description = models.CharField('Опис', max_length=255, blank=True)
    is_active = models.BooleanField('Активна', default=True)

    class Meta:
        ordering = ['category', 'name']
        verbose_name = 'Страва'
        verbose_name_plural = 'Страви'

    def __str__(self):
        return self.name

    def max_portions(self):
        """Скільки порцій можна приготувати з наявних продуктів."""
        portions = None
        for ing in self.ingredients.select_related('product'):
            if ing.amount <= 0:
                continue
            can = int(ing.product.quantity // ing.amount)
            portions = can if portions is None else min(portions, can)
        return 999 if portions is None else portions

    def can_cook(self, portions=1):
        return self.max_portions() >= portions


class DishIngredient(models.Model):
    dish = models.ForeignKey(Dish, on_delete=models.CASCADE, related_name='ingredients',
                             verbose_name='Страва')
    product = models.ForeignKey(Product, on_delete=models.PROTECT, verbose_name='Продукт')
    amount = models.DecimalField('Кількість на порцію', max_digits=8, decimal_places=3)

    class Meta:
        unique_together = ('dish', 'product')
        verbose_name = 'Інгредієнт'
        verbose_name_plural = 'Інгредієнти (технологічна карта)'

    def __str__(self):
        return f'{self.product.name}: {self.amount} {self.product.unit}'


class Menu(models.Model):
    date = models.DateField('Дата', unique=True)
    dishes = models.ManyToManyField(Dish, verbose_name='Страви')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                   verbose_name='Склав')
    created_at = models.DateTimeField('Оновлено', auto_now=True)

    class Meta:
        ordering = ['-date']
        verbose_name = 'Меню'
        verbose_name_plural = 'Меню'

    def __str__(self):
        return f'Меню на {self.date:%d.%m.%Y}'

    @classmethod
    def for_date(cls, date):
        """Меню на дату; якщо його немає — останнє складене раніше."""
        return (cls.objects.filter(date=date).first()
                or cls.objects.filter(date__lt=date).order_by('-date').first())


class Order(models.Model):
    """Бланк замовлення клієнта, який офіціант передає шеф-кухарю."""
    NEW, COOKING, READY, SERVED, CANCELLED = 'new', 'cooking', 'ready', 'served', 'cancelled'
    STATUS_CHOICES = [
        (NEW, 'Новий'),
        (COOKING, 'Готується'),
        (READY, 'Готовий'),
        (SERVED, 'Подано клієнту'),
        (CANCELLED, 'Скасовано'),
    ]
    visit = models.ForeignKey(Visit, on_delete=models.CASCADE, related_name='orders',
                              verbose_name='Обслуговування')
    waiter = models.ForeignKey(User, on_delete=models.PROTECT, verbose_name='Офіціант')
    status = models.CharField('Статус', max_length=10, choices=STATUS_CHOICES, default=NEW)
    note = models.CharField('Примітка', max_length=200, blank=True)
    created_at = models.DateTimeField('Створено', auto_now_add=True)
    updated_at = models.DateTimeField('Оновлено', auto_now=True)

    class Meta:
        ordering = ['created_at']
        verbose_name = 'Замовлення (бланк)'
        verbose_name_plural = 'Замовлення (бланки)'

    def __str__(self):
        return f'Бланк #{self.pk} (столик №{self.visit.table.number})'

    def total(self):
        return sum((i.subtotal() for i in self.items.all()), Decimal('0'))

    def required_products(self):
        """Словник {product: кількість}, потрібний для приготування замовлення."""
        need = {}
        for item in self.items.select_related('dish'):
            for ing in item.dish.ingredients.select_related('product'):
                need[ing.product] = need.get(ing.product, Decimal('0')) + ing.amount * item.quantity
        return need

    def missing_products(self):
        return [(p, qty) for p, qty in self.required_products().items() if p.quantity < qty]

    def write_off_products(self):
        for product, qty in self.required_products().items():
            product.quantity -= qty
            product.save(update_fields=['quantity'])


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    dish = models.ForeignKey(Dish, on_delete=models.PROTECT, verbose_name='Страва')
    quantity = models.PositiveIntegerField('Кількість', default=1)
    price = models.DecimalField('Ціна', max_digits=8, decimal_places=2)

    class Meta:
        verbose_name = 'Позиція замовлення'
        verbose_name_plural = 'Позиції замовлення'

    def __str__(self):
        return f'{self.dish} × {self.quantity}'

    def subtotal(self):
        return self.price * self.quantity


class Payment(models.Model):
    """Оплата і чек клієнта."""
    CASH, CARD = 'cash', 'card'
    METHOD_CHOICES = [(CASH, 'Готівка'), (CARD, 'Картка')]
    visit = models.OneToOneField(Visit, on_delete=models.PROTECT, related_name='payment',
                                 verbose_name='Обслуговування')
    amount = models.DecimalField('Сума', max_digits=10, decimal_places=2)
    method = models.CharField('Спосіб оплати', max_length=5, choices=METHOD_CHOICES, default=CASH)
    received = models.DecimalField('Отримано від клієнта', max_digits=10, decimal_places=2,
                                   null=True, blank=True)
    cashier = models.ForeignKey(User, on_delete=models.PROTECT, verbose_name='Прийняв оплату')
    created_at = models.DateTimeField('Дата і час', default=timezone.now)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Оплата (чек)'
        verbose_name_plural = 'Оплати (чеки)'

    def __str__(self):
        return f'Чек №{self.pk:06d} — {self.amount} грн'

    @property
    def change(self):
        if self.received is None:
            return Decimal('0')
        return self.received - self.amount


# ---------------------------------------------------------------- Постачання
class Supplier(models.Model):
    name = models.CharField('Назва', max_length=100, unique=True)
    contact_person = models.CharField('Контактна особа', max_length=100, blank=True)
    phone = models.CharField('Телефон', max_length=20)
    email = models.EmailField('E-mail', blank=True)
    products_note = models.CharField('Які продукти постачає', max_length=255, blank=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'Постачальник'
        verbose_name_plural = 'Постачальники'

    def __str__(self):
        return self.name


class SupplyOrder(models.Model):
    """Замовлення на продукти: шеф-кухар → адміністратор → постачальник."""
    NEW, ORDERED, PAID, DELIVERED, CANCELLED = 'new', 'ordered', 'paid', 'delivered', 'cancelled'
    STATUS_CHOICES = [
        (NEW, 'Сформовано шеф-кухарем'),
        (ORDERED, 'Замовлено у постачальника'),
        (PAID, 'Оплачено'),
        (DELIVERED, 'Доставлено'),
        (CANCELLED, 'Скасовано'),
    ]
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name='supply_orders',
                                   verbose_name='Шеф-кухар')
    created_at = models.DateTimeField('Створено', auto_now_add=True)
    comment = models.CharField('Коментар', max_length=255, blank=True)
    status = models.CharField('Статус', max_length=10, choices=STATUS_CHOICES, default=NEW)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, null=True, blank=True,
                                 verbose_name='Постачальник')
    delivery_date = models.DateField('Дата поставки', null=True, blank=True)
    processed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name='processed_supply_orders',
                                     verbose_name='Адміністратор')
    paid_at = models.DateTimeField('Оплачено', null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Замовлення продуктів'
        verbose_name_plural = 'Замовлення продуктів'

    def __str__(self):
        return f'Замовлення продуктів #{self.pk}'

    def total(self):
        return sum((i.subtotal() for i in self.items.all()), Decimal('0'))

    def receive(self):
        """Прийняти поставку — збільшити залишки продуктів на складі."""
        for item in self.items.select_related('product'):
            item.product.quantity += item.quantity
            item.product.save(update_fields=['quantity'])
        self.status = self.DELIVERED
        self.save(update_fields=['status'])


class SupplyOrderItem(models.Model):
    supply_order = models.ForeignKey(SupplyOrder, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.PROTECT, verbose_name='Продукт')
    quantity = models.DecimalField('Кількість', max_digits=10, decimal_places=3)
    price = models.DecimalField('Ціна за одиницю', max_digits=10, decimal_places=2, default=0)

    class Meta:
        verbose_name = 'Позиція замовлення продуктів'
        verbose_name_plural = 'Позиції замовлення продуктів'

    def __str__(self):
        return f'{self.product.name}: {self.quantity} {self.product.unit}'

    def subtotal(self):
        return self.price * self.quantity


# ---------------------------------------------------------------- Звітність
class DailyReport(models.Model):
    """Звіт адміністратора наприкінці робочого дня."""
    date = models.DateField('Дата', unique=True)
    revenue = models.DecimalField('Виручка', max_digits=12, decimal_places=2)
    cash_revenue = models.DecimalField('Готівкою', max_digits=12, decimal_places=2, default=0)
    card_revenue = models.DecimalField('Карткою', max_digits=12, decimal_places=2, default=0)
    checks_count = models.PositiveIntegerField('Кількість чеків', default=0)
    reservations_next_day = models.PositiveIntegerField('Бронювань на наступний день', default=0)
    next_day_menu_ready = models.BooleanField('Меню на наступний день отримано', default=False)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True,
                                   verbose_name='Адміністратор')
    created_at = models.DateTimeField('Сформовано', auto_now=True)

    class Meta:
        ordering = ['-date']
        verbose_name = 'Звіт за день'
        verbose_name_plural = 'Звіти за день'

    def __str__(self):
        return f'Звіт за {self.date:%d.%m.%Y}: {self.revenue} грн'

    @staticmethod
    def revenue_for(date):
        payments = Payment.objects.filter(created_at__date=date)
        total = payments.aggregate(s=Sum('amount'))['s'] or Decimal('0')
        cash = payments.filter(method=Payment.CASH).aggregate(s=Sum('amount'))['s'] or Decimal('0')
        card = payments.filter(method=Payment.CARD).aggregate(s=Sum('amount'))['s'] or Decimal('0')
        return {'total': total, 'cash': cash, 'card': card, 'count': payments.count(),
                'payments': payments.select_related('visit__table', 'cashier')}
