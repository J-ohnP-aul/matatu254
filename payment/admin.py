from django.contrib import admin

from payment.models import FareRule, Payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    """Read-only reconciliation view of payment records."""

    list_display = (
        "id",
        "status",
        "passenger",
        "trip",
        "origin_stage",
        "destination_stage",
        "amount",
        "phone_number",
        "checkout_request_id",
        "merchant_request_id",
        "mpesa_receipt_number",
        "result_code",
        "result_desc",
        "created_at",
        "updated_at",
    )
    list_filter = ("status", "created_at")
    search_fields = ("checkout_request_id", "merchant_request_id", "mpesa_receipt_number")
    readonly_fields = tuple(field.name for field in Payment._meta.fields)
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(FareRule)
class FareRuleAdmin(admin.ModelAdmin):
    list_display = ("origin_stage", "destination_stage", "amount", "active", "updated_at")
    list_filter = ("active",)
    search_fields = ("origin_stage__name", "destination_stage__name")
