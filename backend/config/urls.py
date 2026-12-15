from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path('admin/', admin.site.urls),
    path("api/v1/", include("kairo.core.urls")),
    path("api/v1/", include("kairo.accounts.urls")),
]
