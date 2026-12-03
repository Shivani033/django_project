from django.contrib import admin

from .models import (
    BookingPayment,
    GigService,
    Notification,
    SentEmailLog,
    ServiceBooking,
    ServiceCategory,
    ServiceReview,
)

admin.site.site_header = 'NeighborCoop Cooperative Administration'
admin.site.site_title = 'NeighborCoop Admin'
admin.site.index_title = 'Household & Community Services Management'


@admin.register(ServiceCategory)
class ServiceCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'icon_tag')
    search_fields = ('name', 'description')
    prepopulated_fields = {'slug': ('name',)}


@admin.register(GigService)
class GigServiceAdmin(admin.ModelAdmin):
    list_display = (
        'service_code',
        'title',
        'category',
        'provider',
        'neighborhood',
        'hourly_rate',
        'availability',
        'is_active',
        'created_at',
    )
    list_filter = ('category', 'availability', 'is_active', 'neighborhood')
    search_fields = ('service_code', 'title', 'description', 'provider__username', 'neighborhood')
    list_editable = ('is_active',)
    actions = ['activate_gigs', 'deactivate_gigs']

    @admin.action(description='Mark selected gigs as active')
    def activate_gigs(self, request, queryset):
        queryset.update(is_active=True)

    @admin.action(description='Mark selected gigs as inactive')
    def deactivate_gigs(self, request, queryset):
        queryset.update(is_active=False)


@admin.register(ServiceBooking)
class ServiceBookingAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'gig',
        'requester',
        'requested_date',
        'hours',
        'status',
        'created_at',
    )
    list_filter = ('status', 'requested_date')
    search_fields = ('gig__title', 'requester__username', 'service_address')
    actions = ['mark_completed']

    @admin.action(description='Mark selected bookings as Completed')
    def mark_completed(self, request, queryset):
        queryset.update(status='completed')


@admin.register(BookingPayment)
class BookingPaymentAdmin(admin.ModelAdmin):
    list_display = ('payment_reference', 'booking', 'payment_method', 'amount', 'payment_status', 'paid_at')
    list_filter = ('payment_method', 'payment_status')
    search_fields = ('payment_reference', 'booking__requester__username')


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('recipient', 'title', 'is_read', 'created_at')
    list_filter = ('is_read', 'created_at')
    search_fields = ('recipient__username', 'title', 'message')


@admin.register(SentEmailLog)
class SentEmailLogAdmin(admin.ModelAdmin):
    list_display = ('recipient_email', 'subject', 'delivery_status', 'sent_at')
    list_filter = ('delivery_status', 'sent_at')
    search_fields = ('recipient_email', 'subject', 'body')


@admin.register(ServiceReview)
class ServiceReviewAdmin(admin.ModelAdmin):
    list_display = ('booking', 'reviewer', 'rating', 'created_at')
    list_filter = ('rating', 'created_at')
    search_fields = ('reviewer__username', 'comment', 'booking__gig__title')
