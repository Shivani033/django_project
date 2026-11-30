import logging

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from .forms import MemberLoginForm, MemberProfileForm, MemberRegistrationForm
from .models import MemberProfile

logger = logging.getLogger('accounts')


def register_view(request):
    """Register a new cooperative member using GET/POST and CSRF protection."""
    if request.user.is_authenticated:
        return redirect('services:home')

    if request.method == 'POST':
        form = MemberRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            logger.info('New member registered: %s', user.username)
            messages.success(
                request,
                f'Welcome to NeighborCoop, {user.first_name or user.username}! Your account is ready.',
            )
            response = redirect('services:home')
            response.set_cookie('coop_area', user.profile.neighborhood, max_age=60 * 60 * 24 * 30)
            return response
    else:
        form = MemberRegistrationForm()

    return render(request, 'accounts/register.html', {'form': form})


def login_view(request):
    """View-based user login with session expiry control and cookie sync."""
    if request.user.is_authenticated:
        return redirect('services:home')

    if request.method == 'POST':
        form = MemberLoginForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)

            if not form.cleaned_data.get('remember_me'):
                request.session.set_expiry(0)  # Expire when browser closes

            logger.info('User logged in: %s', user.username)
            messages.success(request, f'Signed in as {user.username}.')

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
    """Display and update member profile along with session and cookie state."""
    profile, _ = MemberProfile.objects.get_or_create(user=request.user)

    if request.method == 'POST':
        form = MemberProfileForm(request.POST, instance=profile)
        if form.is_valid():
            updated_profile = form.save()
            request.session['preferred_area'] = updated_profile.neighborhood
            messages.success(request, 'Profile preferences updated.')
            response = redirect('accounts:profile')
            response.set_cookie('coop_area', updated_profile.neighborhood, max_age=60 * 60 * 24 * 30)
            return response
    else:
        form = MemberProfileForm(instance=profile)

    context = {
        'form': form,
        'profile': profile,
        'user_groups': request.user.groups.all(),
        'recent_gig_ids': request.session.get('recent_gigs', []),
        'preferred_area_session': request.session.get('preferred_area', 'Not set'),
        'coop_area_cookie': request.COOKIES.get('coop_area', 'Not set'),
    }
    return render(request, 'accounts/profile.html', context)
