import re

from django import forms
from django.utils import timezone

from .models import GigService, ServiceBooking, ServiceCategory, ServiceReview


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
        label='Max Rate (INR/hr)',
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


class BookingRequestForm(forms.ModelForm):
    """POST form for requesting a cooperative gig booking."""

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
