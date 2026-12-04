import logging
from decimal import Decimal

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils import timezone

from .models import Notification, SentEmailLog

logger = logging.getLogger('services')


def _send_coop_email(recipient_email, subject, body, recipient_user=None, html_body=None):
    """Send a plain-text (and optional HTML) email via Django mail backend and log it."""
    if not recipient_email:
        return None

    status = 'sent_smtp' if getattr(settings, 'SMTP_CONFIGURED', False) else 'logged_local'
    error_detail = ''
    try:
        msg = EmailMultiAlternatives(
            subject=subject,
            body=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[recipient_email],
        )
        if html_body:
            msg.attach_alternative(html_body, 'text/html')
        msg.send(fail_silently=False)
    except Exception as exc:
        status = 'failed'
        error_detail = str(exc)[:250]
        logger.warning('Could not deliver email to %s: %s', recipient_email, exc)

    return SentEmailLog.objects.create(
        recipient_user=recipient_user,
        recipient_email=recipient_email,
        subject=subject,
        body=body,
        delivery_status=status,
        error_detail=error_detail,
    )


def send_welcome_email(user):
    """Send welcome email and notification when a new member registers."""
    display_name = user.get_full_name() or user.username
    Notification.objects.create(
        recipient=user,
        title='Welcome to NeighborCoop!',
        message='Explore household repairs, home tutoring, gardening, and care services, or offer your own skills.',
    )
    _send_coop_email(
        user.email,
        'Welcome to NeighborCoop — Explore Local Services',
        (
            f'Hi {display_name},\n\n'
            'Welcome to NeighborCoop!\n'
            'Explore trusted neighborhood services including Home Repairs, Home Tutoring, '
            'Gardening, Elder & Child Care, and Cleaning.\n\n'
            'You can add services to your Hire Cart, pay securely via UPI QR or Card, '
            'and track provider responses (Accepted / Rejected) in your Dashboard.\n\n'
            'Warm regards,\nNeighborCoop Team'
        ),
        recipient_user=user,
    )


def send_login_alert_email(user):
    """Send an email notification to the user's registered email on login."""
    display_name = user.get_full_name() or user.username
    timestamp = timezone.localtime().strftime('%b %d, %Y at %I:%M %p')
    _send_coop_email(
        user.email,
        'Welcome back to NeighborCoop — Sign-In Alert',
        (
            f'Hi {display_name},\n\n'
            f'You signed in to NeighborCoop ({user.username}) on {timestamp}.\n'
            'Explore local services, manage your Hire Cart, or check your Dashboard and Provider Portal.\n\n'
            'NeighborCoop Team'
        ),
        recipient_user=user,
    )


def notify_booking_created(booking):
    """Notify both the provider (new work) and the hirer (booking receipt) by email and portal alert."""
    provider = booking.gig.provider
    requester = booking.requester
    provider_name = provider.get_full_name() or provider.username
    hirer_name = requester.get_full_name() or requester.username
    date_label = booking.requested_date.strftime('%b %d, %Y')
    payment_info = (
        f'{booking.payment.get_payment_method_display()} - Ref {booking.payment.payment_reference} ({booking.payment.get_payment_status_display()})'
        if hasattr(booking, 'payment')
        else 'Confirmed'
    )

    # 1. Provider Notification + Email
    Notification.objects.create(
        recipient=provider,
        booking=booking,
        title=f'You got new work! {booking.gig.title}',
        message=(
            f'{hirer_name} ({requester.email or requester.username}) hired you for "{booking.gig.title}" '
            f'on {date_label} ({booking.hours} hr) at {booking.service_address}. '
            f'Accept or Reject in your Dashboard or Provider Portal.'
        ),
    )
    _send_coop_email(
        provider.email,
        f'[NeighborCoop] You got new work: {booking.gig.title}',
        (
            f'Hi {provider_name},\n\n'
            f'You received a new hire request from {hirer_name} ({requester.email}).\n'
            f'Service: {booking.gig.title} ({booking.gig.service_code})\n'
            f'Scheduled Date: {date_label}\n'
            f'Duration: {booking.hours} hour(s)\n'
            f'Address: {booking.service_address}\n'
            f'Amount & Payment: Rs. {booking.estimated_total} ({payment_info})\n'
            f'Notes: {booking.notes or "None"}\n\n'
            'Open your Dashboard or Provider Portal to ACCEPT or REJECT this work.\n\n'
            'NeighborCoop Team'
        ),
        recipient_user=provider,
    )

    # 2. Hirer Confirmation Notification + Email
    Notification.objects.create(
        recipient=requester,
        booking=booking,
        title=f'Booking Pending: {booking.gig.title}',
        message=(
            f'Your hire request with {provider_name} ({provider.email or provider.username}) '
            f'for {date_label} is Pending provider approval. Payment: {payment_info}.'
        ),
    )
    _send_coop_email(
        requester.email,
        f'[NeighborCoop] Booking Submitted (Pending): {booking.gig.title}',
        (
            f'Hi {hirer_name},\n\n'
            f'Your hire request has been placed and is currently PENDING provider response.\n'
            f'Service: {booking.gig.title}\n'
            f'Provider: {provider_name} ({provider.email})\n'
            f'Scheduled Date: {date_label}\n'
            f'Payment: Rs. {booking.estimated_total} ({payment_info})\n\n'
            'You will receive another email as soon as the provider accepts or rejects your request.\n\n'
            'NeighborCoop Team'
        ),
        recipient_user=requester,
    )


def notify_requester_booking_decision(booking):
    """Send real emails and portal notifications to BOTH hirer and provider on Accept/Reject."""
    requester = booking.requester
    provider = booking.gig.provider
    provider_name = provider.get_full_name() or provider.username
    hirer_name = requester.get_full_name() or requester.username
    date_label = booking.requested_date.strftime('%b %d, %Y')

    if booking.status == 'accepted':
        # Hirer alert + email
        Notification.objects.create(
            recipient=requester,
            booking=booking,
            title=f'Accepted by {provider_name}: {booking.gig.title}',
            message=(
                f'{provider_name} ({provider.email or provider.username}) ACCEPTED your request '
                f'for "{booking.gig.title}" and will arrive on {date_label}.'
            ),
        )
        _send_coop_email(
            requester.email,
            f'[NeighborCoop] Accepted: {booking.gig.title} on {date_label}',
            (
                f'Hi {hirer_name},\n\n'
                f'Good news! {provider_name} ({provider.email}) ACCEPTED your booking.\n'
                f'Service: {booking.gig.title}\n'
                f'Confirmed Date: {date_label}\n'
                f'Address: {booking.service_address}\n\n'
                f'{provider_name} will come on {date_label}.\n\n'
                'NeighborCoop Team'
            ),
            recipient_user=requester,
        )

        # Provider confirmation email
        _send_coop_email(
            provider.email,
            f'[NeighborCoop] Confirmation: You Accepted {booking.gig.title}',
            (
                f'Hi {provider_name},\n\n'
                f'You ACCEPTED the booking from {hirer_name} ({requester.email}).\n'
                f'Service: {booking.gig.title}\n'
                f'Confirmed Date: {date_label}\n'
                f'Address: {booking.service_address}\n\n'
                'NeighborCoop Team'
            ),
            recipient_user=provider,
        )

    elif booking.status == 'rejected':
        # Hirer alert + email
        Notification.objects.create(
            recipient=requester,
            booking=booking,
            title=f'Rejected by {provider_name}: {booking.gig.title}',
            message=(
                f'{provider_name} ({provider.email or provider.username}) REJECTED your request '
                f'for "{booking.gig.title}" scheduled for {date_label}.'
            ),
        )
        _send_coop_email(
            requester.email,
            f'[NeighborCoop] Rejected by Provider: {booking.gig.title}',
            (
                f'Hi {hirer_name},\n\n'
                f'Your booking request for "{booking.gig.title}" on {date_label} '
                f'was REJECTED by the provider ({provider_name} - {provider.email}).\n'
                'You can browse other neighborhood providers on NeighborCoop anytime.\n\n'
                'NeighborCoop Team'
            ),
            recipient_user=requester,
        )

        # Provider confirmation email
        _send_coop_email(
            provider.email,
            f'[NeighborCoop] Confirmation: You Rejected {booking.gig.title}',
            (
                f'Hi {provider_name},\n\n'
                f'You REJECTED the booking request from {hirer_name} ({requester.email}) '
                f'for "{booking.gig.title}" on {date_label}.\n\n'
                'NeighborCoop Team'
            ),
            recipient_user=provider,
        )


def send_billing_receipt_email(user, bookings, service_address, txn_ref):
    """Send a full itemized plain-text + HTML billing receipt email after checkout payment."""
    if not bookings or not user.email:
        return None

    first_payment = getattr(bookings[0], 'payment', None)
    method_label = first_payment.get_payment_method_display() if first_payment else 'Confirmed'
    status_label = first_payment.get_payment_status_display() if first_payment else 'Paid'
    grand_total = sum((b.estimated_total for b in bookings), Decimal('0.00'))
    receipt_number = f'INV-{txn_ref}'
    issued_at = timezone.localtime()
    customer_name = user.get_full_name() or user.username

    lines = [
        f'Hi {customer_name},',
        '',
        'Thank you for your payment on NeighborCoop. Here is your full billing receipt:',
        '',
        f'Receipt Number: {receipt_number}',
        f'Issued At: {issued_at.strftime("%b %d, %Y %I:%M %p")}',
        f'Billed To: {customer_name} ({user.email})',
        f'Service Address: {service_address}',
        f'Payment Method: {method_label}',
        f'Transaction Ref: {txn_ref}',
        f'Payment Status: {status_label}',
        '',
        '--- Itemized Services ---',
    ]
    for booking in bookings:
        provider_name = booking.gig.provider.get_full_name() or booking.gig.provider.username
        lines.append(
            f'- {booking.gig.service_code} | {booking.gig.title} | '
            f'Provider: {provider_name} ({booking.gig.provider.email}) | '
            f'Date: {booking.requested_date.strftime("%b %d, %Y")} | '
            f'{booking.hours} hr x Rs. {booking.gig.hourly_rate} = Rs. {booking.estimated_total}'
        )
    lines.extend([
        '-------------------------',
        f'Total Amount: Rs. {grand_total}',
        '',
        'Warm regards,',
        'NeighborCoop Billing',
    ])
    plain_body = '\n'.join(lines)

    html_body = render_to_string(
        'services/emails/billing_receipt.html',
        {
            'receipt_number': receipt_number,
            'issued_at': issued_at,
            'customer_name': customer_name,
            'customer_email': user.email,
            'service_address': service_address,
            'payment_method_label': method_label,
            'payment_status_label': status_label,
            'transaction_ref': txn_ref,
            'bookings': bookings,
            'grand_total': grand_total,
        },
    )

    return _send_coop_email(
        user.email,
        f'[NeighborCoop] Billing Receipt {receipt_number} — Rs. {grand_total}',
        plain_body,
        recipient_user=user,
        html_body=html_body,
    )
