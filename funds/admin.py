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
