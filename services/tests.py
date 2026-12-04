import hashlib
import hmac
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from services.forms import AddToCartForm, CheckoutPaymentForm, GigServiceForm
from services.models import (
    BookingPayment,
    GigService,
    Notification,
    SentEmailLog,
    ServiceBooking,
    ServiceCategory,
    ServiceReview,
)
from services.qr import (
    _EXP,
    _FORMAT_STRINGS_M,
    _VERSION_SPEC_M,
    _create_base_matrix,
    _gf_mul,
    generate_qr_matrix,
    generate_qr_svg,
)


class ServicesPlatformTests(TestCase):
    def setUp(self):
        self.provider = User.objects.create_user(
            username='provider1',
            email='provider1@example.com',
            password='Password@123',
            first_name='Ramesh',
        )
        self.member = User.objects.create_user(
            username='member1',
            email='member1@example.com',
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

    def test_upi_qr_generator_roundtrip(self):
        uri = 'upi://pay?pa=neighborcoop@upi&pn=NeighborCoop&am=500.00&cu=INR&tn=NC123456'
        svg = generate_qr_svg(uri)
        self.assertIn('<svg', svg)
        self.assertIn('UPI Payment QR Code', svg)

        mat = generate_qr_matrix(uri)
        size = len(mat)
        ver = (size - 17) // 4
        fmt1 = 0
        for c in [0, 1, 2, 3, 4, 5, 7, 8]:
            fmt1 = (fmt1 << 1) | mat[8][c]
        for r in [7, 5, 4, 3, 2, 1, 0]:
            fmt1 = (fmt1 << 1) | mat[r][8]
        mask_id = _FORMAT_STRINGS_M.index(fmt1)

        _, reserved = _create_base_matrix(ver)

        def mask_fn(r, c):
            if mask_id == 0: return (r + c) % 2 == 0
            if mask_id == 1: return r % 2 == 0
            if mask_id == 2: return c % 3 == 0
            if mask_id == 3: return (r + c) % 3 == 0
            if mask_id == 4: return ((r // 2) + (c // 3)) % 2 == 0
            if mask_id == 5: return ((r * c) % 2) + ((r * c) % 3) == 0
            if mask_id == 6: return (((r * c) % 2) + ((r * c) % 3)) % 2 == 0
            return (((r + c) % 2) + ((r * c) % 3)) % 2 == 0

        bits = []
        col = size - 1
        upward = True
        while col > 0:
            if col == 6:
                col -= 1
            for r in (range(size - 1, -1, -1) if upward else range(size)):
                for dc in (0, -1):
                    c = col + dc
                    if not reserved[r][c]:
                        bits.append(mat[r][c] ^ (1 if mask_fn(r, c) else 0))
            upward = not upward
            col -= 2

        cws = [sum(bits[i * 8 + j] << (7 - j) for j in range(8)) for i in range(len(bits) // 8)]
        _, _, ec_cw, g1_b, g1_d, g2_b, g2_d = _VERSION_SPEC_M[ver]
        blocks_d = [[] for _ in range(g1_b + g2_b)]
        blocks_e = [[] for _ in range(g1_b + g2_b)]
        idx = 0
        for pos_i in range(max(g1_d, g2_d)):
            for b_idx in range(g1_b + g2_b):
                blen = g1_d if b_idx < g1_b else g2_d
                if pos_i < blen:
                    blocks_d[b_idx].append(cws[idx])
                    idx += 1
        for _ in range(ec_cw):
            for b_idx in range(g1_b + g2_b):
                blocks_e[b_idx].append(cws[idx])
                idx += 1

        for b_idx in range(g1_b + g2_b):
            full = blocks_d[b_idx] + blocks_e[b_idx]
            for root in range(ec_cw):
                val = 0
                x = _EXP[root]
                for coeff in full:
                    val = _gf_mul(val, x) ^ coeff
                self.assertEqual(val, 0)

    def test_home_and_category_views_clean_ui(self):
        home_resp = self.client.get(reverse('services:home'))
        self.assertEqual(home_resp.status_code, 200)
        self.assertContains(home_resp, 'Tap Leak Repair')
        self.assertContains(home_resp, '>Services<')
        self.assertContains(home_resp, 'To access account &amp; manage bookings')
        self.assertNotContains(home_resp, 'From Your Session')
        self.assertNotContains(home_resp, 'saved in session')
        self.assertNotContains(home_resp, 'Browse Services')
        self.assertNotContains(home_resp, '>Alerts<')
        self.assertNotContains(home_resp, '>Dashboard<')
        self.assertNotContains(home_resp, 'INT253')
        self.assertNotContains(home_resp, 'Built with Django')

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

    def test_form_validations(self):
        bad_gig_form = GigServiceForm(
            data={
                'category': self.category.pk,
                'service_code': 'badcode',
                'title': 'Test Gig',
                'description': 'Description text',
                'neighborhood': 'Greenwood Block',
                'hourly_rate': 20,
                'availability': 'flexible',
                'is_active': True,
            }
        )
        self.assertFalse(bad_gig_form.is_valid())
        self.assertIn('service_code', bad_gig_form.errors)
        self.assertIn('hourly_rate', bad_gig_form.errors)

        past_cart_form = AddToCartForm(
            data={
                'requested_date': timezone.localdate() - timedelta(days=1),
                'hours': 2,
            }
        )
        self.assertFalse(past_cart_form.is_valid())
        self.assertIn('requested_date', past_cart_form.errors)

        bad_upi_checkout = CheckoutPaymentForm(
            data={
                'service_address': 'House 12',
                'payment_method': 'upi',
                'upi_id': '9813609545',
            }
        )
        self.assertFalse(bad_upi_checkout.is_valid())
        self.assertIn('upi_id', bad_upi_checkout.errors)

    def test_hire_cart_qr_checkout_dual_portals_and_two_sided_emails(self):
        self.client.login(username='member1', password='Password@123')
        scheduled_date = timezone.localdate() + timedelta(days=2)

        # Add gig to Hire Cart
        add_resp = self.client.post(
            reverse('services:add_to_cart', kwargs={'gig_id': self.gig.pk}),
            {
                'requested_date': scheduled_date,
                'hours': 3,
                'notes': 'Afternoon preferred',
                'action': 'add_to_cart',
            },
        )
        self.assertRedirects(add_resp, reverse('services:cart'))

        # Checkout page renders Razorpay Checkout when configured (mocked API order)
        with override_settings(
            RAZORPAY_CONFIGURED=True,
            RAZORPAY_KEY_ID='rzp_test_12345',
            RAZORPAY_KEY_SECRET='secret_test_key',
        ), patch(
            'services.views.create_razorpay_order',
            return_value=({'id': 'order_Test999', 'amount': 75000, 'currency': 'INR'}, None),
        ):
            checkout_get = self.client.get(reverse('services:checkout'))
            self.assertEqual(checkout_get.status_code, 200)
            self.assertContains(checkout_get, 'checkout.razorpay.com/v1/checkout.js')
            self.assertContains(checkout_get, 'order_Test999')

            # Tampered Razorpay signature must be rejected
            bad_verify = self.client.post(
                reverse('services:razorpay_verify'),
                {
                    'razorpay_order_id': 'order_Test999',
                    'razorpay_payment_id': 'pay_Test123',
                    'razorpay_signature': 'tampered_sig',
                    'service_address': 'Flat 101, Greenwood Block',
                },
            )
            self.assertRedirects(bad_verify, reverse('services:checkout'))
            self.assertEqual(ServiceBooking.objects.count(), 0)

            # Valid Razorpay HMAC-SHA256 signature creates booking & emails both sides
            valid_sig = hmac.new(
                b'secret_test_key',
                b'order_Test999|pay_Test123',
                hashlib.sha256,
            ).hexdigest()
            mail.outbox.clear()
            ok_verify = self.client.post(
                reverse('services:razorpay_verify'),
                {
                    'razorpay_order_id': 'order_Test999',
                    'razorpay_payment_id': 'pay_Test123',
                    'razorpay_signature': valid_sig,
                    'service_address': 'Flat 101, Greenwood Block',
                },
            )
            self.assertRedirects(ok_verify, reverse('services:my_hires'))

        booking = ServiceBooking.objects.get(requester=self.member, gig=self.gig)
        payment = BookingPayment.objects.get(booking=booking)
        self.assertEqual(payment.payment_method, 'razorpay')
        self.assertEqual(payment.payment_reference, 'pay_Test123')
        self.assertEqual(payment.payment_status, 'paid')
        # Provider new-work email + Hirer pending email + Hirer full Billing Receipt email
        self.assertEqual(len(mail.outbox), 3)
        recipients = [m.to[0] for m in mail.outbox]
        self.assertIn('provider1@example.com', recipients)
        self.assertEqual(recipients.count('member1@example.com'), 2)
        receipt_emails = [m for m in mail.outbox if 'Billing Receipt INV-pay_Test123' in m.subject]
        self.assertEqual(len(receipt_emails), 1)
        self.assertIn('Tap Leak Repair', receipt_emails[0].body)
        self.assertIn('Rs. 750.00', receipt_emails[0].body)
        self.assertEqual(len(receipt_emails[0].alternatives), 1)
        self.assertIn('NeighborCoop', receipt_emails[0].alternatives[0][0])
        self.assertEqual(SentEmailLog.objects.count(), 3)

        # Receipt page accessible to hirer & provider, forbidden to others
        receipt_resp = self.client.get(reverse('services:booking_receipt', kwargs={'booking_id': booking.pk}))
        self.assertEqual(receipt_resp.status_code, 200)
        self.assertContains(receipt_resp, 'INV-pay_Test123')
        other_user = User.objects.create_user(username='outsider', password='Password@123')
        self.client.logout()
        self.client.login(username='outsider', password='Password@123')
        self.assertEqual(
            self.client.get(reverse('services:booking_receipt', kwargs={'booking_id': booking.pk})).status_code,
            403,
        )
        self.client.logout()
        self.client.login(username='member1', password='Password@123')

        # Hirer sees Pending with provider name/email on Services Hired page
        hires_member = self.client.get(reverse('services:my_hires'))
        self.assertContains(hires_member, 'Pending with Ramesh')
        self.assertContains(hires_member, 'Services Hired')

        # Provider sees incoming work on BOTH Incoming Requests AND Provider Portal
        self.client.logout()
        self.client.login(username='provider1', password='Password@123')
        incoming_resp = self.client.get(reverse('services:incoming_requests'))
        self.assertContains(incoming_resp, 'Incoming Requests')
        self.assertContains(incoming_resp, 'Tap Leak Repair')
        portal_resp = self.client.get(reverse('services:provider_portal'))
        self.assertContains(portal_resp, 'Tap Leak Repair')

        # Provider accepts -> emails sent to BOTH hirer and provider
        mail.outbox.clear()
        self.client.post(
            reverse(
                'services:update_booking_status',
                kwargs={'booking_id': booking.pk, 'new_status': 'accepted'},
            )
        )
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'accepted')
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual({m.to[0] for m in mail.outbox}, {'member1@example.com', 'provider1@example.com'})

        # Complete and review
        self.client.post(
            reverse(
                'services:update_booking_status',
                kwargs={'booking_id': booking.pk, 'new_status': 'completed'},
            )
        )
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

    def test_provider_reject_emails_both_sides_and_shows_on_dashboard(self):
        booking = ServiceBooking.objects.create(
            gig=self.gig,
            requester=self.member,
            requested_date=timezone.localdate() + timedelta(days=3),
            hours=2,
            service_address='Flat 303',
            status='pending',
        )
        self.client.login(username='provider1', password='Password@123')
        mail.outbox.clear()

        resp = self.client.post(
            reverse(
                'services:update_booking_status',
                kwargs={'booking_id': booking.pk, 'new_status': 'rejected'},
            ),
            {'next': 'services:incoming_requests'},
        )
        self.assertRedirects(resp, reverse('services:incoming_requests'))
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'rejected')
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual({m.to[0] for m in mail.outbox}, {'member1@example.com', 'provider1@example.com'})

        self.client.logout()
        self.client.login(username='member1', password='Password@123')
        hires_resp = self.client.get(reverse('services:my_hires'))
        self.assertContains(hires_resp, 'Rejected by Ramesh')
