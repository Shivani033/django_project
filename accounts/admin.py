from django.contrib import admin

from .models import MemberProfile


@admin.register(MemberProfile)
class MemberProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'role', 'neighborhood', 'phone', 'joined_at')
    list_filter = ('role', 'neighborhood')
    search_fields = ('user__username', 'user__email', 'neighborhood')
