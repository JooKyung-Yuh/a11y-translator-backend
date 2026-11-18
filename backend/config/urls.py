from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/', include('accounts.urls')),
    path('api/', include('teams.urls')),
    path('api/', include('projects.urls')),
    path('api/', include('scans.urls')),
    path('api/', include('tasks.urls')),
    path('api/', include('comments.urls')),
    path('api/', include('notifications.urls')),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
