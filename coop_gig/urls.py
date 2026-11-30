from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('accounts/', include('accounts.urls')),
    path('', include('services.urls')),
]

handler403 = 'services.views.custom_403_view'
handler404 = 'services.views.custom_404_view'
handler500 = 'services.views.custom_500_view'
