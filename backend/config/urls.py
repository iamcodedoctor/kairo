from django.conf import settings
from django.contrib import admin
from django.urls import include, path

from kairo.accounts.views import SettingsView
from kairo.applications.commitment_api import Commitments
from kairo.applications.views import ApplicationDetail, Applications, Decide
from kairo.core.views import ready
from kairo.mailbox.views import Callback, Connect, MailboxView
from kairo.work.events import mailbox_events
from kairo.work.views import JobDetail, Metrics, TestCommand

urlpatterns = [
    path("api/v1/applications/<uuid:pk>/commitments/", Commitments.as_view()),
    path("api/v1/applications/events/<uuid:pk>/", Decide.as_view()),
    path("api/v1/applications/", Applications.as_view()),
    path("api/v1/applications/<uuid:pk>/", ApplicationDetail.as_view()),
    path("api/v1/mailbox/events/", mailbox_events),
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

if getattr(settings, "SHADOW_OWNER", "") or getattr(settings, "AUTO_WORKERS", False):
    from kairo.mailbox.views import ShadowInbox

    urlpatterns.append(path("api/v1/mailbox/shadow/", ShadowInbox.as_view()))

if getattr(settings, "FOLLOWUP_TEST", False):
    from kairo.mailbox.mailbox_test.views import LiveHistories

    urlpatterns.append(path("api/v1/mailbox/test/history/", LiveHistories.as_view()))

if getattr(settings, "MAIL_TEST_OWNER", ""):
    from kairo.mailbox.mailbox_test.views import MailTest

    urlpatterns.append(path("api/v1/mailbox/test/", MailTest.as_view()))

if getattr(settings, "EVAL_OWNER", ""):
    from kairo.intelligence.evaluation.views import Evaluation, HistoryBoard

    urlpatterns.append(path("api/v1/evaluation/", Evaluation.as_view()))
    urlpatterns.append(path("api/v1/evaluation/history/", HistoryBoard.as_view()))
