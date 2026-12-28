from django.contrib import admin

from .models import Holding, Subscription


@admin.register(Holding)
class HoldingAdmin(admin.ModelAdmin):
    list_display = ["client", "fund", "units", "updated_at"]
    list_filter = ["fund"]
    readonly_fields = ["client", "fund", "units", "updated_at"]

    # Units change only through pricing, so nobody edits or deletes a holding here.
    # Even with every field read only, Save writes the old units back over a pricing run.
    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "client",
        "fund",
        "amount",
        "status",
        "units",
        "risk_flagged",
        "created_at",
    ]
    list_filter = ["status", "fund", "risk_flagged"]
    readonly_fields = [
        "client",
        "fund",
        "amount",
        "idempotency_key",
        "status",
        "nav",
        "units",
        "created_at",
        "settled_at",
        "risk_score",
        "risk_flagged",
        "risk_model_version",
    ]

    # Subscriptions are money records: created only through the API (with an
    # idempotency key) and never deleted. The admin is for looking and reviewing.
    # Save is off too: it could put a subscription back to pending while pricing settles it.
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
