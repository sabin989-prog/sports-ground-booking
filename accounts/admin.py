from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("Extra", {"fields": ("role", "phone", "email_verified")}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("Extra", {"fields": ("email", "role", "phone")}),)
    list_display = ("username", "email", "role", "email_verified", "is_staff")
    list_filter = UserAdmin.list_filter + ("role", "email_verified")