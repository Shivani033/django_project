from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from accounts.models import MemberProfile


class AccountsTests(TestCase):
    def test_registration_creates_profile_group_and_cookie(self):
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

    def test_login_logout_and_profile_access(self):
        User.objects.create_user(username='alice', password='Password@123')

        anon_profile = self.client.get(reverse('accounts:profile'))
        self.assertEqual(anon_profile.status_code, 302)

        login_resp = self.client.post(
            reverse('accounts:login'),
            {'username': 'alice', 'password': 'Password@123', 'remember_me': True},
        )
        self.assertRedirects(login_resp, reverse('services:home'))

        profile_resp = self.client.get(reverse('accounts:profile'))
        self.assertEqual(profile_resp.status_code, 200)
        self.assertContains(profile_resp, 'alice')

        logout_resp = self.client.post(reverse('accounts:logout'))
        self.assertRedirects(logout_resp, reverse('services:home'))
