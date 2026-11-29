from django.shortcuts import render, redirect
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.db.models import Count
from django.views.decorators.http import require_POST

from r_outes.models import Route


from .forms import CustomUserCreationForm, ProfileImageForm
from .models import User

# Create your views here.


class MatatuLoginView(LoginView):
  template_name = "accounts/login.html"

  def get_context_data(self, **kwargs):
    context = super().get_context_data(**kwargs)
    context.update(_auth_network_context())
    return context


def _auth_network_context():
  """Real network numbers + a compact live-board payload for auth pages."""
  routes = (
    Route.objects.annotate(stage_total=Count('stages'))
    .filter(stage_total__gt=0)
    .order_by('name')[:3]
  )
  board = []
  net_stages = 0
  for route in routes:
    stages = list(route.stages.order_by('sequence_order'))
    net_stages += route.stage_total
    board.append({
      'id': route.pk,
      'name': route.name,
      'stage_total': route.stage_total,
      'origin': stages[0].name if stages else '',
      'terminus': stages[-1].name if stages else '',
    })
  return {
    'net_routes': Route.objects.count(),
    'net_stages': net_stages,
    'board_routes': board,
  }


def register(request):
  if request.method == 'POST':
    form = CustomUserCreationForm(request.POST)
    if form.is_valid():
      user = form.save()
      login(request, user) #login user after registration
      messages.success(request, f'User {user.username} created successfully!')
      return redirect("core:dashboard")
  else:
    form = CustomUserCreationForm()
  return render(request, "accounts/register.html", {'form': form, **_auth_network_context()})

@require_POST
def log_out(request):
  # POST-only: a GET endpoint would let any page log a user out via <img src=...>
  logout(request)
  return redirect("core:home")


@login_required
def profile(request):
  old_image = request.user.profile_image
  if request.method == 'POST':
    form = ProfileImageForm(request.POST, request.FILES, instance=request.user)
    if form.is_valid():
      user = form.save()
      if old_image and old_image.name != user.profile_image.name:
        old_image.delete(save=False)
      messages.success(request, 'Your profile photo was updated.')
      return redirect('accounts:profile')
  else:
    form = ProfileImageForm(instance=request.user)
  return render(request, "accounts/profile.html", {'form': form})
