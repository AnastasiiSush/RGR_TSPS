from django.urls import path

from . import api, views

urlpatterns = [
    path('', views.dashboard, name='dashboard'),

    # Метрдотель
    path('hall/', views.hall, name='hall'),
    path('reservations/', views.reservation_list, name='reservation_list'),
    path('reservations/new/', views.reservation_create, name='reservation_create'),
    path('reservations/<int:pk>/edit/', views.reservation_edit, name='reservation_edit'),
    path('reservations/<int:pk>/cancel/', views.reservation_cancel, name='reservation_cancel'),
    path('seat/', views.seat_client, name='seat_client'),
    path('cloakroom/', views.cloakroom, name='cloakroom'),
    path('cloakroom/<int:pk>/return/', views.coat_return, name='coat_return'),

    # Офіціант
    path('waiter/', views.waiter_home, name='waiter_home'),
    path('waiter/menu/', views.show_menu, name='show_menu'),
    path('visits/<int:pk>/', views.visit_detail, name='visit_detail'),
    path('visits/<int:pk>/accept/', views.visit_accept, name='visit_accept'),
    path('visits/<int:visit_pk>/order/', views.order_create, name='order_create'),
    path('visits/<int:pk>/pay/', views.visit_pay, name='visit_pay'),
    path('orders/<int:pk>/serve/', views.order_serve, name='order_serve'),
    path('orders/<int:pk>/cancel/', views.order_cancel, name='order_cancel'),
    path('receipts/<int:pk>/', views.receipt, name='receipt'),

    # Шеф-кухар
    path('kitchen/', views.kitchen, name='kitchen'),
    path('kitchen/orders/<int:pk>/status/', views.order_status, name='order_status'),
    path('products/', views.product_list, name='product_list'),
    path('products/new/', views.product_edit, name='product_create'),
    path('products/<int:pk>/', views.product_edit, name='product_edit'),
    path('menus/', views.menu_list, name='menu_list'),
    path('menus/edit/', views.menu_edit, name='menu_edit'),
    path('supply/new/', views.supply_create, name='supply_create'),

    # Адміністратор
    path('supply/', views.supply_list, name='supply_list'),
    path('supply/<int:pk>/process/', views.supply_process, name='supply_process'),
    path('supply/<int:pk>/action/', views.supply_action, name='supply_action'),
    path('suppliers/', views.supplier_list, name='supplier_list'),
    path('suppliers/new/', views.supplier_edit, name='supplier_create'),
    path('suppliers/<int:pk>/', views.supplier_edit, name='supplier_edit'),
    path('report/', views.day_report, name='day_report'),
    path('report/history/', views.report_history, name='report_history'),

    # JSON API (Postman)
    path('api/tables/', api.tables, name='api_tables'),
    path('api/menu/', api.menu, name='api_menu'),
    path('api/reservations/', api.reservations, name='api_reservations'),
    path('api/orders/', api.orders, name='api_orders'),
    path('api/products/', api.products, name='api_products'),
    path('api/report/', api.report, name='api_report'),
]
