"""Server-side boarding-stage derivation and directed fare lookup."""

from core.geo import haversine_distance_m
from payment.models import FareRule
from r_outes.routes_services import along_track_position

MAX_OFF_CORRIDOR_M = 100.0
STAGE_TOLERANCE_M = 25.0


def derive_origin_stage(trip):
    """Return the last route stage the vehicle has passed, or None if unsafe.

    Requires fresh GPS, an on-corridor projection (perp <= 100 m), and a
    stage whose cumulative along-track distance is within 25 m of the fix.
    Never snaps to the nearest stage regardless of distance.
    """
    if (
        trip.current_latitude is None
        or trip.current_longitude is None
        or trip.is_stale
    ):
        return None

    stages = list(trip.route.stages.order_by("sequence_order"))
    if not stages:
        return None

    along, _total, perp = along_track_position(
        float(trip.current_latitude), float(trip.current_longitude), stages
    )
    if perp > MAX_OFF_CORRIDOR_M:
        return None

    cumulative = [0.0]
    for a, b in zip(stages, stages[1:]):
        cumulative.append(cumulative[-1] + haversine_distance_m(
            float(a.latitude), float(a.longitude),
            float(b.latitude), float(b.longitude),
        ))

    current = None
    for index, distance in enumerate(cumulative):
        if distance > along + STAGE_TOLERANCE_M:
            break
        current = stages[index]
    return current


def resolve_fare_rule(trip, destination_stage):
    """Resolve the active exact directed FareRule for this trip and destination."""
    if destination_stage is None or destination_stage.route_id != trip.route_id:
        return None
    origin = derive_origin_stage(trip)
    if origin is None or destination_stage.sequence_order <= origin.sequence_order:
        return None
    return FareRule.objects.filter(
        origin_stage=origin,
        destination_stage=destination_stage,
        active=True,
    ).first()
