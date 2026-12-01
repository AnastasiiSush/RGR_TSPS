"""Простий JSON API для перевірки в Postman.

Авторизація: сесія браузера або HTTP Basic Auth (логін/пароль користувача системи).
"""
import base64
import json
from datetime import date as date_cls
from datetime import time as time_cls
from datetime import timedelta
from functools import wraps

from django.contrib.auth import authenticate
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from . import models as m
from .roles import ROLE_ADMIN, ROLE_CHEF, ROLE_MAITRE, ROLE_WAITER, has_role


def api_auth(*roles):
    def decorator(view):
        @csrf_exempt
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            user = request.user if request.user.is_authenticated else None
            header = request.META.get('HTTP_AUTHORIZATION', '')
            if user is None and header.startswith('Basic '):
                try:
                    username, password = base64.b64decode(header[6:]).decode().split(':', 1)
                    user = authenticate(request, username=username, password=password)
                except (ValueError, UnicodeDecodeError):
                    user = None
            if user is None:
                resp = JsonResponse({'error': 'Потрібна авторизація'}, status=401)
                resp['WWW-Authenticate'] = 'Basic realm="restaurant"'
                return resp
            if roles and not has_role(user, *roles, ROLE_ADMIN):
                return JsonResponse({'error': 'Недостатньо прав'}, status=403)
            request.api_user = user
            return view(request, *args, **kwargs)
        return wrapper
    return decorator


def _date(request):
    try:
        return date_cls.fromisoformat(request.GET['date'])
    except (KeyError, ValueError):
        return timezone.localdate()


@api_auth()
def tables(request):
    d = _date(request)
    data = [{'id': t.id, 'number': t.number, 'seats': t.seats, 'location': t.location,
             'state': t.state(d)} for t in m.Table.objects.filter(is_active=True)]
    return JsonResponse({'date': d.isoformat(), 'tables': data})


@api_auth()
def menu(request):
    d = _date(request)
    mn = m.Menu.for_date(d)
    dishes = [{'id': x.id, 'name': x.name, 'category': x.get_category_display(),
               'price': str(x.price), 'available_portions': x.max_portions()}
              for x in (mn.dishes.all() if mn else [])]
    return JsonResponse({'date': d.isoformat(), 'menu_date': mn.date.isoformat() if mn else None,
                         'dishes': dishes})


@api_auth(ROLE_MAITRE)
def reservations(request):
    if request.method == 'POST':
        try:
            body = json.loads(request.body or b'{}')
            r = m.Reservation(
                table=m.Table.objects.get(number=body['table_number']),
                client_name=body['client_name'], phone=body['phone'],
                date=date_cls.fromisoformat(body['date']), time=time_cls.fromisoformat(body['time']),
                guests=int(body.get('guests', 2)), comment=body.get('comment', ''),
                created_by=request.api_user)
            r.full_clean()
            r.save()
        except m.Table.DoesNotExist:
            return JsonResponse({'error': 'Столик не знайдено'}, status=400)
        except ValidationError as e:
            return JsonResponse({'error': e.messages}, status=400)
        except (KeyError, ValueError, json.JSONDecodeError) as e:
            return JsonResponse({'error': f'Некоректні дані: {e}'}, status=400)
        return JsonResponse({'id': r.id, 'status': r.status}, status=201)

    d = _date(request)
    data = [{'id': r.id, 'table': r.table.number, 'client_name': r.client_name, 'phone': r.phone,
             'time': r.time.strftime('%H:%M'), 'guests': r.guests, 'status': r.status}
            for r in m.Reservation.objects.filter(date=d).select_related('table')]
    return JsonResponse({'date': d.isoformat(), 'reservations': data})


@api_auth(ROLE_WAITER, ROLE_CHEF)
def orders(request):
    qs = m.Order.objects.select_related('visit__table', 'waiter').prefetch_related('items__dish')
    if request.GET.get('status'):
        qs = qs.filter(status=request.GET['status'])
    data = [{'id': o.id, 'table': o.visit.table.number, 'waiter': o.waiter.username,
             'status': o.status, 'created_at': o.created_at.isoformat(), 'total': str(o.total()),
             'items': [{'dish': i.dish.name, 'quantity': i.quantity, 'price': str(i.price)}
                       for i in o.items.all()]} for o in qs]
    return JsonResponse({'orders': data})


@api_auth(ROLE_CHEF)
def products(request):
    data = [{'id': p.id, 'name': p.name, 'unit': p.unit, 'quantity': str(p.quantity),
             'min_quantity': str(p.min_quantity), 'is_low': p.is_low}
            for p in m.Product.objects.all()]
    return JsonResponse({'products': data})


@api_auth(ROLE_ADMIN)
def report(request):
    d = _date(request)
    rev = m.DailyReport.revenue_for(d)
    next_day = d + timedelta(days=1)
    next_menu = m.Menu.objects.filter(date=next_day).first()
    return JsonResponse({
        'date': d.isoformat(),
        'revenue': str(rev['total']), 'cash': str(rev['cash']), 'card': str(rev['card']),
        'checks': rev['count'],
        'reservations_next_day': [
            {'table': r.table.number, 'time': r.time.strftime('%H:%M'), 'client_name': r.client_name}
            for r in m.Reservation.objects.filter(date=next_day, status=m.Reservation.ACTIVE)],
        'next_day_menu': [x.name for x in next_menu.dishes.all()] if next_menu else None,
    })
