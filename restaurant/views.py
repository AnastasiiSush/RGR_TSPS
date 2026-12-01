"""Представлення (сторінки) інформаційної системи ресторану."""
from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import forms as f
from . import models as m
from .roles import ROLE_ADMIN, ROLE_CHEF, ROLE_MAITRE, ROLE_WAITER, has_role, role_required


def _date_param(request, default=None):
    form = f.DateFilterForm(request.GET or None)
    if form.is_valid() and form.cleaned_data.get('date'):
        return form.cleaned_data['date']
    return default or timezone.localdate()


# ================================================================ Головна
@login_required
def dashboard(request):
    """Стартова сторінка: короткі показники для кожної ролі користувача."""
    today = timezone.localdate()
    user = request.user
    ctx = {'today': today}
    if has_role(user, ROLE_MAITRE):
        tables = list(m.Table.objects.filter(is_active=True))
        states = [t.state(today) for t in tables]
        ctx['tables_free'] = states.count('free')
        ctx['tables_reserved'] = states.count('reserved')
        ctx['tables_occupied'] = states.count('occupied')
        ctx['reservations_today'] = m.Reservation.objects.filter(
            date=today, status=m.Reservation.ACTIVE).count()
    if has_role(user, ROLE_WAITER):
        visits = m.Visit.objects.filter(status__in=m.Visit.ACTIVE_STATUSES)
        if not user.is_superuser:
            visits = visits.filter(waiter=user)
        ctx['my_visits'] = visits.count()
        ctx['new_calls'] = visits.filter(status=m.Visit.SEATED).count()
        ctx['ready_orders'] = m.Order.objects.filter(
            status=m.Order.READY, visit__in=visits).count()
    if has_role(user, ROLE_CHEF):
        ctx['kitchen_new'] = m.Order.objects.filter(status=m.Order.NEW).count()
        ctx['kitchen_cooking'] = m.Order.objects.filter(status=m.Order.COOKING).count()
        ctx['low_products'] = [p for p in m.Product.objects.all() if p.is_low]
        ctx['menu_tomorrow'] = m.Menu.objects.filter(date=today + timedelta(days=1)).exists()
    if has_role(user, ROLE_ADMIN):
        ctx['revenue_today'] = m.DailyReport.revenue_for(today)['total']
        ctx['supply_pending'] = m.SupplyOrder.objects.filter(
            status__in=[m.SupplyOrder.NEW, m.SupplyOrder.ORDERED, m.SupplyOrder.PAID]).count()
    return render(request, 'restaurant/dashboard.html', ctx)


# ================================================================ Метрдотель
@role_required(ROLE_MAITRE)
def hall(request):
    """Схема залу: стан кожного столика на сьогодні."""
    today = timezone.localdate()
    tables = []
    for t in m.Table.objects.filter(is_active=True):
        tables.append({
            'table': t,
            'state': t.state(today),
            'visit': t.current_visit(),
            'reservations': list(t.reservations_on(today)),
        })
    return render(request, 'restaurant/maitre/hall.html', {'tables': tables, 'today': today})


@role_required(ROLE_MAITRE)
def reservation_list(request):
    date = _date_param(request)
    reservations = m.Reservation.objects.filter(date=date).select_related('table')
    return render(request, 'restaurant/maitre/reservation_list.html', {
        'reservations': reservations, 'date': date,
        'filter_form': f.DateFilterForm(initial={'date': date}),
    })


@role_required(ROLE_MAITRE)
def reservation_create(request):
    initial = {'date': timezone.localdate()}
    if request.GET.get('table'):
        initial['table'] = request.GET['table']
    form = f.ReservationForm(request.POST or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        reservation = form.save(commit=False)
        reservation.created_by = request.user
        reservation.save()
        messages.success(request, f'Столик №{reservation.table.number} заброньовано.')
        return redirect(f"{_url('reservation_list')}?date={reservation.date:%Y-%m-%d}")
    return render(request, 'restaurant/form.html', {
        'form': form, 'title': 'Нове бронювання столика', 'back': 'reservation_list'})


@role_required(ROLE_MAITRE)
def reservation_edit(request, pk):
    reservation = get_object_or_404(m.Reservation, pk=pk)
    form = f.ReservationForm(request.POST or None, instance=reservation)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Бронювання оновлено.')
        return redirect(f"{_url('reservation_list')}?date={reservation.date:%Y-%m-%d}")
    return render(request, 'restaurant/form.html', {
        'form': form, 'title': f'Редагування бронювання #{pk}', 'back': 'reservation_list'})


@role_required(ROLE_MAITRE)
@require_POST
def reservation_cancel(request, pk):
    reservation = get_object_or_404(m.Reservation, pk=pk, status=m.Reservation.ACTIVE)
    reservation.status = m.Reservation.CANCELLED
    reservation.save(update_fields=['status'])
    messages.info(request, f'Бронювання {reservation.client_name} скасовано.')
    return redirect(f"{_url('reservation_list')}?date={reservation.date:%Y-%m-%d}")


@role_required(ROLE_MAITRE)
def seat_client(request):
    """Клієнт здав одяг у гардероб → метрдотель садить його за столик і викликає офіціанта."""
    initial = {}
    reservation = None
    if request.GET.get('reservation'):
        reservation = get_object_or_404(m.Reservation, pk=request.GET['reservation'],
                                        status=m.Reservation.ACTIVE)
        initial.update(table=reservation.table, client_name=reservation.client_name,
                       guests=reservation.guests, reservation=reservation.pk)
    elif request.GET.get('table'):
        initial['table'] = request.GET['table']
    taken = set(m.Visit.objects.filter(coat_returned=False).exclude(coat_ticket=None)
                .values_list('coat_ticket', flat=True))
    initial.setdefault('coat_ticket', next(n for n in range(1, 1000) if n not in taken))

    form = f.SeatClientForm(request.POST or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        visit = form.save(commit=False)
        visit.maitre = request.user
        # Чужий столик, заброньований на найближчі 2 години, не можна віддати без бронювання
        if not visit.reservation:
            now = timezone.localtime()
            soon = [r for r in visit.table.reservations_on(now.date())
                    if 0 <= (r.time.hour * 60 + r.time.minute) - (now.hour * 60 + now.minute) < 120]
            if soon:
                form.add_error('table', f'Столик заброньовано на {soon[0].time:%H:%M} '
                                        f'({soon[0].client_name}). Оберіть інший столик.')
                return render(request, 'restaurant/maitre/seat.html', {'form': form})
        visit.save()
        if visit.reservation:
            visit.reservation.status = m.Reservation.ARRIVED
            visit.reservation.save(update_fields=['status'])
        waiter = visit.waiter.get_full_name() or visit.waiter.username
        messages.success(request, f'Клієнта розміщено за столиком №{visit.table.number}. '
                                  f'Викликано офіціанта: {waiter}.')
        return redirect('hall')
    return render(request, 'restaurant/maitre/seat.html', {'form': form, 'reservation': reservation})


@role_required(ROLE_MAITRE)
def cloakroom(request):
    """Гардероб: видані номерки та повернення одягу."""
    visits = m.Visit.objects.exclude(coat_ticket=None).filter(coat_returned=False) \
        .select_related('table')
    return render(request, 'restaurant/maitre/cloakroom.html', {'visits': visits})


@role_required(ROLE_MAITRE)
@require_POST
def coat_return(request, pk):
    visit = get_object_or_404(m.Visit, pk=pk)
    visit.coat_returned = True
    visit.save(update_fields=['coat_returned'])
    messages.success(request, f'Одяг за номерком {visit.coat_ticket} видано.')
    return redirect('cloakroom')


# ================================================================ Офіціант
def _waiter_visits(user):
    qs = m.Visit.objects.filter(status__in=m.Visit.ACTIVE_STATUSES).select_related('table')
    return qs if has_role(user, ROLE_ADMIN) else qs.filter(waiter=user)


@role_required(ROLE_WAITER)
def waiter_home(request):
    visits = _waiter_visits(request.user).prefetch_related('orders')
    ready = m.Order.objects.filter(status=m.Order.READY, visit__in=visits)
    return render(request, 'restaurant/waiter/home.html', {'visits': visits, 'ready_orders': ready})


def _get_visit_for(user, pk):
    visit = get_object_or_404(m.Visit.objects.select_related('table', 'waiter'), pk=pk)
    if not has_role(user, ROLE_ADMIN) and visit.waiter != user:
        raise PermissionDenied('Цей столик обслуговує інший офіціант.')
    return visit


@role_required(ROLE_WAITER)
def visit_detail(request, pk):
    visit = _get_visit_for(request.user, pk)
    orders = visit.orders.prefetch_related('items__dish')
    return render(request, 'restaurant/waiter/visit.html', {'visit': visit, 'orders': orders})


@role_required(ROLE_WAITER)
def show_menu(request):
    """Меню, яке офіціант приносить клієнту."""
    today = timezone.localdate()
    menu = m.Menu.for_date(today)
    groups = _group_dishes(menu.dishes.filter(is_active=True) if menu else [])
    return render(request, 'restaurant/waiter/menu.html', {'menu': menu, 'groups': groups,
                                                           'today': today})


def _group_dishes(dishes):
    groups = {}
    labels = dict(m.Dish.CATEGORY_CHOICES)
    for d in dishes:
        groups.setdefault(labels[d.category], []).append(d)
    order = [label for _, label in m.Dish.CATEGORY_CHOICES]
    return [(k, groups[k]) for k in order if k in groups]


@role_required(ROLE_WAITER)
def order_create(request, visit_pk):
    """Офіціант записує замовлення на бланку і передає його шеф-кухарю."""
    visit = _get_visit_for(request.user, visit_pk)
    if not visit.is_active:
        messages.error(request, 'Обслуговування вже завершене.')
        return redirect('visit_detail', pk=visit.pk)
    menu = m.Menu.for_date(timezone.localdate())
    dishes = list(menu.dishes.filter(is_active=True)) if menu else []
    note_form = f.OrderNoteForm(request.POST or None)

    if request.method == 'POST' and note_form.is_valid():
        chosen = []
        errors = []
        for dish in dishes:
            try:
                qty = int(request.POST.get(f'qty_{dish.pk}') or 0)
            except ValueError:
                qty = 0
            if qty > 0:
                if not dish.can_cook(qty):
                    errors.append(f'«{dish.name}»: можна приготувати лише {dish.max_portions()} порц.')
                chosen.append((dish, qty))
        if not chosen:
            errors.append('Оберіть хоча б одну страву.')
        if errors:
            for e in errors:
                messages.error(request, e)
        else:
            with transaction.atomic():
                order = m.Order.objects.create(visit=visit, waiter=request.user,
                                               note=note_form.cleaned_data['note'])
                for dish, qty in chosen:
                    m.OrderItem.objects.create(order=order, dish=dish, quantity=qty, price=dish.price)
                if visit.status == m.Visit.SEATED:
                    visit.status = m.Visit.SERVING
                    visit.save(update_fields=['status'])
            messages.success(request, f'Бланк #{order.pk} передано шеф-кухарю.')
            return redirect('visit_detail', pk=visit.pk)

    return render(request, 'restaurant/waiter/order_form.html', {
        'visit': visit, 'groups': _group_dishes(dishes), 'note_form': note_form, 'menu': menu})


@role_required(ROLE_WAITER)
@require_POST
def visit_accept(request, pk):
    """Офіціант прийняв виклик метрдотеля і підійшов до столика."""
    visit = _get_visit_for(request.user, pk)
    if visit.status == m.Visit.SEATED:
        visit.status = m.Visit.SERVING
        visit.save(update_fields=['status'])
    return redirect('visit_detail', pk=pk)


@role_required(ROLE_WAITER)
@require_POST
def order_serve(request, pk):
    order = get_object_or_404(m.Order, pk=pk, status=m.Order.READY)
    _get_visit_for(request.user, order.visit_id)
    order.status = m.Order.SERVED
    order.save(update_fields=['status', 'updated_at'])
    messages.success(request, f'Бланк #{order.pk} подано клієнту.')
    if request.POST.get('next') == 'visit':
        return redirect('visit_detail', pk=order.visit_id)
    return redirect('waiter_home')


@role_required(ROLE_WAITER)
@require_POST
def order_cancel(request, pk):
    order = get_object_or_404(m.Order, pk=pk, status=m.Order.NEW)
    _get_visit_for(request.user, order.visit_id)
    order.status = m.Order.CANCELLED
    order.save(update_fields=['status', 'updated_at'])
    messages.info(request, f'Бланк #{order.pk} скасовано.')
    return redirect('visit_detail', pk=order.visit_id)


@role_required(ROLE_WAITER)
def visit_pay(request, pk):
    """Клієнт розплачується і отримує чек."""
    visit = _get_visit_for(request.user, pk)
    if not visit.is_active:
        return redirect('receipt', pk=visit.payment.pk) if hasattr(visit, 'payment') \
            else redirect('waiter_home')
    unfinished = visit.orders.filter(status__in=[m.Order.NEW, m.Order.COOKING, m.Order.READY])
    amount = visit.total()
    form = f.PaymentForm(request.POST or None, amount=amount)
    if request.method == 'POST':
        if unfinished.exists():
            messages.error(request, 'Не всі замовлення подано клієнту.')
        elif amount <= 0:
            messages.error(request, 'Немає замовлень для оплати.')
        elif form.is_valid():
            with transaction.atomic():
                payment = form.save(commit=False)
                payment.visit = visit
                payment.amount = amount
                payment.cashier = request.user
                if payment.method == m.Payment.CARD:
                    payment.received = amount
                payment.save()
                visit.status = m.Visit.PAID
                visit.finished_at = timezone.now()
                visit.save(update_fields=['status', 'finished_at'])
            messages.success(request, 'Оплату прийнято. Видайте клієнту чек.')
            return redirect('receipt', pk=payment.pk)
    return render(request, 'restaurant/waiter/pay.html', {
        'visit': visit, 'amount': amount, 'form': form, 'unfinished': unfinished})


@login_required
def receipt(request, pk):
    payment = get_object_or_404(m.Payment.objects.select_related('visit__table', 'cashier'), pk=pk)
    items = m.OrderItem.objects.filter(order__visit=payment.visit) \
        .exclude(order__status=m.Order.CANCELLED).select_related('dish')
    return render(request, 'restaurant/waiter/receipt.html', {'payment': payment, 'items': items})


# ================================================================ Шеф-кухар
@role_required(ROLE_CHEF)
def kitchen(request):
    """Черга бланків замовлень на кухні."""
    active = m.Order.objects.filter(status__in=[m.Order.NEW, m.Order.COOKING, m.Order.READY]) \
        .select_related('visit__table', 'waiter').prefetch_related('items__dish')
    return render(request, 'restaurant/chef/kitchen.html', {
        'new': [o for o in active if o.status == m.Order.NEW],
        'cooking': [o for o in active if o.status == m.Order.COOKING],
        'ready': [o for o in active if o.status == m.Order.READY],
    })


@role_required(ROLE_CHEF)
@require_POST
def order_status(request, pk):
    order = get_object_or_404(m.Order, pk=pk)
    action = request.POST.get('action')
    if action == 'cook' and order.status == m.Order.NEW:
        missing = order.missing_products()
        if missing:
            names = ', '.join(f'{p.name} (потрібно {q}, є {p.quantity})' for p, q in missing)
            messages.error(request, f'Недостатньо продуктів: {names}')
            return redirect('kitchen')
        with transaction.atomic():
            order.write_off_products()
            order.status = m.Order.COOKING
            order.save(update_fields=['status', 'updated_at'])
        messages.success(request, f'Бланк #{order.pk}: почали готувати, продукти списано.')
    elif action == 'ready' and order.status == m.Order.COOKING:
        order.status = m.Order.READY
        order.save(update_fields=['status', 'updated_at'])
        messages.success(request, f'Бланк #{order.pk} готовий — офіціанта повідомлено.')
    else:
        messages.error(request, 'Неможлива зміна статусу.')
    return redirect('kitchen')


@role_required(ROLE_CHEF)
def product_list(request):
    products = m.Product.objects.all()
    return render(request, 'restaurant/chef/products.html', {'products': products})


@role_required(ROLE_CHEF)
def product_edit(request, pk=None):
    product = get_object_or_404(m.Product, pk=pk) if pk else None
    form = f.ProductForm(request.POST or None, instance=product)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Продукт збережено.')
        return redirect('product_list')
    title = f'Продукт: {product.name}' if product else 'Новий продукт'
    return render(request, 'restaurant/form.html', {'form': form, 'title': title,
                                                    'back': 'product_list'})


@role_required(ROLE_CHEF)
def menu_list(request):
    today = timezone.localdate()
    menus = m.Menu.objects.annotate(n=Count('dishes'))[:30]
    return render(request, 'restaurant/chef/menu_list.html', {
        'menus': menus, 'today': today, 'tomorrow': today + timedelta(days=1)})


@role_required(ROLE_CHEF)
def menu_edit(request):
    """Шеф-кухар складає меню на дату, виходячи з наявних продуктів."""
    date = _date_param(request, timezone.localdate() + timedelta(days=1))
    menu = m.Menu.objects.filter(date=date).first()
    initial = {'dishes': menu.dishes.all() if menu else
               [d for d in m.Dish.objects.filter(is_active=True) if d.can_cook()]}
    form = f.MenuForm(request.POST or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        menu, _ = m.Menu.objects.get_or_create(date=date)
        menu.created_by = request.user
        menu.save()
        menu.dishes.set(form.cleaned_data['dishes'])
        messages.success(request, f'Меню на {date:%d.%m.%Y} збережено '
                                  f'({menu.dishes.count()} страв) і передано адміністратору.')
        return redirect('menu_list')
    dishes = [(d, d.max_portions()) for d in m.Dish.objects.filter(is_active=True)
              .prefetch_related('ingredients__product')]
    selected = {str(x.pk) if hasattr(x, 'pk') else str(x)
                for x in (form['dishes'].value() or [])}
    return render(request, 'restaurant/chef/menu_edit.html', {
        'form': form, 'date': date, 'dishes': dishes, 'selected': selected, 'menu': menu})


@role_required(ROLE_CHEF)
def supply_create(request):
    """Шеф-кухар оформлює замовлення на продукти для адміністратора."""
    supply = m.SupplyOrder(created_by=request.user)
    form = f.SupplyOrderForm(request.POST or None, instance=supply)
    initial = []
    if request.method == 'GET':
        initial = [{'product': p.pk, 'quantity': (p.min_quantity * 2 - p.quantity).quantize(Decimal('1'))}
                   for p in m.Product.objects.all() if p.is_low]
    formset = f.SupplyItemFormSet(request.POST or None, instance=supply, initial=initial)
    if initial:
        formset.extra = max(len(initial), formset.extra)
    if request.method == 'POST' and form.is_valid() and formset.is_valid():
        with transaction.atomic():
            supply = form.save()
            formset.instance = supply
            formset.save()
        messages.success(request, f'Замовлення продуктів #{supply.pk} передано адміністратору.')
        return redirect('supply_list')
    return render(request, 'restaurant/chef/supply_form.html', {'form': form, 'formset': formset})


# ================================================================ Адміністратор
@role_required(ROLE_CHEF)
def supply_list(request):
    orders = m.SupplyOrder.objects.select_related('created_by', 'supplier') \
        .prefetch_related('items__product')
    status = request.GET.get('status')
    if status:
        orders = orders.filter(status=status)
    return render(request, 'restaurant/admin/supply_list.html', {
        'orders': orders, 'status': status, 'statuses': m.SupplyOrder.STATUS_CHOICES})


@role_required()
def supply_process(request, pk):
    """Адміністратор зв'язується з постачальником, вказує ціни та день поставки."""
    supply = get_object_or_404(m.SupplyOrder, pk=pk)
    if supply.status not in (m.SupplyOrder.NEW, m.SupplyOrder.ORDERED):
        messages.error(request, 'Це замовлення вже оплачено або закрито.')
        return redirect('supply_list')
    form = f.SupplyProcessForm(request.POST or None, instance=supply)
    formset = f.SupplyPriceFormSet(request.POST or None, instance=supply)
    if request.method == 'POST' and form.is_valid() and formset.is_valid():
        with transaction.atomic():
            supply = form.save(commit=False)
            supply.status = m.SupplyOrder.ORDERED
            supply.processed_by = request.user
            supply.save()
            formset.save()
        messages.success(request, f'Замовлення #{supply.pk} передано постачальнику '
                                  f'«{supply.supplier}», поставка {supply.delivery_date:%d.%m.%Y}.')
        return redirect('supply_list')
    return render(request, 'restaurant/admin/supply_process.html', {
        'supply': supply, 'form': form, 'formset': formset})


@role_required()
@require_POST
def supply_action(request, pk):
    supply = get_object_or_404(m.SupplyOrder, pk=pk)
    action = request.POST.get('action')
    if action == 'pay' and supply.status == m.SupplyOrder.ORDERED:
        supply.status = m.SupplyOrder.PAID
        supply.paid_at = timezone.now()
        supply.save(update_fields=['status', 'paid_at'])
        messages.success(request, f'Замовлення #{supply.pk} оплачено ({supply.total()} грн).')
    elif action == 'deliver' and supply.status == m.SupplyOrder.PAID:
        supply.receive()
        messages.success(request, f'Поставку #{supply.pk} прийнято, залишки продуктів оновлено.')
    elif action == 'cancel' and supply.status in (m.SupplyOrder.NEW, m.SupplyOrder.ORDERED):
        supply.status = m.SupplyOrder.CANCELLED
        supply.save(update_fields=['status'])
        messages.info(request, f'Замовлення #{supply.pk} скасовано.')
    else:
        messages.error(request, 'Неможлива дія для цього замовлення.')
    return redirect('supply_list')


@role_required()
def supplier_list(request):
    return render(request, 'restaurant/admin/suppliers.html',
                  {'suppliers': m.Supplier.objects.all()})


@role_required()
def supplier_edit(request, pk=None):
    supplier = get_object_or_404(m.Supplier, pk=pk) if pk else None
    form = f.SupplierForm(request.POST or None, instance=supplier)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Постачальника збережено.')
        return redirect('supplier_list')
    return render(request, 'restaurant/form.html', {
        'form': form, 'title': 'Постачальник' if supplier else 'Новий постачальник',
        'back': 'supplier_list'})


@role_required()
def day_report(request):
    """Звіт наприкінці робочого дня: виручка, бронювання і меню на наступний день."""
    date = _date_param(request)
    next_day = date + timedelta(days=1)
    revenue = m.DailyReport.revenue_for(date)
    reservations = m.Reservation.objects.filter(date=next_day, status=m.Reservation.ACTIVE) \
        .select_related('table')
    next_menu = m.Menu.objects.filter(date=next_day).first()
    top_dishes = m.OrderItem.objects.filter(order__visit__payment__created_at__date=date) \
        .exclude(order__status=m.Order.CANCELLED) \
        .values('dish__name').annotate(qty=Sum('quantity')).order_by('-qty')[:5]
    waiters = m.Payment.objects.filter(created_at__date=date) \
        .values('visit__waiter__first_name', 'visit__waiter__last_name', 'visit__waiter__username') \
        .annotate(total=Sum('amount'), n=Count('id')).order_by('-total')
    saved = m.DailyReport.objects.filter(date=date).first()

    if request.method == 'POST':
        saved, _ = m.DailyReport.objects.update_or_create(date=date, defaults={
            'revenue': revenue['total'], 'cash_revenue': revenue['cash'],
            'card_revenue': revenue['card'], 'checks_count': revenue['count'],
            'reservations_next_day': reservations.count(),
            'next_day_menu_ready': next_menu is not None, 'created_by': request.user})
        messages.success(request, f'Звіт за {date:%d.%m.%Y} збережено.')
        return redirect(f"{_url('day_report')}?date={date:%Y-%m-%d}")

    return render(request, 'restaurant/admin/day_report.html', {
        'date': date, 'next_day': next_day, 'revenue': revenue, 'reservations': reservations,
        'next_menu': next_menu, 'next_menu_groups': _group_dishes(next_menu.dishes.all())
        if next_menu else [], 'top_dishes': top_dishes, 'waiters': waiters, 'saved': saved,
        'filter_form': f.DateFilterForm(initial={'date': date}),
    })


@role_required()
def report_history(request):
    return render(request, 'restaurant/admin/report_history.html',
                  {'reports': m.DailyReport.objects.select_related('created_by')})


def _url(name):
    return reverse(name)


def csrf_failure(request, reason=''):
    """Застаріла форма (вхід під іншим користувачем в іншій вкладці, кнопка «Назад»):
    замість сторінки 403 повертаємо користувача назад зі зрозумілим повідомленням."""
    if request.path == reverse('logout'):
        logout(request)
        return redirect('login')
    messages.warning(request, 'Сторінка застаріла (можливо, ви увійшли під іншим користувачем '
                              'в іншій вкладці). Дію не виконано — повторіть її ще раз.')
    referer = request.META.get('HTTP_REFERER')
    if referer and url_has_allowed_host_and_scheme(referer, allowed_hosts={request.get_host()}):
        return redirect(referer)
    return redirect('dashboard' if request.user.is_authenticated else 'login')
