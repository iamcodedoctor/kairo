from django.contrib import admin
from django.urls import include, path

from kairo.accounts.views import SettingsView
from kairo.core.views import ready
from kairo.mailbox.views import Callback, Connect, MailboxView
from kairo.work.views import JobDetail, Metrics, TestCommand

urlpatterns = [
    path("api/v1/mailbox/", MailboxView.as_view()),
    path("api/v1/mailbox/connect/", Connect.as_view()),
    path("api/v1/mailbox/callback/", Callback.as_view()),
    path("api/v1/ready/", ready),
    path("api/v1/settings/", SettingsView.as_view()),
    path("api/v1/jobs/test/", TestCommand.as_view()),
    path("api/v1/jobs/<uuid:job_id>/", JobDetail.as_view()),
    path("api/v1/metrics/", Metrics.as_view()),
    path("admin/", admin.site.urls),
    path("api/v1/", include("kairo.core.urls")),
    path("api/v1/", include("kairo.accounts.urls")),
]
