import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404, redirect, render

from .forms import (
    BookingRequestForm,
    GigFilterForm,
    GigServiceForm,
    ServiceReviewForm,
)
from .models import GigService, ServiceBooking, ServiceCategory, ServiceReview

logger = logging.getLogger('services')


def home_view(request):
    """Landing page showing cooperative stats, categories, latest gigs, and session history."""
    categories = ServiceCategory.objects.annotate(
        gig_count=Count('gigs', filter=Q(gigs__is_active=True))
    )
    featured_gigs = (
        GigService.objects.filter(is_active=True)
        .select_related('category', 'provider')[:6]
    )

    recent_ids = request.session.get('recent_gigs', [])
    recent_gigs_map = {
        gig.pk: gig
        for gig in GigService.objects.filter(pk__in=recent_ids, is_active=True).select_related('category', 'provider')
    }
    recent_gigs = [recent_gigs_map[gig_id] for gig_id in recent_ids if gig_id in recent_gigs_map]

    preferred_area = request.session.get('preferred_area') or request.COOKIES.get('coop_area', '')

    stats = {
        'active_gigs': GigService.objects.filter(is_active=True).count(),
        'members_count': User.objects.filter(is_active=True).count(),
        'completed_bookings': ServiceBooking.objects.filter(status='completed').count(),
    }

    context = {
        'categories': categories,
        'featured_gigs': featured_gigs,
        'recent_gigs': recent_gigs,
        'preferred_area': preferred_area,
        'stats': stats,
    }
    return render(request, 'services/home.html', context)


def gig_list_view(request, category_slug=None):
    """Browse and filter cooperative gigs using GET parameters or category URL slug."""
    gigs = (
        GigService.objects.filter(is_active=True)
        .select_related('category', 'provider')
        .annotate(avg_rating=Avg('bookings__review__rating'))
    )

    selected_category = None
    initial_data = request.GET.copy()
    if category_slug:
        selected_category = get_object_or_404(ServiceCategory, slug=category_slug)
        gigs = gigs.filter(category=selected_category)
        initial_data['category'] = selected_category.pk

    filter_form = GigFilterForm(initial_data or None)
    if filter_form.is_valid():
        query = filter_form.cleaned_data.get('query')
        category = filter_form.cleaned_data.get('category')
        max_rate = filter_form.cleaned_data.get('max_rate')
        availability = filter_form.cleaned_data.get('availability')

        if query:
            gigs = gigs.filter(
                Q(title__icontains=query)
                | Q(description__icontains=query)
                | Q(neighborhood__icontains=query)
                | Q(service_code__icontains=query)
            )
        if category and not selected_category:
            gigs = gigs.filter(category=category)
        if max_rate is not None:
            gigs = gigs.filter(hourly_rate__lte=max_rate)
        if availability:
            gigs = gigs.filter(availability=availability)

    preferred_area = request.session.get('preferred_area') or request.COOKIES.get('coop_area', '')

    context = {
        'gigs': gigs,
        'filter_form': filter_form,
        'selected_category': selected_category,
        'categories': ServiceCategory.objects.all(),
        'preferred_area': preferred_area,
    }
    return render(request, 'services/gig_list.html', context)


def gig_detail_view(request, gig_id):
    """Display gig details, reviews, booking form, and update session view history."""
    gig = get_object_or_404(
        GigService.objects.select_related('category', 'provider'),
        pk=gig_id,
    )

    # Track recently viewed gigs in the user's Django session (Unit VI)
    recent_gigs = request.session.get('recent_gigs', [])
    if gig.pk in recent_gigs:
        recent_gigs.remove(gig.pk)
    recent_gigs.insert(0, gig.pk)
    request.session['recent_gigs'] = recent_gigs[:4]

    reviews = ServiceReview.objects.filter(booking__gig=gig).select_related('reviewer')
    rating_summary = reviews.aggregate(
        avg_rating=Avg('rating'),
        total_reviews=Count('id'),
    )
    booking_form = BookingRequestForm()

    context = {
        'gig': gig,
        'reviews': reviews,
        'rating_summary': rating_summary,
        'booking_form': booking_form,
    }
    return render(request, 'services/gig_detail.html', context)


def gig_by_code_view(request, code):
    """Lookup a gig via regex-matched cooperative code (e.g. /gigs/code/PL-101/)."""
    gig = get_object_or_404(GigService, service_code=code.upper())
    return redirect('services:gig_detail', gig_id=gig.pk)


def set_area_cookie_view(request):
    """Save preferred neighborhood in both Django session and HTTP browser cookie."""
    if request.method == 'POST':
        area = request.POST.get('preferred_area', '').strip()
        next_url = request.POST.get('next') or 'services:home'
        response = redirect(next_url)
        if area:
            request.session['preferred_area'] = area
            response.set_cookie('coop_area', area, max_age=60 * 60 * 24 * 30)
            messages.success(request, f'Preferred neighborhood set to "{area}".')
        else:
            request.session.pop('preferred_area', None)
            response.delete_cookie('coop_area')
            messages.info(request, 'Neighborhood filter preference cleared.')
        return response
    return redirect('services:home')


@login_required
def gig_create_view(request):
    """Create a new cooperative gig service (authenticated users)."""
    if request.method == 'POST':
        form = GigServiceForm(request.POST)
        if form.is_valid():
            gig = form.save(commit=False)
            gig.provider = request.user
            gig.save()
            logger.info('Gig created: %s by %s', gig.service_code, request.user.username)
            messages.success(request, f'Service "{gig.title}" ({gig.service_code}) published!')
            return redirect('services:gig_detail', gig_id=gig.pk)
    else:
        initial_area = request.session.get('preferred_area') or request.COOKIES.get('coop_area', '')
        form = GigServiceForm(initial={'neighborhood': initial_area})

    return render(request, 'services/gig_form.html', {'form': form, 'is_edit': False})


@login_required
def gig_edit_view(request, gig_id):
    """Edit an existing gig (restricted to its provider or superuser)."""
    gig = get_object_or_404(GigService, pk=gig_id)
    if gig.provider != request.user and not request.user.is_superuser:
        raise PermissionDenied('Only the service provider can edit this listing.')

    if request.method == 'POST':
        form = GigServiceForm(request.POST, instance=gig)
        if form.is_valid():
            form.save()
            messages.success(request, f'Updated "{gig.title}".')
            return redirect('services:gig_detail', gig_id=gig.pk)
    else:
        form = GigServiceForm(instance=gig)

    return render(request, 'services/gig_form.html', {'form': form, 'gig': gig, 'is_edit': True})


@login_required
def gig_delete_view(request, gig_id):
    """Confirm and delete a gig listing owned by the current user."""
    gig = get_object_or_404(GigService, pk=gig_id)
    if gig.provider != request.user and not request.user.is_superuser:
        raise PermissionDenied('Only the service provider can delete this listing.')

    if request.method == 'POST':
        title = gig.title
        gig.delete()
        messages.info(request, f'Removed service "{title}".')
        return redirect('services:dashboard')

    return render(request, 'services/gig_confirm_delete.html', {'gig': gig})


@login_required
def book_gig_view(request, gig_id):
    """Handle POST booking requests with CSRF, validation, and POST-Redirect-GET."""
    gig = get_object_or_404(GigService, pk=gig_id, is_active=True)

    if gig.provider == request.user:
        messages.error(request, 'You cannot book your own cooperative service.')
        return redirect('services:gig_detail', gig_id=gig.pk)

    if request.method == 'POST':
        form = BookingRequestForm(request.POST)
        if form.is_valid():
            booking = form.save(commit=False)
            booking.gig = gig
            booking.requester = request.user
            booking.save()
            logger.info('Booking #%s created by %s', booking.pk, request.user.username)
            messages.success(
                request,
                f'Booking request sent to {gig.provider.username} for {booking.requested_date}.',
            )
            return redirect('services:dashboard')

        # Re-render gig detail with validation errors if POST was invalid
        reviews = ServiceReview.objects.filter(booking__gig=gig).select_related('reviewer')
        rating_summary = reviews.aggregate(avg_rating=Avg('rating'), total_reviews=Count('id'))
        return render(
            request,
            'services/gig_detail.html',
            {
                'gig': gig,
                'reviews': reviews,
                'rating_summary': rating_summary,
                'booking_form': form,
            },
        )

    return redirect('services:gig_detail', gig_id=gig.pk)


@login_required
def dashboard_view(request):
    """Cooperative dashboard showing user's gigs, requested bookings, and incoming requests."""
    my_gigs = GigService.objects.filter(provider=request.user).select_related('category')
    my_requests = (
        ServiceBooking.objects.filter(requester=request.user)
        .select_related('gig', 'gig__provider', 'gig__category')
    )
    incoming_bookings = (
        ServiceBooking.objects.filter(gig__provider=request.user)
        .select_related('gig', 'requester')
    )

    context = {
        'my_gigs': my_gigs,
        'my_requests': my_requests,
        'incoming_bookings': incoming_bookings,
    }
    return render(request, 'services/dashboard.html', context)


@login_required
def update_booking_status_view(request, booking_id, new_status):
    """Update booking status via POST with role-based permission checks."""
    if request.method != 'POST':
        return redirect('services:dashboard')

    booking = get_object_or_404(ServiceBooking.objects.select_related('gig'), pk=booking_id)

    if new_status in ('accepted', 'completed'):
        if booking.gig.provider != request.user:
            raise PermissionDenied('Only the gig provider can accept or complete bookings.')
        if new_status == 'accepted' and booking.status != 'pending':
            messages.error(request, 'Only pending bookings can be accepted.')
            return redirect('services:dashboard')
        if new_status == 'completed' and booking.status not in ('pending', 'accepted'):
            messages.error(request, 'This booking cannot be marked completed.')
            return redirect('services:dashboard')
    elif new_status == 'cancelled':
        if booking.requester != request.user and booking.gig.provider != request.user:
            raise PermissionDenied('You do not have permission to cancel this booking.')
        if booking.status == 'completed':
            messages.error(request, 'Completed bookings cannot be cancelled.')
            return redirect('services:dashboard')
    else:
        messages.error(request, 'Invalid booking status.')
        return redirect('services:dashboard')

    booking.status = new_status
    booking.save()
    messages.success(request, f'Booking #{booking.pk} marked as {booking.get_status_display()}.')
    return redirect('services:dashboard')


@login_required
def add_review_view(request, booking_id):
    """Allow requester to review a completed booking once."""
    booking = get_object_or_404(
        ServiceBooking.objects.select_related('gig', 'gig__provider'),
        pk=booking_id,
    )

    if booking.requester != request.user:
        raise PermissionDenied('Only the member who booked this service can leave a review.')

    if booking.status != 'completed':
        messages.error(request, 'You can review a service only after it is completed.')
        return redirect('services:dashboard')

    if hasattr(booking, 'review'):
        messages.info(request, 'You have already reviewed this booking.')
        return redirect('services:gig_detail', gig_id=booking.gig.pk)

    if request.method == 'POST':
        form = ServiceReviewForm(request.POST)
        if form.is_valid():
            review = form.save(commit=False)
            review.booking = booking
            review.reviewer = request.user
            review.save()
            messages.success(request, 'Thank you for sharing your community review!')
            return redirect('services:gig_detail', gig_id=booking.gig.pk)
    else:
        form = ServiceReviewForm()

    return render(
        request,
        'services/review_form.html',
        {'form': form, 'booking': booking},
    )


def custom_404_view(request, exception):
    return render(request, '404.html', status=404)


def custom_403_view(request, exception):
    return render(request, '403.html', status=403)


def custom_500_view(request):
    return render(request, '500.html', status=500)
