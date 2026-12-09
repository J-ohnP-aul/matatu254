from decimal import Decimal, InvalidOperation

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.db import IntegrityError, transaction, models
from django.db.models import Count, Q
from django.utils import timezone
from django.views.decorators.http import require_POST

from fleet.models import Matatu, QRCode
from r_outes.models import Route, Stage
from trips.models import ActiveTrip
from journeys.models import JourneySession
from notifications.models import Notification
from core.models import SystemConfig
from accounts.models import User
from .forms import ConductorForm


def is_admin(user):
    return user.is_authenticated and user.role == 'ADMIN'


@login_required
@user_passes_test(is_admin)
def dashboard(request):
    """Admin dashboard overview"""
    stats = {
        'total_matatus': Matatu.objects.count(),
        'total_conductors': User.objects.filter(role=User.CONDUCTOR).count(),
        'active_conductors': User.objects.filter(role=User.CONDUCTOR, is_active=True).count(),
        'assigned_conductors': User.objects.filter(role=User.CONDUCTOR).filter(
            Q(matatu__isnull=False) | Q(matatus__isnull=False)
        ).distinct().count(),
        'active_trips': ActiveTrip.objects.filter(status=ActiveTrip.Status.ACTIVE).count(),
        'total_routes': Route.objects.count(),
        'total_stages': Stage.objects.count(),
        'total_passengers': JourneySession.objects.values('passenger').distinct().count(),
        'pending_notifications': Notification.objects.filter(status=Notification.Status.SENT).count(),
    }
    recent_trips = ActiveTrip.objects.select_related('matatu', 'route').order_by('-start_time')[:10]
    return render(request, "management/dashboard.html", {
        'stats': stats,
        'recent_trips': recent_trips,
    })


# ===== MATATU MANAGEMENT =====

@login_required
@user_passes_test(is_admin)
def matatu_list(request):
    matatus = Matatu.objects.annotate(
        trip_count=Count('activetrip'),
        qr_status=Count('qr_code')
    ).order_by('-created_at')
    return render(request, "management/matatu_list.html", {'matatus': matatus})


@login_required
@user_passes_test(is_admin)
def matatu_create(request):
    if request.method == 'POST':
        registration = request.POST.get('registration_number', '').strip().upper()
        operator = request.POST.get('operator', '').strip()
        owner_id = request.POST.get('owner')
        
        if not registration or not operator:
            messages.error(request, "Registration number and operator are required")
        else:
            matatu = Matatu.objects.create(
                registration_number=registration,
                operator=operator,
                owner_id=owner_id if owner_id else None
            )
            # Auto-create QR code
            QRCode.objects.create(
                matatu=matatu,
                code_value=f"MAT-{matatu.id:04d}",
                status=QRCode.Status.ACTIVE
            )
            messages.success(request, f"Matatu {registration} created with QR code")
            return redirect('management:matatu-list')
    
    conductors = User.objects.filter(role=User.CONDUCTOR)
    return render(request, "management/matatu_form.html", {
        'conductors': conductors,
        'action': 'Create'
    })


@login_required
@user_passes_test(is_admin)
def matatu_edit(request, pk):
    matatu = get_object_or_404(Matatu, pk=pk)
    if request.method == 'POST':
        matatu.registration_number = request.POST.get('registration_number', '').strip().upper()
        matatu.operator = request.POST.get('operator', '').strip()
        owner_id = request.POST.get('owner')
        matatu.owner_id = owner_id if owner_id else None
        matatu.save()
        messages.success(request, "Matatu updated")
        return redirect('management:matatu-list')
    
    conductors = User.objects.filter(role=User.CONDUCTOR)
    return render(request, "management/matatu_form.html", {
        'matatu': matatu,
        'conductors': conductors,
        'action': 'Edit'
    })


@login_required
@user_passes_test(is_admin)
def matatu_qr(request, pk):
    matatu = get_object_or_404(Matatu, pk=pk)
    qr, created = QRCode.objects.get_or_create(
        matatu=matatu,
        defaults={'code_value': f"MAT-{matatu.id:04d}", 'status': QRCode.Status.ACTIVE}
    )
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'regenerate':
            qr.code_value = f"MAT-{matatu.id:04d}-{timezone.now().strftime('%Y%m%d%H%M')}"
            qr.status = QRCode.Status.ACTIVE
            qr.save()
            messages.success(request, "QR code regenerated")
        elif action == 'toggle':
            qr.status = QRCode.Status.INACTIVE if qr.status == QRCode.Status.ACTIVE else QRCode.Status.ACTIVE
            qr.save()
            messages.success(request, f"QR code {'activated' if qr.status == QRCode.Status.ACTIVE else 'deactivated'}")
        return redirect('management:matatu-qr', pk=pk)
    
    # Generate QR image for display
    import qrcode
    from io import BytesIO
    import base64
    qr_img = qrcode.make(qr.code_value)
    buffer = BytesIO()
    qr_img.save(buffer, format='PNG')
    qr_b64 = base64.b64encode(buffer.getvalue()).decode('utf-8')
    
    return render(request, "management/matatu_qr.html", {
        'matatu': matatu,
        'qr': qr,
        'qr_b64': qr_b64,
    })


# ===== ROUTE MANAGEMENT =====

@login_required
@user_passes_test(is_admin)
def route_list(request):
    routes = Route.objects.annotate(
        stages_count=Count('stages'),
        trip_count=Count('activetrip')
    ).order_by('name')
    return render(request, "management/route_list.html", {'routes': routes})


@login_required
@user_passes_test(is_admin)
def route_create(request):
    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()
        if not name:
            messages.error(request, "Route name is required")
        else:
            route = Route.objects.create(name=name, description=description)
            messages.success(request, f"Route '{name}' created")
            return redirect('management:route-stages', pk=route.pk)
    return render(request, "management/route_form.html", {'action': 'Create'})


@login_required
@user_passes_test(is_admin)
def route_edit(request, pk):
    route = get_object_or_404(Route, pk=pk)
    if request.method == 'POST':
        route.name = request.POST.get('name', '').strip()
        route.description = request.POST.get('description', '').strip()
        route.save()
        messages.success(request, "Route updated")
        return redirect('management:route-list')
    return render(request, "management/route_form.html", {'route': route, 'action': 'Edit'})


@login_required
@user_passes_test(is_admin)
def route_stages(request, pk):
    route = get_object_or_404(Route, pk=pk)
    stages = route.stages.order_by('sequence_order')
    return render(request, "management/route_stages.html", {'route': route, 'stages': stages})


def _parse_stage_fields(request):
    """Validate stage form POST data.

    Returns (fields, error): fields is a dict of cleaned values, error a
    user-facing message (or None). Raw int()/DecimalField writes used to
    raise unhandled ValueError/IntegrityError 500s on typos.
    """
    name = request.POST.get('name', '').strip()
    raw_order = request.POST.get('sequence_order', '').strip()
    raw_lat = request.POST.get('latitude', '').strip()
    raw_long = request.POST.get('longitude', '').strip()
    if not all([name, raw_order, raw_lat, raw_long]):
        return None, "All fields are required"
    try:
        sequence_order = int(raw_order)
        latitude = Decimal(raw_lat)
        longitude = Decimal(raw_long)
    except (InvalidOperation, ValueError):
        return None, "Sequence order, latitude and longitude must be valid numbers"
    if sequence_order < 1:
        return None, "Sequence order must be 1 or greater"
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return None, "Latitude must be between -90 and 90 and longitude between -180 and 180"
    return {
        'name': name,
        'sequence_order': sequence_order,
        'latitude': latitude,
        'longitude': longitude,
    }, None


@login_required
@user_passes_test(is_admin)
def stage_create(request, pk):
    route = get_object_or_404(Route, pk=pk)
    if request.method == 'POST':
        fields, error = _parse_stage_fields(request)
        if error:
            messages.error(request, error)
        else:
            try:
                # Nested atomic: a savepoint so the failed insert rolls back
                # cleanly and the form can re-render inside this request.
                with transaction.atomic():
                    Stage.objects.create(route=route, **fields)
            except IntegrityError:
                messages.error(
                    request,
                    f"A stage with sequence order {fields['sequence_order']} already exists on this route",
                )
            else:
                messages.success(request, f"Stage '{fields['name']}' added")
                return redirect('management:route-stages', pk=route.pk)

    # Suggest next sequence order
    next_order = (route.stages.aggregate(max_order=models.Max('sequence_order'))['max_order'] or 0) + 1
    return render(request, "management/stage_form.html", {
        'route': route,
        'next_order': next_order,
        'action': 'Create'
    })


@login_required
@user_passes_test(is_admin)
def stage_edit(request, pk):
    stage = get_object_or_404(Stage, pk=pk)
    if request.method == 'POST':
        fields, error = _parse_stage_fields(request)
        if error:
            messages.error(request, error)
        else:
            try:
                with transaction.atomic():
                    stage.name = fields['name']
                    stage.sequence_order = fields['sequence_order']
                    stage.latitude = fields['latitude']
                    stage.longitude = fields['longitude']
                    stage.save()
            except IntegrityError:
                messages.error(
                    request,
                    f"A stage with sequence order {fields['sequence_order']} already exists on this route",
                )
            else:
                messages.success(request, "Stage updated")
                return redirect('management:route-stages', pk=stage.route.pk)
    return render(request, "management/stage_form.html", {
        'stage': stage,
        'route': stage.route,
        'action': 'Edit'
    })


@login_required
@user_passes_test(is_admin)
@require_POST
def stage_delete(request, pk):
    stage = get_object_or_404(Stage, pk=pk)
    route_pk = stage.route.pk
    if request.method == 'POST':
        stage.delete()
        messages.success(request, "Stage deleted")
    return redirect('management:route-stages', pk=route_pk)


# ===== TRIP MANAGEMENT =====

@login_required
@user_passes_test(is_admin)
def trip_list(request):
    trips = ActiveTrip.objects.select_related('matatu', 'route').order_by('-start_time')
    return render(request, "management/trip_list.html", {'trips': trips})


@login_required
@user_passes_test(is_admin)
def trip_create(request):
    if request.method == 'POST':
        matatu_id = request.POST.get('matatu')
        route_id = request.POST.get('route')
        status = request.POST.get('status', ActiveTrip.Status.CREATED)
        
        if not matatu_id or not route_id:
            messages.error(request, "Matatu and route are required")
        else:
            trip = ActiveTrip.objects.create(
                matatu_id=matatu_id,
                route_id=route_id,
                status=status,
            )
            messages.success(request, f"Trip created for {trip.matatu}")
            return redirect('management:trip-list')
    
    matatus = Matatu.objects.all()
    routes = Route.objects.all()
    return render(request, "management/trip_form.html", {
        'matatus': matatus,
        'routes': routes,
        'status_choices': ActiveTrip.Status.choices,
        'action': 'Create'
    })


@login_required
@user_passes_test(is_admin)
@require_POST
def trip_start(request, pk):
    trip = get_object_or_404(ActiveTrip, pk=pk)
    if trip.status == ActiveTrip.Status.CREATED:
        trip.status = ActiveTrip.Status.ACTIVE
        trip.start_time = timezone.now()
        trip.save()
        messages.success(request, "Trip started")
    else:
        messages.error(request, "Trip cannot be started from current status")
    return redirect('management:trip-list')


@login_required
@user_passes_test(is_admin)
@require_POST
def trip_end(request, pk):
    from trips.services import complete_trip
    trip = get_object_or_404(ActiveTrip, pk=pk)
    if complete_trip(trip, cancelled=False):
        messages.success(request, "Trip ended")
    else:
        messages.error(request, "Trip cannot be ended from current status")
    return redirect('management:trip-list')


@login_required
@user_passes_test(is_admin)
@require_POST
def trip_cancel(request, pk):
    from trips.services import complete_trip
    trip = get_object_or_404(ActiveTrip, pk=pk)
    if complete_trip(trip, cancelled=True):
        messages.success(request, "Trip cancelled")
    else:
        messages.error(request, "Trip cannot be cancelled from current status")
    return redirect('management:trip-list')


# ===== SYSTEM CONFIG =====

@login_required
@user_passes_test(is_admin)
def system_config(request):
    configs = SystemConfig.objects.all().order_by('key')
    if request.method == 'POST':
        key = request.POST.get('key', '').strip()
        value = request.POST.get('value', '').strip()
        if key:
            SystemConfig.objects.update_or_create(key=key, defaults={'value': value})
            messages.success(request, f"Config '{key}' saved")
        return redirect('management:system-config')
    return render(request, "management/system_config.html", {'configs': configs})


@login_required
@user_passes_test(is_admin)
def system_config_edit(request, pk):
    config = get_object_or_404(SystemConfig, pk=pk)
    if request.method == 'POST':
        config.value = request.POST.get('value', '').strip()
        config.save()
        messages.success(request, "Config updated")
        return redirect('management:system-config')
    return render(request, "management/system_config_form.html", {'config': config})


# ===== CONDUCTOR MANAGEMENT =====


def _conductor_matatu(conductor):
    if conductor.matatu_id:
        return conductor.matatu
    return Matatu.objects.filter(owner=conductor).first()


def _apply_conductor_assignment(conductor, matatu):
    """Keep direct crew assignment and legacy Matatu.owner assignment consistent."""
    old_direct = conductor.matatu
    old_owner_matatu = Matatu.objects.filter(owner=conductor).first()

    if old_direct and old_direct != matatu:
        if old_direct.owner_id == conductor.pk:
            old_direct.owner = None
            old_direct.save(update_fields=['owner'])
    if old_owner_matatu and old_owner_matatu != matatu:
        if old_owner_matatu.owner_id == conductor.pk:
            old_owner_matatu.owner = None
            old_owner_matatu.save(update_fields=['owner'])

    conductor.matatu = matatu
    conductor.save(update_fields=['matatu'])

    if matatu:
        if matatu.owner_id in (None, conductor.pk):
            matatu.owner = conductor
            matatu.save(update_fields=['owner'])
    elif old_owner_matatu and old_owner_matatu.owner_id == conductor.pk:
        old_owner_matatu.owner = None
        old_owner_matatu.save(update_fields=['owner'])


@login_required
@user_passes_test(is_admin)
def conductor_list(request):
    search = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', '').strip().lower()
    assignment_filter = request.GET.get('assignment', '').strip().lower()

    conductors = User.objects.filter(role=User.CONDUCTOR).select_related('matatu').order_by('username')

    if search:
        search_filter = (
            Q(username__icontains=search)
            | Q(first_name__icontains=search)
            | Q(last_name__icontains=search)
            | Q(phone_number__icontains=search)
            | Q(email__icontains=search)
        )
        if search.isdigit():
            search_filter |= Q(pk=int(search))
        elif search.upper().startswith('CND-'):
            code_suffix = search.upper().replace('CND-', '', 1)
            if code_suffix.isdigit():
                search_filter |= Q(pk=int(code_suffix))
        conductors = conductors.filter(search_filter)

    if status_filter == 'active':
        conductors = conductors.filter(is_active=True)
    elif status_filter == 'inactive':
        conductors = conductors.filter(is_active=False)

    conductor_rows = []
    owner_matatus = {
        matatu.owner_id: matatu
        for matatu in Matatu.objects.filter(owner__role=User.CONDUCTOR).select_related('owner')
    }
    for conductor in conductors:
        matatu = conductor.matatu or owner_matatus.get(conductor.pk)
        conductor_code = f"CND-{conductor.pk:04d}"

        if assignment_filter == 'assigned' and matatu is None:
            continue
        if assignment_filter == 'unassigned' and matatu is not None:
            continue
        if search and search.upper().startswith('CND-'):
            if search.upper() != conductor_code:
                continue

        conductor_rows.append({
            'user': conductor,
            'matatu': matatu,
            'code': conductor_code,
        })

    context = {
        'conductors': conductor_rows,
        'search': search,
        'status_filter': status_filter,
        'assignment_filter': assignment_filter,
        'active_count': User.objects.filter(role=User.CONDUCTOR, is_active=True).count(),
        'inactive_count': User.objects.filter(role=User.CONDUCTOR, is_active=False).count(),
        'assigned_count': User.objects.filter(role=User.CONDUCTOR).filter(
            Q(matatu__isnull=False) | Q(matatus__isnull=False)
        ).distinct().count(),
        'total_count': len(conductor_rows),
    }
    return render(request, "management/conductor_list.html", context)


@login_required
@user_passes_test(is_admin)
def conductor_create(request):
    if request.method == 'POST':
        form = ConductorForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    conductor = form.save()
                    _apply_conductor_assignment(conductor, form.cleaned_data.get('matatu'))
            except IntegrityError:
                messages.error(request, "Could not create the conductor because one of the account values is already in use.")
            else:
                messages.success(request, f"Conductor {conductor.username} created.")
                return redirect('management:conductor-list')
    else:
        form = ConductorForm()

    return render(request, "management/conductor_form.html", {
        'form': form,
        'action': 'Create',
    })


@login_required
@user_passes_test(is_admin)
def conductor_edit(request, pk):
    conductor = get_object_or_404(User, pk=pk, role=User.CONDUCTOR)
    if request.method == 'POST':
        form = ConductorForm(request.POST, instance=conductor)
        if form.is_valid():
            try:
                with transaction.atomic():
                    conductor = form.save()
                    _apply_conductor_assignment(conductor, form.cleaned_data.get('matatu'))
            except IntegrityError:
                messages.error(request, "Could not save the conductor because one of the account values is already in use.")
            else:
                messages.success(request, f"Conductor {conductor.username} updated.")
                return redirect('management:conductor-list')
    else:
        form = ConductorForm(instance=conductor)

    return render(request, "management/conductor_form.html", {
        'form': form,
        'conductor': conductor,
        'action': 'Edit',
    })


@login_required
@user_passes_test(is_admin)
@require_POST
def conductor_status(request, pk):
    conductor = get_object_or_404(User, pk=pk, role=User.CONDUCTOR)
    action = request.POST.get('action')

    if action == 'activate':
        conductor.is_active = True
        conductor.save(update_fields=['is_active'])
        messages.success(request, f"Conductor {conductor.username} is now active.")
    elif action == 'deactivate':
        conductor.is_active = False
        conductor.save(update_fields=['is_active'])
        messages.success(request, f"Conductor {conductor.username} is now inactive.")
    else:
        messages.error(request, "Unknown conductor status action.")

    return redirect('management:conductor-list')
