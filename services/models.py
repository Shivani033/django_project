from django.contrib.auth.models import User
from django.db import models
from django.urls import reverse


class ServiceCategory(models.Model):
    """Category grouping household and community cooperative services."""

    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=90, unique=True)
    description = models.TextField(blank=True)
    icon_tag = models.CharField(
        max_length=16,
        default='COOP',
        help_text='Short uppercase badge shown on category cards (e.g. REPAIR, CARE).',
    )

    class Meta:
        verbose_name_plural = 'Service Categories'
        ordering = ['name']

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse('services:category_gigs', kwargs={'category_slug': self.slug})


class GigService(models.Model):
    """A household or community service offered by a cooperative member."""

    AVAILABILITY_CHOICES = [
        ('flexible', 'Flexible (All Days)'),
        ('weekdays', 'Weekdays (9 AM - 6 PM)'),
        ('weekends', 'Weekends Only'),
    ]

    provider = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='provided_gigs',
    )
    category = models.ForeignKey(
        ServiceCategory,
        on_delete=models.PROTECT,
        related_name='gigs',
    )
    service_code = models.CharField(
        max_length=10,
        unique=True,
        help_text='Cooperative service code, e.g. PL-101 or GD-205.',
    )
    title = models.CharField(max_length=120)
    description = models.TextField()
    neighborhood = models.CharField(max_length=100)
    hourly_rate = models.DecimalField(max_digits=7, decimal_places=2)
    availability = models.CharField(
        max_length=20,
        choices=AVAILABILITY_CHOICES,
        default='flexible',
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.service_code} - {self.title}'

    def get_absolute_url(self):
        return reverse('services:gig_detail', kwargs={'gig_id': self.pk})


class ServiceBooking(models.Model):
    """Booking request placed by a community member for a gig service."""

    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('accepted', 'Accepted'),
        ('rejected', 'Rejected'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ]

    gig = models.ForeignKey(
        GigService,
        on_delete=models.CASCADE,
        related_name='bookings',
    )
    requester = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='requested_bookings',
    )
    requested_date = models.DateField()
    hours = models.PositiveSmallIntegerField(default=2)
    service_address = models.CharField(max_length=200)
    notes = models.TextField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='pending',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Booking #{self.pk}: {self.gig.title} for {self.requester.username}'

    @property
    def estimated_total(self):
        return self.hours * self.gig.hourly_rate


class BookingPayment(models.Model):
    """Payment record attached to a hired service booking."""

    METHOD_CHOICES = [
        ('razorpay', 'Razorpay Online (UPI QR / UPI ID / Card)'),
        ('upi', 'By UPI ID / Scan QR'),
        ('card', 'Debit / Credit Card'),
        ('cash', 'Cash on Completion'),
    ]

    PAYMENT_STATUS_CHOICES = [
        ('paid', 'Paid'),
        ('pending_cod', 'Pay on Completion'),
    ]

    booking = models.OneToOneField(
        ServiceBooking,
        on_delete=models.CASCADE,
        related_name='payment',
    )
    payment_method = models.CharField(max_length=20, choices=METHOD_CHOICES)
    payment_reference = models.CharField(max_length=60)
    amount = models.DecimalField(max_digits=9, decimal_places=2)
    payment_status = models.CharField(
        max_length=20,
        choices=PAYMENT_STATUS_CHOICES,
        default='paid',
    )
    paid_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.payment_reference} ({self.get_payment_status_display()})'


class Notification(models.Model):
    """In-app notification for providers and members on work requests and updates."""

    recipient = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='notifications',
    )
    booking = models.ForeignKey(
        ServiceBooking,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='notifications',
    )
    title = models.CharField(max_length=140)
    message = models.TextField()
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.recipient.username}: {self.title}'


class SentEmailLog(models.Model):
    """Audit log of every email dispatched by NeighborCoop (Welcome, Booking, Accept/Reject)."""

    DELIVERY_CHOICES = [
        ('sent_smtp', 'Delivered via SMTP'),
        ('logged_local', 'Logged Locally (Configure SMTP in .env for inbox delivery)'),
        ('failed', 'Delivery Failed'),
    ]

    recipient_user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='email_logs',
    )
    recipient_email = models.EmailField()
    subject = models.CharField(max_length=200)
    body = models.TextField()
    delivery_status = models.CharField(
        max_length=20,
        choices=DELIVERY_CHOICES,
        default='logged_local',
    )
    error_detail = models.CharField(max_length=255, blank=True)
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-sent_at']

    def __str__(self):
        return f'{self.recipient_email} - {self.subject}'


class ServiceReview(models.Model):
    """Member feedback and rating after a completed service booking."""

    booking = models.OneToOneField(
        ServiceBooking,
        on_delete=models.CASCADE,
        related_name='review',
    )
    reviewer = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='reviews',
    )
    rating = models.PositiveSmallIntegerField()
    comment = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.rating}/5 by {self.reviewer.username} on {self.booking.gig.title}'
