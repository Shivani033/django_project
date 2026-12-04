from django.urls import path, re_path

from . import views

app_name = 'services'

urlpatterns = [
    path('', views.home_view, name='home'),
    path('gigs/', views.gig_list_view, name='gig_list'),
    path('gigs/category/<slug:category_slug>/', views.gig_list_view, name='category_gigs'),
    re_path(r'^gigs/code/(?P<code>[A-Z]{2}-[0-9]{3})/$', views.gig_by_code_view, name='gig_by_code'),
    path('gigs/<int:gig_id>/', views.gig_detail_view, name='gig_detail'),
    path('gigs/create/', views.gig_create_view, name='gig_create'),
    path('gigs/<int:gig_id>/edit/', views.gig_edit_view, name='gig_edit'),
    path('gigs/<int:gig_id>/delete/', views.gig_delete_view, name='gig_delete'),
    path('cart/', views.cart_view, name='cart'),
    path('cart/add/<int:gig_id>/', views.add_to_cart_view, name='add_to_cart'),
    path('cart/remove/<int:gig_id>/', views.remove_from_cart_view, name='remove_from_cart'),
    path('checkout/', views.checkout_view, name='checkout'),
    path('checkout/razorpay-verify/', views.razorpay_verify_view, name='razorpay_verify'),
    path('my-hires/', views.my_hires_view, name='my_hires'),
    path('receipt/<int:booking_id>/', views.booking_receipt_view, name='booking_receipt'),
    path('incoming-requests/', views.incoming_requests_view, name='incoming_requests'),
    path('provider-portal/', views.provider_portal_view, name='provider_portal'),
    path('mail/', views.mail_center_view, name='mail_center'),
    path('bookings/<int:booking_id>/status/<str:new_status>/', views.update_booking_status_view, name='update_booking_status'),
    path('bookings/<int:booking_id>/review/', views.add_review_view, name='add_review'),
    path('preferences/area/', views.set_area_cookie_view, name='set_area_cookie'),
]
