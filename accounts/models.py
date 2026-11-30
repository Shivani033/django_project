from django.contrib.auth.models import User
from django.db import models


class MemberProfile(models.Model):
    """Extended cooperative profile tied to Django's built-in User model."""

    ROLE_CHOICES = [
        ('member', 'Community Member'),
        ('provider', 'Service Provider'),
        ('both', 'Member & Provider'),
    ]

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='profile',
    )
    role = models.CharField(
        max_length=20,
        choices=ROLE_CHOICES,
        default='member',
    )
    neighborhood = models.CharField(max_length=100, default='Greenwood Block')
    phone = models.CharField(max_length=20, blank=True)
    bio = models.TextField(blank=True)
    joined_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.user.username} ({self.get_role_display()})'
