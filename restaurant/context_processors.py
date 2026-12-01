from .models import ROLE_ADMIN, ROLE_CHEF, ROLE_MAITRE, ROLE_WAITER
from .roles import user_roles


def roles(request):
    names = user_roles(request.user)
    is_admin = ROLE_ADMIN in names
    return {
        'user_roles': names,
        'is_admin': is_admin,
        'is_maitre': is_admin or ROLE_MAITRE in names,
        'is_waiter': is_admin or ROLE_WAITER in names,
        'is_chef': is_admin or ROLE_CHEF in names,
    }
