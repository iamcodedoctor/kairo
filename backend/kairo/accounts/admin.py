from django.contrib import admin
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User


# Register your models here.

class CustomUserAdmin(UserAdmin):
    list_display = (
        "username",
        "email",
        "is_staff",
        "is_active",
        "date_joined"
    )

    search_fields = (
        "username",
        "email",
        "first_name",
        "last_name"
    )

    ordering = ("username")