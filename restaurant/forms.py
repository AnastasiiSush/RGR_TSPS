from django import forms
from django.contrib.auth import get_user_model
from django.forms import inlineformset_factory

from . import models as m

User = get_user_model()


class BootstrapMixin:
    """Додає CSS-класи Bootstrap до всіх полів форми."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, (forms.CheckboxInput, forms.CheckboxSelectMultiple)):
                widget.attrs.setdefault('class', 'form-check-input')
            elif isinstance(widget, forms.Select):
                widget.attrs.setdefault('class', 'form-select')
            else:
                widget.attrs.setdefault('class', 'form-control')


def waiters_qs():
    return User.objects.filter(groups__name=m.ROLE_WAITER, is_active=True).order_by('first_name')


class WaiterChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return obj.get_full_name() or obj.username


class ReservationForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = m.Reservation
        fields = ['client_name', 'phone', 'date', 'time', 'guests', 'table', 'comment']
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'time': forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['table'].queryset = m.Table.objects.filter(is_active=True)


class SeatClientForm(BootstrapMixin, forms.ModelForm):
    """Розміщення клієнта за столиком метрдотелем і виклик офіціанта."""
    waiter = WaiterChoiceField(queryset=User.objects.none(), label='Викликати офіціанта')

    class Meta:
        model = m.Visit
        fields = ['table', 'client_name', 'guests', 'coat_ticket', 'waiter', 'reservation']
        widgets = {'reservation': forms.HiddenInput()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        busy = m.Visit.objects.filter(status__in=m.Visit.ACTIVE_STATUSES).values('table')
        self.fields['table'].queryset = m.Table.objects.filter(is_active=True).exclude(pk__in=busy)
        self.fields['waiter'].queryset = waiters_qs()
        self.fields['reservation'].required = False


class OrderNoteForm(BootstrapMixin, forms.Form):
    note = forms.CharField(label='Примітка для кухні', required=False, max_length=200)


class PaymentForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = m.Payment
        fields = ['method', 'received']

    def __init__(self, *args, amount=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.amount = amount
        self.fields['received'].help_text = 'Для оплати готівкою — сума, яку дав клієнт.'

    def clean(self):
        data = super().clean()
        received = data.get('received')
        if data.get('method') == m.Payment.CASH and received is not None and self.amount is not None:
            if received < self.amount:
                raise forms.ValidationError('Отримана сума менша за суму до сплати.')
        return data


class ProductForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = m.Product
        fields = ['name', 'unit', 'quantity', 'min_quantity']


class MenuForm(BootstrapMixin, forms.Form):
    """Складання меню шеф-кухарем виходячи з наявних продуктів."""
    dishes = forms.ModelMultipleChoiceField(
        queryset=m.Dish.objects.filter(is_active=True),
        widget=forms.CheckboxSelectMultiple, label='Страви меню')

    def clean_dishes(self):
        dishes = self.cleaned_data['dishes']
        missing = [d.name for d in dishes if not d.can_cook()]
        if missing:
            raise forms.ValidationError(
                'Недостатньо продуктів для страв: ' + ', '.join(missing)
                + '. Оформіть замовлення продуктів адміністратору.')
        return dishes


class SupplyOrderForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = m.SupplyOrder
        fields = ['comment']


SupplyItemFormSet = inlineformset_factory(
    m.SupplyOrder, m.SupplyOrderItem, fields=['product', 'quantity'],
    extra=4, can_delete=False, min_num=1, validate_min=True,
    widgets={'product': forms.Select(attrs={'class': 'form-select'}),
             'quantity': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.001'})})


class SupplyProcessForm(BootstrapMixin, forms.ModelForm):
    """Адміністратор: вибір постачальника і дня поставки."""

    class Meta:
        model = m.SupplyOrder
        fields = ['supplier', 'delivery_date']
        widgets = {'delivery_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['supplier'].required = True
        self.fields['delivery_date'].required = True


SupplyPriceFormSet = inlineformset_factory(
    m.SupplyOrder, m.SupplyOrderItem, fields=['price'], extra=0, can_delete=False,
    widgets={'price': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'})})


class SupplierForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = m.Supplier
        fields = ['name', 'contact_person', 'phone', 'email', 'products_note']


class DateFilterForm(forms.Form):
    date = forms.DateField(label='Дата', required=False,
                           widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'},
                                                  format='%Y-%m-%d'))
