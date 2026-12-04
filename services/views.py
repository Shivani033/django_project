import logging
import uuid
from datetime import date, timedelta
from decimal import Decimal
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .forms import (
    AddToCartForm,
    CheckoutPaymentForm,
    GigFilterForm,
    GigServiceForm,
    ServiceReviewForm,
)
from .models import (
    BookingPayment,
    GigService,
    Notification,
    SentEmailLog,
    ServiceBooking,
    ServiceCategory,
    ServiceReview,
)
from .notifications import (
    _send_coop_email,
    notify_booking_created,
    notify_requester_booking_decision,
    send_billing_receipt_email,
)
from .qr import generate_qr_svg
from .razorpay_client import create_razorpay_order, verify_razorpay_signature

logger = logging.getLogger('services')


def _build_cart_items(session):
    """Resolve session hire_cart dictionary into gig objects and totals."""
    raw_cart = session.get('hire_cart', {})
    if not raw_cart:
        return [], Decimal('0.00')

    gig_ids = [int(gid) for gid in raw_cart.keys() if str(gid).isdigit()]
    gigs_map = {
        str(gig.pk): gig
        for gig in GigService.objects.filter(pk__in=gig_ids, is_active=True).select_related('provider', 'category')
    }

    items = []
    grand_total = Decimal('0.00')
    for gid_str, entry in raw_cart.items():
        gig = gigs_map.get(str(gid_str))
        if not gig:
            continue
        hours = int(entry.get('hours', 2))
        subtotal = gig.hourly_rate * hours
        grand_total += subtotal
        items.append({
            'gig': gig,
            'requested_date': entry.get('requested_date'),
            'hours': hours,
            'notes': entry.get('notes', ''),
            'subtotal': subtotal,
        })
    return items, grand_total


def home_view(request):
    """Landing page showing cooperative stats, categories, and featured services."""
    categories = ServiceCategory.objects.annotate(
        gig_count=Count('gigs', filter=Q(gigs__is_active=True))
    )
    featured_gigs = (
        GigService.objects.filter(is_active=True)
        .select_related('category', 'provider')[:6]
    )
    preferred_area = request.session.get('preferred_area') or request.COOKIES.get('coop_area', '')

    stats = {
        'active_gigs': GigService.objects.filter(is_active=True).count(),
        'members_count': User.objects.filter(is_active=True).count(),
        'completed_bookings': ServiceBooking.objects.filter(status='completed').count(),
    }

    context = {
        'categories': categories,
        'featured_gigs': featured_gigs,
        'preferred_area': preferred_area,
        'stats': stats,
    }
    return render(request, 'services/home.html', context)


def gig_list_view(request, category_slug=None):
    """Browse and filter cooperative services."""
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
    """Display service details, neighbor reviews, and Add-to-Cart / Hire Now form."""
    gig = get_object_or_404(
        GigService.objects.select_related('category', 'provider'),
        pk=gig_id,
    )

    reviews = ServiceReview.objects.filter(booking__gig=gig).select_related('reviewer')
    rating_summary = reviews.aggregate(
        avg_rating=Avg('rating'),
        total_reviews=Count('id'),
    )
    cart_form = AddToCartForm()
    in_cart = str(gig.pk) in request.session.get('hire_cart', {})

    context = {
        'gig': gig,
        'reviews': reviews,
        'rating_summary': rating_summary,
        'cart_form': cart_form,
        'in_cart': in_cart,
    }
    return render(request, 'services/gig_detail.html', context)


def gig_by_code_view(request, code):
    """Lookup a gig via regex-matched cooperative code (e.g. /gigs/code/PL-101/)."""
    gig = get_object_or_404(GigService, service_code=code.upper())
    return redirect('services:gig_detail', gig_id=gig.pk)


def add_to_cart_view(request, gig_id):
    """Add a service to the session-backed Hire Cart, or proceed directly to Payment."""
    gig = get_object_or_404(GigService, pk=gig_id, is_active=True)

    if request.user.is_authenticated and gig.provider == request.user:
        messages.error(request, 'You cannot hire your own service listing.')
        return redirect('services:gig_detail', gig_id=gig.pk)

    if request.method == 'POST':
        if 'requested_date' not in request.POST:
            default_date = (timezone.localdate() + timedelta(days=1)).isoformat()
            cart = request.session.get('hire_cart', {})
            cart[str(gig.pk)] = {
                'requested_date': default_date,
                'hours': 2,
                'notes': '',
            }
            request.session['hire_cart'] = cart
            request.session.modified = True
            messages.success(request, f'Added "{gig.title}" to your Hire Cart.')
            if request.POST.get('action') == 'hire_now':
                return redirect('services:checkout')
            return redirect('services:cart')

        form = AddToCartForm(request.POST)
        if form.is_valid():
            cart = request.session.get('hire_cart', {})
            cart[str(gig.pk)] = {
                'requested_date': form.cleaned_data['requested_date'].isoformat(),
                'hours': form.cleaned_data['hours'],
                'notes': form.cleaned_data['notes'].strip(),
            }
            request.session['hire_cart'] = cart
            request.session.modified = True

            if request.POST.get('action') == 'hire_now':
                return redirect('services:checkout')

            messages.success(request, f'Added "{gig.title}" to your Hire Cart.')
            return redirect('services:cart')

        reviews = ServiceReview.objects.filter(booking__gig=gig).select_related('reviewer')
        rating_summary = reviews.aggregate(avg_rating=Avg('rating'), total_reviews=Count('id'))
        return render(
            request,
            'services/gig_detail.html',
            {
                'gig': gig,
                'reviews': reviews,
                'rating_summary': rating_summary,
                'cart_form': form,
                'in_cart': str(gig.pk) in request.session.get('hire_cart', {}),
            },
        )

    return redirect('services:gig_detail', gig_id=gig.pk)


def cart_view(request):
    """Display services queued in the user's Hire Cart."""
    items, grand_total = _build_cart_items(request.session)
    return render(
        request,
        'services/cart.html',
        {'cart_items': items, 'grand_total': grand_total},
    )


def remove_from_cart_view(request, gig_id):
    """Remove a service item from the Hire Cart."""
    if request.method == 'POST':
        cart = request.session.get('hire_cart', {})
        if str(gig_id) in cart:
            del cart[str(gig_id)]
            request.session['hire_cart'] = cart
            request.session.modified = True
            messages.info(request, 'Removed service from your Hire Cart.')
    return redirect('services:cart')


def _finalize_cart_bookings(request, items, address, method, txn_ref, payment_status):
    """Create bookings + payment records inside a transaction, clear cart, and send emails."""
    created_bookings = []
    with transaction.atomic():
        for item in items:
            gig = item['gig']
            if gig.provider == request.user:
                continue
            req_date = date.fromisoformat(item['requested_date'])
            booking = ServiceBooking.objects.create(
                gig=gig,
                requester=request.user,
                requested_date=req_date,
                hours=item['hours'],
                service_address=address,
                notes=item['notes'],
                status='pending',
            )
            BookingPayment.objects.create(
                booking=booking,
                payment_method=method,
                payment_reference=txn_ref,
                amount=item['subtotal'],
                payment_status=payment_status,
            )
            created_bookings.append(booking)

    request.session['hire_cart'] = {}
    request.session.pop('razorpay_order_id', None)
    request.session.modified = True

    for booking in created_bookings:
        notify_booking_created(booking)
        logger.info('Booking #%s hired (%s) by %s', booking.pk, method, request.user.username)
    if created_bookings:
        send_billing_receipt_email(request.user, created_bookings, address, txn_ref)
    return created_bookings


@login_required
def checkout_view(request):
    """Payment and checkout page supporting live Razorpay Checkout and Cash on Completion."""
    items, grand_total = _build_cart_items(request.session)
    if not items:
        messages.info(request, 'Your Hire Cart is empty. Select a service to hire first.')
        return redirect('services:gig_list')

    initial_address = ''
    if hasattr(request.user, 'profile') and request.user.profile.neighborhood:
        initial_address = request.user.profile.neighborhood

    if request.method == 'POST':
        # Handle Cash on Completion / manual fallback form submission
        if request.POST.get('payment_mode') == 'cash':
            address = (request.POST.get('service_address') or '').strip()
            if not address:
                messages.error(request, 'Please enter your service address.')
                return redirect('services:checkout')
            txn_ref = f'NC-{uuid.uuid4().hex[:8].upper()}'
            created_bookings = _finalize_cart_bookings(
                request, items, address, 'cash', txn_ref, 'pending_cod'
            )
            if created_bookings:
                messages.success(
                    request,
                    f'Booking confirmed ({txn_ref}, Cash on Completion) and emailed to both you and the provider(s)!',
                )
            return redirect('services:my_hires')

        form = CheckoutPaymentForm(request.POST)
        if form.is_valid():
            address = form.cleaned_data['service_address'].strip()
            method = form.cleaned_data['payment_method']
            payment_status = 'pending_cod' if method == 'cash' else 'paid'
            upi_ref = (form.cleaned_data.get('upi_id') or '').strip()
            txn_ref = upi_ref if (method == 'upi' and '@' not in upi_ref) else f'NC-{uuid.uuid4().hex[:8].upper()}'
            created_bookings = _finalize_cart_bookings(
                request, items, address, method, txn_ref, payment_status
            )
            if created_bookings:
                messages.success(
                    request,
                    f'Payment confirmed ({txn_ref}) and {len(created_bookings)} hire request(s) emailed to both you and the provider(s)!',
                )
            else:
                messages.warning(request, 'No bookings created (you cannot hire your own services).')
            return redirect('services:my_hires')
    else:
        form = CheckoutPaymentForm(initial={'service_address': initial_address})

    razorpay_configured = getattr(settings, 'RAZORPAY_CONFIGURED', False)
    razorpay_order = None
    razorpay_error = ''
    if razorpay_configured and grand_total > 0:
        order_ref = f'NC_{uuid.uuid4().hex[:10].upper()}'
        razorpay_order, razorpay_error = create_razorpay_order(grand_total, order_ref)
        if razorpay_order and razorpay_order.get('id'):
            request.session['razorpay_order_id'] = razorpay_order['id']
            request.session.modified = True

    order_ref_qr = f'NC{uuid.uuid4().hex[:8].upper()}'
    merchant_upi = getattr(settings, 'COOP_MERCHANT_UPI', 'neighborcoop@upi')
    merchant_name = getattr(settings, 'COOP_MERCHANT_NAME', 'NeighborCoop Services')
    upi_uri = (
        f'upi://pay?pa={quote(merchant_upi, safe="@")}'
        f'&pn={quote(merchant_name)}'
        f'&am={grand_total:.2f}'
        f'&cu=INR'
        f'&tn={quote(order_ref_qr)}'
    )
    upi_qr_svg = generate_qr_svg(upi_uri, box_size=5, border=3)

    return render(
        request,
        'services/checkout.html',
        {
            'cart_items': items,
            'grand_total': grand_total,
            'form': form,
            'initial_address': initial_address,
            'razorpay_configured': razorpay_configured,
            'razorpay_key_id': getattr(settings, 'RAZORPAY_KEY_ID', ''),
            'razorpay_order': razorpay_order,
            'razorpay_error': razorpay_error,
            'upi_qr_svg': upi_qr_svg,
            'upi_uri': upi_uri,
            'merchant_upi': merchant_upi,
            'merchant_name': merchant_name,
        },
    )


@login_required
def razorpay_verify_view(request):
    """Verify Razorpay payment signature server-side and finalize bookings."""
    if request.method != 'POST':
        return redirect('services:checkout')

    items, _ = _build_cart_items(request.session)
    if not items:
        messages.info(request, 'Your Hire Cart is already empty.')
        return redirect('services:my_hires')

    order_id = request.POST.get('razorpay_order_id', '').strip()
    payment_id = request.POST.get('razorpay_payment_id', '').strip()
    signature = request.POST.get('razorpay_signature', '').strip()
    address = request.POST.get('service_address', '').strip()
    expected_order_id = request.session.get('razorpay_order_id', '')

    if not address:
        messages.error(request, 'Service address is required.')
        return redirect('services:checkout')

    if not expected_order_id or order_id != expected_order_id or not verify_razorpay_signature(order_id, payment_id, signature):
        logger.warning('Razorpay signature verification failed for user %s (order=%s)', request.user.username, order_id)
        messages.error(request, 'Payment verification failed. Please try again or choose Cash on Completion.')
        return redirect('services:checkout')

    created_bookings = _finalize_cart_bookings(
        request, items, address, 'razorpay', payment_id, 'paid'
    )
    if created_bookings:
        messages.success(
            request,
            f'Payment verified ({payment_id})! Your hire request(s) have been sent to the provider(s) and emailed to both sides.',
        )
    else:
        messages.warning(request, 'No bookings created (you cannot hire your own services).')
    return redirect('services:my_hires')


def set_area_cookie_view(request):
    """Save preferred neighborhood in session and cookie."""
    if request.method == 'POST':
        area = request.POST.get('preferred_area', '').strip()
        next_url = request.POST.get('next') or 'services:home'
        response = redirect(next_url)
        if area:
            request.session['preferred_area'] = area
            response.set_cookie('coop_area', area, max_age=60 * 60 * 24 * 30)
            messages.success(request, f'Neighborhood updated to "{area}".')
        else:
            request.session.pop('preferred_area', None)
            response.delete_cookie('coop_area')
            messages.info(request, 'Neighborhood preference cleared.')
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
            return redirect('services:provider_portal')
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
            return redirect('services:provider_portal')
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
        return redirect('services:provider_portal')

    return render(request, 'services/gig_confirm_delete.html', {'gig': gig})


@login_required
def my_hires_view(request):
    """Show all services hired by the logged-in member with provider status."""
    my_requests = (
        ServiceBooking.objects.filter(requester=request.user)
        .select_related('gig', 'gig__provider', 'gig__category')
    )
    return render(request, 'services/my_hires.html', {'my_requests': my_requests})


@login_required
def booking_receipt_view(request, booking_id):
    """Display an itemized, printable billing receipt for a booking."""
    booking = get_object_or_404(
        ServiceBooking.objects.select_related('gig', 'gig__provider', 'gig__category', 'requester'),
        pk=booking_id,
    )
    if booking.requester != request.user and booking.gig.provider != request.user and not request.user.is_superuser:
        raise PermissionDenied('You do not have permission to view this billing receipt.')

    ref = booking.payment.payment_reference if hasattr(booking, 'payment') else f'BK-{booking.pk}'
    return render(
        request,
        'services/receipt.html',
        {'booking': booking, 'receipt_number': f'INV-{ref}'},
    )


@login_required
def incoming_requests_view(request):
    """Show incoming work requests for services offered by the logged-in provider."""
    incoming_bookings = (
        ServiceBooking.objects.filter(gig__provider=request.user)
        .select_related('gig', 'requester')
    )
    return render(
        request,
        'services/incoming_requests.html',
        {
            'incoming_bookings': incoming_bookings,
            'pending_count': incoming_bookings.filter(status='pending').count(),
        },
    )


@login_required
def provider_portal_view(request):
    """Service Provider Portal showing incoming hire requests and offered services."""
    my_gigs = GigService.objects.filter(provider=request.user).select_related('category')
    incoming_bookings = (
        ServiceBooking.objects.filter(gig__provider=request.user)
        .select_related('gig', 'requester')
    )

    return render(
        request,
        'services/provider_portal.html',
        {
            'my_gigs': my_gigs,
            'incoming_bookings': incoming_bookings,
            'pending_count': incoming_bookings.filter(status='pending').count(),
        },
    )


@login_required
def mail_center_view(request):
    """Mail Center showing sent/received cooperative emails and live SMTP delivery status."""
    if request.method == 'POST' and request.POST.get('action') == 'send_test':
        if request.user.email:
            log = _send_coop_email(
                request.user.email,
                '[NeighborCoop] Test Email Verification',
                (
                    f'Hi {request.user.get_full_name() or request.user.username},\n\n'
                    'This is a test email from your NeighborCoop Mail Center.\n'
                    'Your registered email notifications for bookings, acceptances, and rejections are active.\n\n'
                    'NeighborCoop Team'
                ),
                recipient_user=request.user,
            )
            if log and log.delivery_status == 'sent_smtp':
                messages.success(request, f'Real test email delivered to {request.user.email}!')
            elif log and log.delivery_status == 'failed':
                messages.error(request, f'SMTP delivery failed: {log.error_detail}')
            else:
                messages.info(
                    request,
                    f'Test email logged locally for {request.user.email}. Add Gmail SMTP credentials in .env for live inbox delivery.',
                )
        else:
            messages.error(request, 'Your account does not have an email address set.')
        return redirect('services:mail_center')

    if request.user.is_staff:
        emails = SentEmailLog.objects.all()[:30]
    else:
        emails = SentEmailLog.objects.filter(
            Q(recipient_user=request.user) | Q(recipient_email__iexact=request.user.email)
        )[:30]

    return render(
        request,
        'services/mail_center.html',
        {
            'emails': emails,
            'smtp_configured': getattr(settings, 'SMTP_CONFIGURED', False),
            'smtp_sender': getattr(settings, 'EMAIL_HOST_USER', ''),
        },
    )


@login_required
def update_booking_status_view(request, booking_id, new_status):
    """Update booking status (Accept, Reject, Complete, Cancel) and email both sides."""
    if request.method != 'POST':
        return redirect('services:my_hires')

    booking = get_object_or_404(
        ServiceBooking.objects.select_related('gig', 'gig__provider', 'requester'),
        pk=booking_id,
    )
    next_url = request.POST.get('next') or 'services:provider_portal'

    if new_status in ('accepted', 'rejected', 'completed'):
        if booking.gig.provider != request.user:
            raise PermissionDenied('Only the service provider can perform this action.')
        if new_status in ('accepted', 'rejected') and booking.status != 'pending':
            messages.error(request, 'Only pending bookings can be accepted or rejected.')
            return redirect(next_url)
        if new_status == 'completed' and booking.status != 'accepted':
            messages.error(request, 'Accept a booking before marking it completed.')
            return redirect(next_url)

        booking.status = new_status
        booking.save()
        if new_status in ('accepted', 'rejected'):
            notify_requester_booking_decision(booking)

        messages.success(
            request,
            f'Booking #{booking.pk} marked as {booking.get_status_display()}. Email sent to both parties.',
        )
        return redirect(next_url)

    if new_status == 'cancelled':
        if booking.requester != request.user:
            raise PermissionDenied('Only the member who hired this service can cancel it.')
        if booking.status in ('completed', 'rejected'):
            messages.error(request, 'This booking can no longer be cancelled.')
            return redirect('services:my_hires')
        booking.status = 'cancelled'
        booking.save()
        messages.info(request, f'Booking #{booking.pk} has been cancelled.')
        return redirect('services:my_hires')

    messages.error(request, 'Invalid booking action.')
    return redirect('services:my_hires')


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
        return redirect('services:my_hires')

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
