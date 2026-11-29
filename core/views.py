from django.shortcuts import redirect, render
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from journeys.services import get_active_journey
from journeys.models import JourneySession
from r_outes.models import Route


def home(request):
  active_journey = None
  home_routes = []
  if request.user.is_authenticated and request.user.role == 'PASSANGER':
    active_journey = get_active_journey(request.user)
    home_routes = (
      Route.objects.annotate(stage_total=Count('stages'))
      .order_by('name')[:6]
    )
  elif not request.user.is_authenticated:
    # Landing live-route board: real routes with origin→terminus and
    # stage counts; live freshness comes from /trips/live/ client-side.
    for route in (
      Route.objects.annotate(stage_total=Count('stages'))
      .filter(stage_total__gt=0)
      .order_by('name')[:3]
    ):
      stages = list(route.stages.order_by('sequence_order'))
      home_routes.append({
        'id': route.pk,
        'name': route.name,
        'stage_total': route.stage_total,
        'origin': stages[0].name if stages else '',
        'terminus': stages[-1].name if stages else '',
      })
  return render(request, 'core/home.html', {
    'active_journey': active_journey,
    'home_routes': home_routes,
  })


def offline(request):
  return render(request, 'offline.html')

@login_required
def dashboard(request):
  if request.user.role == 'CONDUCTOR':
    return redirect('conductor:dashboard')

  context = {}
  if request.user.role == 'PASSANGER':
    context['active_journey'] = get_active_journey(request.user)
    if context['active_journey']:
      route = context['active_journey'].trip.route
      context['trip_stage_total'] = route.stages.count()
      first_stage = route.stages.order_by('sequence_order').first()
      context['trip_first_stage'] = first_stage.name if first_stage else ''
      context['trip_operator'] = context['active_journey'].trip.matatu.operator
    context['recent_journeys'] = JourneySession.objects.filter(
      passenger=request.user, status=JourneySession.Status.ENDED
    ).select_related(
      'trip__route', 'trip__matatu', 'destination_stage'
    ).order_by('-start_time')[:3]
  return render(request, "core/dashboard.html", context)
