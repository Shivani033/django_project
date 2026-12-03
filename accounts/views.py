import logging

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from services.models import Notification, ServiceBooking
from services.notifications import send_login_alert_email, send_welcome_email

from .forms import MemberLoginForm, MemberProfileForm, MemberRegistrationForm
from .models import MemberProfile

logger = logging.getLogger('accounts')


def register_view(request):
    """Register a new cooperative member, send welcome email, and sign in."""
    if request.user.is_authenticated:
        return redirect('services:home')

    if request.method == 'POST':
        form = MemberRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            send_welcome_email(user)
            logger.info('New member registered: %s', user.username)
            messages.success(
                request,
                f'Welcome to NeighborCoop, {user.first_name or user.username}! A confirmation email has been sent to {user.email}.',
            )
            response = redirect('services:home')
            response.set_cookie('coop_area', user.profile.neighborhood, max_age=60 * 60 * 24 * 30)
            return response
    else:
        form = MemberRegistrationForm()

    return render(request, 'accounts/register.html', {'form': form})


def login_view(request):
    """View-based user login that triggers login notification email."""
    if request.user.is_authenticated:
        return redirect('services:home')

    if request.method == 'POST':
        form = MemberLoginForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)

            if not form.cleaned_data.get('remember_me'):
                request.session.set_expiry(0)

            send_login_alert_email(user)
            logger.info('User logged in: %s', user.username)
            messages.success(request, f'Welcome back, {user.first_name or user.username}!')

            next_url = request.POST.get('next') or request.GET.get('next')
            response = redirect(next_url or 'services:home')
            if hasattr(user, 'profile'):
                response.set_cookie('coop_area', user.profile.neighborhood, max_age=60 * 60 * 24 * 30)
            return response
    else:
        form = MemberLoginForm(request)

    return render(
        request,
        'accounts/login.html',
        {'form': form, 'next': request.GET.get('next', '')},
    )


def logout_view(request):
    """Log out the current user and redirect cleanly."""
    if request.method == 'POST':
        logout(request)
        messages.info(request, 'You have been signed out.')
        return redirect('services:home')
    return redirect('services:home')


@login_required
def profile_view(request):
    """Redirect profile route directly to Services Hired."""
    return redirect('services:my_hires')
