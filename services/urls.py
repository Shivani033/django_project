from django.urls import path, re_path

from . import views

app_name = 'services'

urlpatterns = [
    path('', views.home_view, name='home'),
    path('gigs/', views.gig_list_view, name='gig_list'),
    path('gigs/category/<slug:category_slug>/', views.gig_list_view, name='category_gigs'),
    # Regular expression URL mapping (Unit II): matches cooperative service codes like PL-101
    re_path(r'^gigs/code/(?P<code>[A-Z]{2}-[0-9]{3})/$', views.gig_by_code_view, name='gig_by_code'),
    path('gigs/<int:gig_id>/', views.gig_detail_view, name='gig_detail'),
    path('gigs/create/', views.gig_create_view, name='gig_create'),
    path('gigs/<int:gig_id>/edit/', views.gig_edit_view, name='gig_edit'),
    path('gigs/<int:gig_id>/delete/', views.gig_delete_view, name='gig_delete'),
    path('gigs/<int:gig_id>/book/', views.book_gig_view, name='book_gig'),
    path('dashboard/', views.dashboard_view, name='dashboard'),
    path('bookings/<int:booking_id>/status/<str:new_status>/', views.update_booking_status_view, name='update_booking_status'),
    path('bookings/<int:booking_id>/review/', views.add_review_view, name='add_review'),
    path('preferences/area/', views.set_area_cookie_view, name='set_area_cookie'),
]
