from datetime import timedelta

from django.contrib.auth.models import Group, Permission, User
from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.models import MemberProfile
from services.models import (
    BookingPayment,
    GigService,
    Notification,
    ServiceBooking,
    ServiceCategory,
    ServiceReview,
)


class Command(BaseCommand):
    help = 'Seed NeighborCoop with cooperative groups, sample members, categories, gigs, and bookings.'

    def handle(self, *args, **options):
        providers_group, _ = Group.objects.get_or_create(name='Providers')
        members_group, _ = Group.objects.get_or_create(name='Members')

        gig_perms = Permission.objects.filter(
            content_type__app_label='services',
            codename__in=['add_gigservice', 'change_gigservice', 'delete_gigservice', 'view_gigservice'],
        )
        providers_group.permissions.set(gig_perms)

        view_gig_perm = Permission.objects.filter(
            content_type__app_label='services',
            codename='view_gigservice',
        )
        members_group.permissions.set(view_gig_perm)

        # Create admin and sample cooperative users
        admin_user, created = User.objects.get_or_create(
            username='coopadmin',
            defaults={'email': 'admin@neighborcoop.local', 'first_name': 'Coop', 'last_name': 'Admin'},
        )
        if created:
            admin_user.set_password('Admin@1234')
            admin_user.is_staff = True
            admin_user.is_superuser = True
            admin_user.save()
            MemberProfile.objects.get_or_create(
                user=admin_user,
                defaults={'role': 'both', 'neighborhood': 'Greenwood Block'},
            )

        sample_users = [
            ('ramesh', 'Ramesh', 'Verma', 'ramesh@neighborcoop.local', 'provider', 'Greenwood Block', '9876501101'),
            ('meera', 'Meera', 'Nair', 'meera@neighborcoop.local', 'provider', 'Cedar Lane', '9876501102'),
            ('ananya', 'Ananya', 'Sharma', 'ananya@neighborcoop.local', 'member', 'Greenwood Block', '9876501103'),
        ]

        users_by_name = {}
        for username, first, last, email, role, area, phone in sample_users:
            user, was_created = User.objects.get_or_create(
                username=username,
                defaults={'first_name': first, 'last_name': last, 'email': email},
            )
            if was_created:
                user.set_password('Coop@1234')
                user.save()
            MemberProfile.objects.get_or_create(
                user=user,
                defaults={'role': role, 'neighborhood': area, 'phone': phone},
            )
            user.groups.add(providers_group if role in ('provider', 'both') else members_group)
            users_by_name[username] = user

        # Categories
        categories_data = [
            ('Home Repairs', 'home-repairs', 'REPAIR', 'Plumbing, electrical maintenance, carpentry, and appliance fixes.'),
            ('Gardening & Outdoors', 'gardening-outdoors', 'GREEN', 'Lawn trimming, kitchen garden setup, and community park care.'),
            ('Elder & Child Care', 'elder-child-care', 'CARE', 'Trusted neighborhood companionship, errands, and after-school help.'),
            ('Home Tutoring', 'home-tutoring', 'STUDY', 'School homework mentoring, math/science coaching, and computer basics.'),
            ('Cleaning & Upkeep', 'cleaning-upkeep', 'CLEAN', 'Deep home cleaning, water tank scrubbing, and society common areas.'),
        ]

        categories = {}
        for name, slug, icon_tag, desc in categories_data:
            cat, _ = ServiceCategory.objects.get_or_create(
                slug=slug,
                defaults={'name': name, 'icon_tag': icon_tag, 'description': desc},
            )
            categories[slug] = cat

        # Gigs
        gigs_data = [
            (
                'PL-101',
                'home-repairs',
                users_by_name['ramesh'],
                'Tap Leak Repair & Plumbing Checkup',
                'Quick, reliable repair of dripping faucets, sink traps, and bathroom fittings using standard parts.',
                'Greenwood Block',
                250,
                'flexible',
            ),
            (
                'EL-102',
                'home-repairs',
                users_by_name['ramesh'],
                'Ceiling Fan & Switchboard Maintenance',
                'Safe inspection and replacement of wall switches, regulators, LED fixtures, and ceiling fan capacitors.',
                'Greenwood Block',
                300,
                'weekdays',
            ),
            (
                'GD-201',
                'gardening-outdoors',
                users_by_name['meera'],
                'Terrace & Kitchen Garden Setup',
                'Soil preparation, organic compost mixing, seasonal vegetable potting, and balcony plant care.',
                'Cedar Lane',
                220,
                'weekends',
            ),
            (
                'CR-301',
                'elder-child-care',
                users_by_name['meera'],
                'Senior Grocery Run & Pharmacy Assistance',
                'Friendly weekly help for senior residents with local groceries, prescription pickups, and bill errands.',
                'Cedar Lane',
                180,
                'flexible',
            ),
            (
                'TU-401',
                'home-tutoring',
                users_by_name['meera'],
                'Class 6-10 Science & Python Basics Tutoring',
                'Interactive one-on-one or small cooperative group sessions for school science and beginner Python.',
                'Greenwood Block',
                350,
                'weekdays',
            ),
            (
                'CL-501',
                'cleaning-upkeep',
                users_by_name['ramesh'],
                'Community Hall & Balcony Pressure Wash',
                'Eco-friendly scrubbing and pressure wash for apartment balconies, driveways, and shared staircases.',
                'Maple Court',
                280,
                'weekends',
            ),
        ]

        gigs = {}
        for code, cat_slug, provider, title, desc, area, rate, avail in gigs_data:
            gig, _ = GigService.objects.get_or_create(
                service_code=code,
                defaults={
                    'category': categories[cat_slug],
                    'provider': provider,
                    'title': title,
                    'description': desc,
                    'neighborhood': area,
                    'hourly_rate': rate,
                    'availability': avail,
                    'is_active': True,
                },
            )
            gigs[code] = gig

        # Sample completed booking + review + pending request with payment & notification
        if not ServiceBooking.objects.exists():
            completed_booking = ServiceBooking.objects.create(
                gig=gigs['PL-101'],
                requester=users_by_name['ananya'],
                requested_date=timezone.localdate() + timedelta(days=1),
                hours=2,
                service_address='Flat 204, Greenwood Block',
                notes='Kitchen sink tap is dripping steadily.',
                status='completed',
            )
            BookingPayment.objects.create(
                booking=completed_booking,
                payment_method='upi',
                payment_reference='NC-SEED1001',
                amount=500,
                payment_status='paid',
            )
            ServiceReview.objects.create(
                booking=completed_booking,
                reviewer=users_by_name['ananya'],
                rating=5,
                comment='Arrived on time and fixed the washer cleanly at the exact cooperative rate.',
            )
            pending_booking = ServiceBooking.objects.create(
                gig=gigs['GD-201'],
                requester=users_by_name['ananya'],
                requested_date=timezone.localdate() + timedelta(days=3),
                hours=3,
                service_address='Flat 204, Greenwood Block',
                notes='Setting up 6 balcony herb pots.',
                status='pending',
            )
            BookingPayment.objects.create(
                booking=pending_booking,
                payment_method='upi',
                payment_reference='NC-SEED1002',
                amount=660,
                payment_status='paid',
            )
            Notification.objects.create(
                recipient=users_by_name['meera'],
                booking=pending_booking,
                title=f'You got new work! {gigs["GD-201"].title}',
                message='Ananya Sharma hired you for Terrace & Kitchen Garden Setup. Please accept or reject in the Provider Portal.',
            )

        self.stdout.write(self.style.SUCCESS('NeighborCoop sample data seeded successfully.'))
