from django.contrib import admin
from .models import Ground, Sport, Venue


class GroundInline(admin.TabularInline):
    model = Ground
    extra = 1


@admin.register(Sport)
class SportAdmin(admin.ModelAdmin):
    list_display = ("name", "category")
    list_filter = ("category",)


@admin.register(Venue)
class VenueAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "owner", "is_active")
    list_filter = ("is_active", "city")
    search_fields = ("name", "city", "address")
    inlines = [GroundInline]


@admin.register(Ground)
class GroundAdmin(admin.ModelAdmin):
    list_display = ("name", "venue", "sport", "price_per_hour", "is_active")
    list_filter = ("is_active", "sport__category", "sport")
    list_select_related = ("venue", "sport")