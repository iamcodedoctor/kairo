from django.urls import path

from .views import CurrentUserView, SessionView

app_name = "accounts"


urlpatterns = [
    path(
        "session/",
        SessionView.as_view(),
        name="session",
    ),
    path(
        "me/",
        CurrentUserView.as_view(),
        name="current-user",
    ),
]
