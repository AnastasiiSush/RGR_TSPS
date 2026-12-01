from django.contrib import admin

from . import models as m


class DishIngredientInline(admin.TabularInline):
    model = m.DishIngredient
    extra = 1


class OrderItemInline(admin.TabularInline):
    model = m.OrderItem
    extra = 0


class SupplyOrderItemInline(admin.TabularInline):
    model = m.SupplyOrderItem
    extra = 0


@admin.register(m.Table)
class TableAdmin(admin.ModelAdmin):
    list_display = ('number', 'seats', 'location', 'is_active')
    list_editable = ('is_active',)


@admin.register(m.Reservation)
class ReservationAdmin(admin.ModelAdmin):
    list_display = ('client_name', 'phone', 'table', 'date', 'time', 'guests', 'status')
    list_filter = ('status', 'date')
    search_fields = ('client_name', 'phone')


@admin.register(m.Visit)
class VisitAdmin(admin.ModelAdmin):
    list_display = ('id', 'table', 'client_name', 'guests', 'waiter', 'status', 'started_at')
    list_filter = ('status', 'waiter')


@admin.register(m.Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('name', 'unit', 'quantity', 'min_quantity')
    search_fields = ('name',)


@admin.register(m.Dish)
class DishAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'price', 'is_active')
    list_filter = ('category', 'is_active')
    inlines = [DishIngredientInline]


@admin.register(m.Menu)
class MenuAdmin(admin.ModelAdmin):
    list_display = ('date', 'created_by', 'created_at')
    filter_horizontal = ('dishes',)


@admin.register(m.Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('id', 'visit', 'waiter', 'status', 'created_at')
    list_filter = ('status',)
    inlines = [OrderItemInline]


@admin.register(m.Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ('id', 'visit', 'amount', 'method', 'cashier', 'created_at')
    list_filter = ('method',)


@admin.register(m.Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ('name', 'contact_person', 'phone', 'email')


@admin.register(m.SupplyOrder)
class SupplyOrderAdmin(admin.ModelAdmin):
    list_display = ('id', 'created_by', 'supplier', 'status', 'delivery_date', 'created_at')
    list_filter = ('status',)
    inlines = [SupplyOrderItemInline]


@admin.register(m.DailyReport)
class DailyReportAdmin(admin.ModelAdmin):
    list_display = ('date', 'revenue', 'checks_count', 'reservations_next_day', 'created_by')
