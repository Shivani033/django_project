import re
from datetime import timedelta

from django import forms
from django.utils import timezone

from .models import (
    BookingPayment,
    GigService,
    ServiceBooking,
    ServiceCategory,
    ServiceReview,
)


class GigFilterForm(forms.Form):
    """GET-based search and filter form for browsing cooperative gigs."""

    query = forms.CharField(
        required=False,
        label='Search',
        widget=forms.TextInput(attrs={'placeholder': 'Search plumbing, tutoring, garden...'}),
    )
    category = forms.ModelChoiceField(
        queryset=ServiceCategory.objects.all(),
        required=False,
        empty_label='All Categories',
    )
    max_rate = forms.DecimalField(
        required=False,
        min_value=0,
        decimal_places=2,
        label='Max Rate (Rs./hr)',
        widget=forms.NumberInput(attrs={'placeholder': 'e.g. 500'}),
    )
    availability = forms.ChoiceField(
        choices=[('', 'Any Availability')] + GigService.AVAILABILITY_CHOICES,
        required=False,
    )


class GigServiceForm(forms.ModelForm):
    """POST form for creating or editing a household/community gig service."""

    class Meta:
        model = GigService
        fields = (
            'category',
            'service_code',
            'title',
            'description',
            'neighborhood',
            'hourly_rate',
            'availability',
            'is_active',
        )
        widgets = {
            'service_code': forms.TextInput(attrs={'placeholder': 'e.g. PL-101'}),
            'title': forms.TextInput(attrs={'placeholder': 'e.g. Leak Repair & Tap Installation'}),
            'description': forms.Textarea(attrs={'rows': 4}),
            'neighborhood': forms.TextInput(attrs={'placeholder': 'e.g. Greenwood Block'}),
        }

    def clean_service_code(self):
        code = self.cleaned_data['service_code'].strip().upper()
        if not re.match(r'^[A-Z]{2}-[0-9]{3}$', code):
            raise forms.ValidationError(
                'Service code must follow AA-000 format (2 uppercase letters, hyphen, 3 digits, e.g. PL-101).'
            )
        return code

    def clean_hourly_rate(self):
        rate = self.cleaned_data['hourly_rate']
        if rate < 50 or rate > 5000:
            raise forms.ValidationError(
                'Cooperative hourly rate must be between Rs. 50 and Rs. 5000.'
            )
        return rate


class AddToCartForm(forms.Form):
    """POST form to add a cooperative service to the user's Hire Cart."""

    requested_date = forms.DateField(
        widget=forms.DateInput(attrs={'type': 'date'}),
        label='Preferred Date',
    )
    hours = forms.IntegerField(
        min_value=1,
        max_value=12,
        initial=2,
        label='Estimated Hours',
        widget=forms.NumberInput(attrs={'min': 1, 'max': 12}),
    )
    notes = forms.CharField(
        required=False,
        label='Work Notes',
        widget=forms.Textarea(attrs={'rows': 2, 'placeholder': 'Describe the work or preferred time slot'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            self.fields['requested_date'].initial = timezone.localdate() + timedelta(days=1)

    def clean_requested_date(self):
        requested_date = self.cleaned_data['requested_date']
        if requested_date < timezone.localdate():
            raise forms.ValidationError('Requested service date cannot be in the past.')
        return requested_date


class CheckoutPaymentForm(forms.Form):
    """POST form for confirming service address and payment (including UPI QR UTR)."""

    service_address = forms.CharField(
        max_length=200,
        label='Service Address',
        widget=forms.TextInput(attrs={'placeholder': 'House / Flat No., Block, Landmark'}),
    )
    payment_method = forms.ChoiceField(
        choices=BookingPayment.METHOD_CHOICES,
        initial='upi',
        widget=forms.RadioSelect,
        label='Select Payment Method',
    )
    upi_id = forms.CharField(
        max_length=80,
        required=False,
        label='Your UPI ID or 12-Digit UTR Reference (after scanning QR)',
        widget=forms.TextInput(attrs={'placeholder': 'e.g. name@okicici or 412345678901'}),
    )
    cardholder_name = forms.CharField(
        max_length=80,
        required=False,
        label='Cardholder Name (if paying by Card)',
        widget=forms.TextInput(attrs={'placeholder': 'Name on card'}),
    )
    card_last4 = forms.CharField(
        max_length=4,
        required=False,
        label='Card Last 4 Digits (if paying by Card)',
        widget=forms.TextInput(attrs={'placeholder': 'e.g. 4242', 'maxlength': 4}),
    )

    def clean(self):
        cleaned = super().clean()
        method = cleaned.get('payment_method')
        upi_val = (cleaned.get('upi_id') or '').strip()
        cardholder = (cleaned.get('cardholder_name') or '').strip()
        card_last4 = (cleaned.get('card_last4') or '').strip()

        if method == 'razorpay':
            raise forms.ValidationError(
                'Please complete payment in the Razorpay window or select another payment method.'
            )
        if method == 'upi':
            is_upi_id = bool(re.match(r'^[a-zA-Z0-9._-]{2,}@[a-zA-Z]{2,}$', upi_val))
            is_utr = bool(re.match(r'^[0-9]{12}$', upi_val))
            if not (is_upi_id or is_utr):
                self.add_error(
                    'upi_id',
                    'Invalid UPI/UTR. Enter a valid UPI ID (e.g. name@okicici) or a 12-digit numeric UTR reference.',
                )
        elif method == 'card':
            if not cardholder:
                self.add_error('cardholder_name', 'Please enter the cardholder name.')
            if not re.match(r'^[0-9]{4}$', card_last4):
                self.add_error('card_last4', 'Enter the last 4 digits of your card.')
        return cleaned


class BookingRequestForm(forms.ModelForm):
    """Legacy/direct booking validation helper."""

    class Meta:
        model = ServiceBooking
        fields = ('requested_date', 'hours', 'service_address', 'notes')
        widgets = {
            'requested_date': forms.DateInput(attrs={'type': 'date'}),
            'hours': forms.NumberInput(attrs={'min': 1, 'max': 12}),
            'service_address': forms.TextInput(attrs={'placeholder': 'House / Flat no. and block'}),
            'notes': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Describe the work or preferred time slot'}),
        }

    def clean_requested_date(self):
        requested_date = self.cleaned_data['requested_date']
        if requested_date < timezone.localdate():
            raise forms.ValidationError('Requested service date cannot be in the past.')
        return requested_date

    def clean_hours(self):
        hours = self.cleaned_data['hours']
        if hours < 1 or hours > 12:
            raise forms.ValidationError('Booking duration must be between 1 and 12 hours.')
        return hours


class ServiceReviewForm(forms.ModelForm):
    """POST form for leaving a rating and comment on a completed booking."""

    rating = forms.TypedChoiceField(
        choices=[(i, f'{i} Star{"s" if i > 1 else ""}') for i in range(5, 0, -1)],
        coerce=int,
    )

    class Meta:
        model = ServiceReview
        fields = ('rating', 'comment')
        widgets = {
            'comment': forms.Textarea(attrs={'rows': 3, 'placeholder': 'How was your cooperative service experience?'}),
        }

    def clean_comment(self):
        comment = self.cleaned_data['comment'].strip()
        if len(comment) < 5:
            raise forms.ValidationError('Please enter at least 5 characters in your review.')
        return comment
