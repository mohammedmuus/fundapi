from django.contrib import admin

from .models import Fund, FundNav


@admin.register(Fund)
class FundAdmin(admin.ModelAdmin):
    list_display = ["code", "name", "min_initial_amount", "is_active"]
    list_filter = ["is_active"]
    search_fields = ["code", "name"]


@admin.register(FundNav)
class FundNavAdmin(admin.ModelAdmin):
    list_display = ["fund", "nav_date", "nav_per_unit", "status"]
    list_filter = ["status", "fund"]
    date_hierarchy = "nav_date"

    # Reads from the primary, because bulk delete skips the check in the model.
    def get_queryset(self, request):
        return super().get_queryset(request).using("default")

    # Staff can edit a NAV only until it is published.
    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and not self._is_published(obj)

    # Staff can delete a NAV only until it is published.
    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj) and not self._is_published(obj)

    # Tells whether the saved NAV is published.
    def _is_published(self, obj):
        if obj is None or obj.status != FundNav.Status.PUBLISHED:
            return False
        # A refused form leaves its new status on the object, so the saved row decides.
        saved = FundNav.objects.using("default").filter(pk=obj.pk)
        return saved.filter(status=FundNav.Status.PUBLISHED).exists()
