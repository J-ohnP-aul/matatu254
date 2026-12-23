"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/4.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from pathlib import Path

from django.contrib import admin
from django.conf import settings
from django.conf.urls.static import static
from django.urls import path, include
from django.views.static import serve

BASE_DIR = Path(__file__).resolve().parent.parent

urlpatterns = [
    path('admin/', admin.site.urls),
    path('manifest.json', serve, {'document_root': str(BASE_DIR), 'path': 'manifest.json'}),
    path('sw.js', serve, {'document_root': str(BASE_DIR), 'path': 'sw.js'}),
    path('', include('core.urls')),
    path('', include('r_outes.urls')),
    path('accounts/', include('accounts.urls')),
    path('trips/', include('trips.urls')),
    path('fleet/', include('fleet.urls')),
    path('journeys/', include('journeys.urls')),
    path('payment/', include('payment.urls')),
    path('conductor/', include('conductor.urls')),
    path('management/', include('management.urls')),
    path('notifications/', include('notifications.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
