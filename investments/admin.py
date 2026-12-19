from django.contrib import admin

from .models import Holding, Subscription


@admin.register(Holding)
class HoldingAdmin(admin.ModelAdmin):
    list_display = ["client", "fund", "units", "updated_at"]
    list_filter = ["fund"]
    readonly_fields = ["client", "fund", "units", "updated_at"]


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ["id", "client", "fund", "amount", "status", "units", "created_at"]
    list_filter = ["status", "fund"]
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
    ]
