from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from services.forms import BookingRequestForm, GigServiceForm
from services.models import GigService, ServiceBooking, ServiceCategory, ServiceReview


class ServicesPlatformTests(TestCase):
    def setUp(self):
        self.provider = User.objects.create_user(
            username='provider1',
            password='Password@123',
            first_name='Ramesh',
        )
        self.member = User.objects.create_user(
            username='member1',
            password='Password@123',
            first_name='Ananya',
        )
        self.category = ServiceCategory.objects.create(
            name='Home Repairs',
            slug='home-repairs',
            icon_tag='REPAIR',
        )
        self.gig = GigService.objects.create(
            provider=self.provider,
            category=self.category,
            service_code='PL-101',
            title='Tap Leak Repair',
            description='Fixes leaking kitchen and bathroom taps.',
            neighborhood='Greenwood Block',
            hourly_rate=250,
            availability='flexible',
        )

    def test_home_and_category_views(self):
        home_resp = self.client.get(reverse('services:home'))
        self.assertEqual(home_resp.status_code, 200)
        self.assertContains(home_resp, 'Tap Leak Repair')

        cat_resp = self.client.get(
            reverse('services:category_gigs', kwargs={'category_slug': 'home-repairs'})
        )
        self.assertEqual(cat_resp.status_code, 200)
        self.assertContains(cat_resp, 'PL-101')

    def test_regex_code_url_and_404_handling(self):
        resp = self.client.get('/gigs/code/PL-101/')
        self.assertRedirects(resp, reverse('services:gig_detail', kwargs={'gig_id': self.gig.pk}))

        not_found = self.client.get('/gigs/99999/')
        self.assertEqual(not_found.status_code, 404)

    def test_session_recent_gigs_and_area_cookie(self):
        self.client.get(reverse('services:gig_detail', kwargs={'gig_id': self.gig.pk}))
        self.assertEqual(self.client.session.get('recent_gigs'), [self.gig.pk])

        cookie_resp = self.client.post(
            reverse('services:set_area_cookie'),
            {'preferred_area': 'Cedar Lane'},
        )
        self.assertEqual(cookie_resp.status_code, 302)
        self.assertEqual(cookie_resp.cookies['coop_area'].value, 'Cedar Lane')
        self.assertEqual(self.client.session.get('preferred_area'), 'Cedar Lane')

    def test_form_validations(self):
        bad_gig_form = GigServiceForm(
            data={
                'category': self.category.pk,
                'service_code': 'badcode',
                'title': 'Test Gig',
                'description': 'Description text',
                'neighborhood': 'Greenwood Block',
                'hourly_rate': 20,  # Below minimum Rs. 50
                'availability': 'flexible',
                'is_active': True,
            }
        )
        self.assertFalse(bad_gig_form.is_valid())
        self.assertIn('service_code', bad_gig_form.errors)
        self.assertIn('hourly_rate', bad_gig_form.errors)

        past_booking_form = BookingRequestForm(
            data={
                'requested_date': timezone.localdate() - timedelta(days=1),
                'hours': 2,
                'service_address': 'House 12',
            }
        )
        self.assertFalse(past_booking_form.is_valid())
        self.assertIn('requested_date', past_booking_form.errors)

    def test_auth_required_and_booking_workflow(self):
        # Anonymous user cannot access dashboard or create gig
        dash_anon = self.client.get(reverse('services:dashboard'))
        self.assertEqual(dash_anon.status_code, 302)

        # Member books gig
        self.client.login(username='member1', password='Password@123')
        book_resp = self.client.post(
            reverse('services:book_gig', kwargs={'gig_id': self.gig.pk}),
            {
                'requested_date': timezone.localdate() + timedelta(days=2),
                'hours': 3,
                'service_address': 'Flat 101, Greenwood Block',
                'notes': 'Afternoon preferred',
            },
        )
        self.assertRedirects(book_resp, reverse('services:dashboard'))
        booking = ServiceBooking.objects.get(requester=self.member, gig=self.gig)
        self.assertEqual(booking.estimated_total, 750)
        self.assertEqual(booking.status, 'pending')

        # Member cannot edit provider's gig (403)
        edit_forbidden = self.client.get(
            reverse('services:gig_edit', kwargs={'gig_id': self.gig.pk})
        )
        self.assertEqual(edit_forbidden.status_code, 403)

        # Provider accepts and completes booking
        self.client.logout()
        self.client.login(username='provider1', password='Password@123')
        self.client.post(
            reverse(
                'services:update_booking_status',
                kwargs={'booking_id': booking.pk, 'new_status': 'accepted'},
            )
        )
        self.client.post(
            reverse(
                'services:update_booking_status',
                kwargs={'booking_id': booking.pk, 'new_status': 'completed'},
            )
        )
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'completed')

        # Member leaves review
        self.client.logout()
        self.client.login(username='member1', password='Password@123')
        review_resp = self.client.post(
            reverse('services:add_review', kwargs={'booking_id': booking.pk}),
            {'rating': 5, 'comment': 'Very neat and punctual repair!'},
        )
        self.assertRedirects(
            review_resp,
            reverse('services:gig_detail', kwargs={'gig_id': self.gig.pk}),
        )
        self.assertEqual(ServiceReview.objects.filter(booking=booking).count(), 1)
