from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse

from fleet.models import QRCode
from trips.models import ActiveTrip
from r_outes.models import Stage
from journeys.models import JourneySession
from notifications.models import Notification
from journeys.services import (
    create_journey_session,
    get_active_journey,
    update_journey_status,
    calculate_remaining,
    end_journey as end_journey_service,
)
from payment.fares import resolve_fare_rule
from payment.services import ActivePaymentError, create_draft_payment, get_blocking_payment


@login_required(login_url="accounts:register")
def scan_qr(request):
    """Render the camera scanner page.

    Passengers with an active journey can still scan — the page shows a
    banner with their journey, and picking a stage on another matatu
    closes the old journey (see select_destination).
    """
    active_journey = get_active_journey(request.user)
    active_matatu_ids = ActiveTrip.objects.filter(
        status=ActiveTrip.Status.ACTIVE,
    ).values_list("matatu_id", flat=True)
    active_matatu_codes = QRCode.objects.filter(
        status=QRCode.Status.ACTIVE,
        matatu_id__in=active_matatu_ids,
    ).select_related("matatu").order_by("matatu__registration_number")
    return render(request, "journeys/scan.html", {
        "active_journey": active_journey,
        "active_matatu_codes": active_matatu_codes,
    })


@login_required(login_url="accounts:register")
def scan_result(request):
    """Process scanned QR code_value"""
    if request.method != "POST":
        return redirect("journeys:scan-qr")

    code_value = request.POST.get("code_value", "").strip()
    if not code_value:
        messages.error(request, "No QR code data received")
        return redirect("journeys:scan-qr")

    qr = QRCode.objects.filter(
        code_value=code_value,
        status=QRCode.Status.ACTIVE,
    ).first()
    if not qr:
        messages.error(request, "QR code not found or inactive. Please check it and try again.")
        return redirect("journeys:scan-qr")

    matatu = qr.matatu
    trip = ActiveTrip.objects.filter(
        matatu=matatu,
        status=ActiveTrip.Status.ACTIVE
    ).first()

    if not trip:
        messages.error(request, "This matatu has no active trip right now")
        return redirect("journeys:scan-qr")

    return redirect("journeys:trip-stages", trip_id=trip.id)


def trip_stages(request, trip_id):
    trip = get_object_or_404(ActiveTrip, pk=trip_id, status=ActiveTrip.Status.ACTIVE)
    stages = trip.route.stages.order_by("sequence_order")
    return render(request, "journeys/stages.html", {"trip": trip, "stages": stages})


@login_required
def select_destination(request, trip_id):
    trip = get_object_or_404(ActiveTrip, pk=trip_id, status=ActiveTrip.Status.ACTIVE)

    if request.method == "POST":
        stage_id = request.POST.get("destination_stage_id")
        stage = get_object_or_404(Stage, pk=stage_id, route=trip.route)

        # Fare and origin are resolved strictly server-side before a draft exists.
        fare_rule = resolve_fare_rule(trip, stage)
        if fare_rule is None:
            messages.error(
                request,
                "Origin or fare unavailable. Ask the crew to confirm the vehicle "
                "location and fare configuration.",
            )
            return redirect("journeys:trip-stages", trip_id=trip.pk)

        if get_blocking_payment(request.user):
            messages.error(
                request,
                "You already have a payment in progress. Finish or wait for it "
                "before starting another.",
            )
            return redirect("journeys:trip-stages", trip_id=trip.pk)

        try:
            payment = create_draft_payment(request.user, trip, stage, fare_rule)
        except ActivePaymentError:
            messages.error(request, "You already have a payment in progress.")
            return redirect("journeys:trip-stages", trip_id=trip.pk)
        return redirect("payment:payment-start", payment_id=payment.pk)

    stages = trip.route.stages.order_by("sequence_order")
    return render(request, "journeys/stages.html", {"trip": trip, "stages": stages})


@login_required
def journey_detail(request, journey_id):
    journey = get_object_or_404(JourneySession, pk=journey_id, passenger=request.user)
    
    # Update status based on vehicle position
    journey = update_journey_status(journey)
    
    trip = journey.trip
    route_stages = list(trip.route.stages.order_by("sequence_order"))
    tracking = _get_tracking_snapshot(journey, route_stages)
    passenger_stages = [
        stage for stage in route_stages
        if stage.sequence_order <= journey.destination_stage.sequence_order
    ]
    progress_percent = _get_progress_percent(passenger_stages, tracking["current_stage"])
    latest_notification = _latest_journey_notification(journey)
    
    return render(request, "journeys/tracking.html", {
        "journey": journey,
        "trip": trip,
        "current_stage": tracking["current_stage"],
        "next_stage": tracking["next_stage"],
        "destination": journey.destination_stage,
        "remaining": tracking["remaining"],
        "route_stages": passenger_stages,
        "progress_percent": progress_percent,
        "latest_notification": latest_notification,
        "gps_stale": trip.is_stale,
        "gps_age_seconds": trip.gps_age_seconds,
        "location_transport": getattr(settings, "LOCATION_TRANSPORT", "polling"),
        "webpush_public_key": getattr(settings, "WEBPUSH_VAPID_PUBLIC_KEY", ""),
    })


@login_required
def journey_tracking_data(request, journey_id):
    """Return the latest journey distance and ETA for the tracking page."""
    journey = get_object_or_404(JourneySession, pk=journey_id, passenger=request.user)
    journey = update_journey_status(journey)
    route_stages = list(journey.trip.route.stages.order_by("sequence_order"))
    tracking = _get_tracking_snapshot(journey, route_stages)
    remaining = tracking["remaining"]
    latest_notification = _latest_journey_notification(journey)

    return JsonResponse({
        "status": journey.get_status_display(),
        "current_stage": tracking["current_stage"].name if tracking["current_stage"] else None,
        "completed_stage_ids": journey.completed_stage_ids,
        "current_stage_index": journey.current_stage_index,
        "current_stage_order": tracking["current_stage"].sequence_order if tracking["current_stage"] else None,
        "progress_percent": tracking["progress_percent"],
        "next_stage": tracking["next_stage"].name if tracking["next_stage"] else None,
        "next_stage_order": tracking["next_stage"].sequence_order if tracking["next_stage"] else None,
        "at_destination": bool(
            tracking["current_stage"]
            and tracking["current_stage"].id == journey.destination_stage_id
        ),
        "distance_m": remaining.distance_m if remaining else None,
        "distance_km": remaining.distance_km if remaining else None,
        "duration_s": remaining.duration_s if remaining else None,
        "duration_minutes": remaining.duration_minutes if remaining else None,
        "gps_stale": journey.trip.is_stale,
        "gps_age_seconds": journey.trip.gps_age_seconds,
        "vehicle_latitude": float(journey.trip.current_latitude) if journey.trip.current_latitude is not None else None,
        "vehicle_longitude": float(journey.trip.current_longitude) if journey.trip.current_longitude is not None else None,
        "last_ping_at": journey.trip.last_ping_at.isoformat() if journey.trip.last_ping_at else None,
        "latest_notification": {
            "id": latest_notification.pk,
            "message": latest_notification.message,
        } if latest_notification else None,
    })


def _get_tracking_snapshot(journey, route_stages):
    """Build tracking values from the journey's persisted, monotonic stage
    state — passed stages stay completed while in transit between stages
    (update_journey_status has already advanced the state)."""
    trip = journey.trip
    destination = journey.destination_stage
    stages_to_destination = [
        stage for stage in route_stages
        if stage.sequence_order <= destination.sequence_order
    ]
    if journey.completed_stage_ids:
        index = min(journey.current_stage_index, max(len(stages_to_destination) - 1, 0))
        current_stage = stages_to_destination[index] if stages_to_destination else None
        next_stage = (
            stages_to_destination[index + 1]
            if stages_to_destination and index + 1 < len(stages_to_destination)
            else None
        )
    else:
        # Not started: first stage is the upcoming one.
        current_stage = None
        next_stage = stages_to_destination[0] if stages_to_destination else None

    vehicle_pos = None
    if trip.current_latitude is not None and trip.current_longitude is not None:
        vehicle_pos = (float(trip.current_latitude), float(trip.current_longitude))

    remaining = calculate_remaining(vehicle_pos, next_stage, destination) if vehicle_pos and next_stage else None
    return {
        "current_stage": current_stage,
        "next_stage": next_stage,
        "remaining": remaining,
        "progress_percent": _get_progress_percent(stages_to_destination, current_stage),
    }


def _get_progress_percent(stages, current_stage):
    """Estimate journey progress by completed route stages, clamped to 0–100."""
    if not stages or not current_stage:
        return 0
    if len(stages) == 1:
        return 100

    stage_positions = {stage.id: index for index, stage in enumerate(stages)}
    current_index = stage_positions.get(current_stage.id, 0)
    return round(current_index / (len(stages) - 1) * 100)


def _latest_journey_notification(journey):
    return Notification.objects.filter(
        recipient_type=Notification.RecipientType.PASSENGER,
        recipient_id=journey.passenger_id,
        journey=journey,
    ).order_by("-timestamp", "-pk").first()


@login_required
def end_journey(request, journey_id):
    journey = get_object_or_404(JourneySession, pk=journey_id, passenger=request.user)
    
    if request.method == "POST":
        end_journey_service(journey)
        return redirect("core:dashboard")
    
    return render(request, "journeys/confirm_end.html", {"journey": journey})


@login_required
def journey_route_data(request, journey_id):
    """Return route polyline and stage data for the map."""
    journey = get_object_or_404(JourneySession, pk=journey_id, passenger=request.user)
    trip = journey.trip
    
    # Get stages up to destination
    stages = list(trip.route.stages.filter(
        sequence_order__lte=journey.destination_stage.sequence_order
    ).order_by("sequence_order").values(
        'id', 'name', 'latitude', 'longitude', 'sequence_order'
    ))
    
    # Get route polyline from OSRM
    from r_outes.routes_services import get_route_polyline
    try:
        origin = (float(trip.route.stages.first().longitude), float(trip.route.stages.first().latitude))
        destination = (float(journey.destination_stage.longitude), float(journey.destination_stage.latitude))
        polyline = get_route_polyline(origin, destination)
    except Exception:
        polyline = None
    
    return JsonResponse({
        "polyline": polyline,
        "stages": list(stages),
        "destinationStage": {
            "id": journey.destination_stage.id,
            "name": journey.destination_stage.name,
            "latitude": float(journey.destination_stage.latitude),
            "longitude": float(journey.destination_stage.longitude),
            "sequenceOrder": journey.destination_stage.sequence_order,
        } if journey.destination_stage else None
    })


@login_required
def history(request):
    journeys = JourneySession.objects.filter(
        passenger=request.user,
        status=JourneySession.Status.ENDED
    ).order_by("-end_time")
    return render(request, "journeys/history.html", {"journeys": journeys})
