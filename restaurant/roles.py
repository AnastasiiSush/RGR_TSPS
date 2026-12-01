"""Перевірка ролей користувачів (ролі = групи Django)."""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from .models import ROLE_ADMIN, ROLE_CHEF, ROLE_MAITRE, ROLE_WAITER


def has_role(user, *roles):
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    return user.groups.filter(name__in=roles).exists()


def role_required(*roles):
    """Декоратор: доступ лише для користувачів із заданими ролями (і адміністратора)."""
    roles = roles + (ROLE_ADMIN,)

    def decorator(view):
        @login_required
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not has_role(request.user, *roles):
                raise PermissionDenied('Недостатньо прав для цієї дії.')
            return view(request, *args, **kwargs)
        return wrapper
    return decorator


def user_roles(user):
    if not user.is_authenticated:
        return []
    names = list(user.groups.values_list('name', flat=True))
    if user.is_superuser and ROLE_ADMIN not in names:
        names.append(ROLE_ADMIN)
    return names


__all__ = ['has_role', 'role_required', 'user_roles',
           'ROLE_ADMIN', 'ROLE_CHEF', 'ROLE_MAITRE', 'ROLE_WAITER']
