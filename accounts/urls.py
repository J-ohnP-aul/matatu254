from django.contrib.auth import login, views
from django.urls import path
from django.contrib.auth import views as auth_views

from . import views
app_name = "accounts"

urlpatterns = [
  path('login/', views.MatatuLoginView.as_view(), name="login"),
  path('logout/', views.log_out, name='logout'),
  path('profile/', views.profile, name='profile'),
  path("register", views.register, name="register"),
]
