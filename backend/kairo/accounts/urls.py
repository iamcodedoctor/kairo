from django.urls import path

from .views import CurrentUserView, SessionView, SignupView

app_name = "accounts"


urlpatterns = [
    path("signup/", SignupView.as_view(), name="signup"),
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
