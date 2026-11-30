from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import Group, User

from .models import MemberProfile


class MemberRegistrationForm(UserCreationForm):
    """Registration form creating a Django User, Group assignment, and MemberProfile."""

    first_name = forms.CharField(max_length=50, required=True)
    last_name = forms.CharField(max_length=50, required=True)
    email = forms.EmailField(required=True)
    role = forms.ChoiceField(choices=MemberProfile.ROLE_CHOICES, initial='member')
    neighborhood = forms.CharField(max_length=100, initial='Greenwood Block')
    phone = forms.CharField(max_length=20, required=False)

    class Meta:
        model = User
        fields = ('username', 'first_name', 'last_name', 'email', 'password1', 'password2')

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('An account with this email already exists.')
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.first_name = self.cleaned_data['first_name'].strip()
        user.last_name = self.cleaned_data['last_name'].strip()
        user.email = self.cleaned_data['email']
        if commit:
            user.save()
            role = self.cleaned_data['role']
            MemberProfile.objects.create(
                user=user,
                role=role,
                neighborhood=self.cleaned_data['neighborhood'].strip(),
                phone=self.cleaned_data['phone'].strip(),
            )
            group_name = 'Providers' if role in ('provider', 'both') else 'Members'
            group, _ = Group.objects.get_or_create(name=group_name)
            user.groups.add(group)
        return user


class MemberLoginForm(AuthenticationForm):
    """Login form with optional session persistence toggle."""

    remember_me = forms.BooleanField(
        required=False,
        initial=True,
        label='Keep me signed in for 7 days',
    )


class MemberProfileForm(forms.ModelForm):
    """Form for updating cooperative member profile details."""

    class Meta:
        model = MemberProfile
        fields = ('role', 'neighborhood', 'phone', 'bio')
        widgets = {
            'bio': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Share skills or household needs...'}),
        }
