from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from accounts.models import MemberProfile


class AccountsTests(TestCase):
    def test_registration_creates_profile_group_and_sends_welcome_email(self):
        mail.outbox.clear()
        resp = self.client.post(
            reverse('accounts:register'),
            {
                'username': 'newneighbor',
                'first_name': 'Kiran',
                'last_name': 'Das',
                'email': 'kiran@example.com',
                'role': 'provider',
                'neighborhood': 'Oak Avenue',
                'phone': '9988776655',
                'password1': 'StrongPass@99',
                'password2': 'StrongPass@99',
            },
        )
        self.assertRedirects(resp, reverse('services:home'))
        self.assertEqual(resp.cookies['coop_area'].value, 'Oak Avenue')

        user = User.objects.get(username='newneighbor')
        self.assertTrue(MemberProfile.objects.filter(user=user, role='provider').exists())
        self.assertTrue(user.groups.filter(name='Providers').exists())
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['kiran@example.com'])
        self.assertIn('Welcome to NeighborCoop', mail.outbox[0].subject)

    def test_login_sends_email_and_profile_page_is_clean(self):
        User.objects.create_user(
            username='alice',
            email='alice@example.com',
            password='Password@123',
            first_name='Alice',
        )

        anon_profile = self.client.get(reverse('accounts:profile'))
        self.assertEqual(anon_profile.status_code, 302)

        mail.outbox.clear()
        login_resp = self.client.post(
            reverse('accounts:login'),
            {'username': 'alice', 'password': 'Password@123', 'remember_me': True},
        )
        self.assertRedirects(login_resp, reverse('services:home'))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['alice@example.com'])
        self.assertIn('Sign-In', mail.outbox[0].subject)

        profile_resp = self.client.get(reverse('accounts:profile'), follow=True)
        self.assertEqual(profile_resp.status_code, 200)
        self.assertContains(profile_resp, 'Alice')
        self.assertContains(profile_resp, 'Services Hired')
        self.assertContains(profile_resp, 'Incoming Requests')
        self.assertContains(profile_resp, 'Provider Portal')

        logout_resp = self.client.post(reverse('accounts:logout'))
        self.assertRedirects(logout_resp, reverse('services:home'))
