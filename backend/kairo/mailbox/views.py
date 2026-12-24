import base64
import hashlib
import secrets
import time
from datetime import timedelta
from urllib.parse import urlencode

from cryptography.exceptions import InvalidTag
from django.conf import settings
from django.db.models import Count, Min, Q
from django.shortcuts import redirect
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope
from kairo.work.models import Job, JobQueue, JobStatus

from . import google, interpretation
from .models import Communication, Credential, Mailbox, SyncRun
from .providers import Revoked, Throttled
from .scheduling import schedule
from .sync import invalidate, queue_source

State = Mailbox.State
ERRORS = (
    OSError,
    ValueError,
    KeyError,
    TypeError,
    InvalidTag,
    google.ProviderError,
    Revoked,
    Throttled,
)


class ConnectInputSerializer(serializers.Serializer):
    days = serializers.IntegerField(min_value=1, max_value=90, default=30)


class LinkSerializer(serializers.Serializer):
    url = serializers.URLField()


class Connect(APIView):
    @extend_schema(request=ConnectInputSerializer, responses=LinkSerializer)
    def post(self, request):
        if settings.DEBUG:
            return Response({"code": "disable_debug"}, status=503)
        fields = ConnectInputSerializer(data=request.data)
        fields.is_valid(raise_exception=True)
        try:
            client = google.config()
        except ERRORS:
            return Response({"code": "google_configuration"}, status=503)
        if request.build_absolute_uri("/").rstrip("/") != settings.GOOGLE_ORIGIN:
            return Response({"code": "wrong_origin"}, status=409)
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        request.session["gmail_consent"] = {
            "state": state,
            "verifier": verifier,
            "user": str(request.user.pk),
            "expires": time.time() + 600,
            "days": fields.validated_data["days"],
        }
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        query = urlencode(
            {
                "client_id": client["client_id"],
                "response_type": "code",
                "state": state,
                "scope": google.SCOPE,
                "access_type": "offline",
                "prompt": "select_account consent",
                "redirect_uri": google.redirect_uri(),
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            }
        )
        return Response(
            {"url": "https://accounts.google.com/o/oauth2/v2/auth?" + query}
        )


def save_connection(owner, identity, days, data):
    with owner_scope(owner.pk):
        User.objects.select_for_update().get(pk=owner.pk, is_active=True)
        if (
            Mailbox.objects.filter(owner=owner)
            .exclude(state=State.DISCONNECTED)
            .exclude(identity=identity)
            .exists()
        ):
            raise google.ProviderError
        now = timezone.now()
        box, created = Mailbox.objects.get_or_create(
            owner=owner,
            identity=identity,
            defaults={
                "created_at": now,
                "start": now - timedelta(days=days),
                "tracking_since": now if interpretation.automatic() else None,
            },
        )
        if not created:
            invalidate(box, State.DISCONNECTED)
        Credential.objects.update_or_create(
            mailbox=box,
            defaults={
                "owner": owner,
                "ciphertext": google.seal(box, data),
                "refreshing_until": None,
            },
        )
        resume(owner, box)


def resume(owner, box):
    box.state = State.ACTIVE
    box.save()
    for source in Communication.objects.filter(
        owner=owner, mailbox=box, state=Communication.State.PENDING
    ):
        queue_source(owner, box, source)
    interpretation.resume_deferred(owner, box)
    schedule(owner=owner, force=True)


class Callback(APIView):
    @extend_schema(exclude=True)
    def get(self, request):
        if request.GET.get("state", "").startswith("sender-") and getattr(
            settings, "MAIL_TEST_OWNER", ""
        ):
            from .mailbox_test.views import callback

            return callback(request)
        consent = request.session.pop("gmail_consent", None)
        result = "failed"
        if (
            not settings.DEBUG
            and consent
            and consent["user"] == str(request.user.pk)
            and consent["expires"] > time.time()
            and secrets.compare_digest(
                consent["state"].encode(), request.GET.get("state", "").encode()
            )
            and request.GET.get("code")
            and request.build_absolute_uri(request.path) == google.redirect_uri()
        ):
            try:
                data = google.tokens(
                    grant_type="authorization_code",
                    code=request.GET["code"],
                    code_verifier=consent["verifier"],
                    redirect_uri=google.redirect_uri(),
                )
                if not data["refresh"]:
                    raise google.ProviderError
                email = google.request(
                    "GET", google.API + "profile", token=data["access"]
                )["emailAddress"]
                if not email:
                    raise google.ProviderError
                save_connection(
                    request.user, google.identity(email), consent["days"], data
                )
                result = "connected"
            except ERRORS:
                result = "failed"
        response = redirect("/settings?gmail=" + result)
        response["Referrer-Policy"] = "no-referrer"
        return response


class StatusSerializer(serializers.Serializer):
    state = serializers.CharField()
    automation_paused = serializers.BooleanField()
    last_success = serializers.DateTimeField(allow_null=True)
    start = serializers.DateTimeField()
    watch_expires = serializers.DateTimeField(allow_null=True)
    stage = serializers.CharField()
    sync_activity = serializers.ChoiceField(
        choices=["idle", "queued", "running", "delayed"]
    )
    error = serializers.CharField()
    recovering_history = serializers.BooleanField()
    counts = serializers.DictField(child=serializers.IntegerField())
    failures = serializers.IntegerField()
    auto_workers = serializers.BooleanField()
    shadow_enabled = serializers.BooleanField()
    tracking = serializers.BooleanField()
    applications = serializers.IntegerField()
    review = serializers.IntegerField()
    linking = serializers.IntegerField()
    analyzing = serializers.IntegerField()
    parsing = serializers.IntegerField()
    discovering = serializers.BooleanField()
    shadow_counts = serializers.DictField(child=serializers.IntegerField())


class ControlSerializer(serializers.Serializer):
    action = serializers.ChoiceField(
        choices=[
            "sync",
            "pause",
            "resume",
            "disconnect",
            "pause_automation",
            "resume_automation",
        ]
    )


def revoke(data):
    try:
        google.request("POST", google.API + "stop", token=data["access"])
    except ERRORS:
        pass
    try:
        google.request("POST", google.REVOKE, data={"token": data["refresh"]})
        return True
    except ERRORS:
        return False


class MailboxView(APIView):
    @extend_schema(responses={200: StatusSerializer, 204: None})
    def get(self, request):
        with owner_scope(request.user.pk):
            box = (
                Mailbox.objects.filter(
                    owner=request.user, identity__startswith="google:"
                )
                .exclude(state=State.DISCONNECTED)
                .first()
            )
            if box is None:
                return Response(status=204)
            run = SyncRun.objects.filter(mailbox=box).order_by("-end").first()
            counts = dict(
                Communication.objects.filter(mailbox=box)
                .values_list("state")
                .annotate(total=Count("id"))
            )
            shadow_counts = dict(
                Communication.objects.filter(
                    mailbox=box, state=Communication.State.READY, shadow__state="done"
                )
                .values_list("shadow__label")
                .annotate(total=Count("id"))
            )
            jobs = Job.objects.filter(
                owner=request.user,
                payload__mailbox=str(box.pk),
                generation=box.generation,
            )
            from kairo.applications.models import MailEvent

            results = MailEvent.objects.filter(
                owner=request.user, source__mailbox=box, dismissed=False
            ).aggregate(
                applications=Count("application", distinct=True),
                linking=Count(
                    "source", filter=Q(application__isnull=False), distinct=True
                ),
                review=Count("id", filter=Q(application__isnull=True)),
            )
            running = dict(
                jobs.filter(status=JobStatus.RUNNING)
                .values_list("job_type")
                .annotate(n=Count("id"))
            )
            sync = jobs.filter(
                queue=JobQueue.SYNC, status__in=[JobStatus.PENDING, JobStatus.RUNNING]
            ).aggregate(
                running=Count("id", filter=Q(status=JobStatus.RUNNING)),
                oldest=Min("available_at", filter=Q(status=JobStatus.PENDING)),
            )
            activity = "idle"
            if sync["running"]:
                activity = "running"
            elif sync["oldest"]:
                activity = (
                    "delayed"
                    if timezone.now() - sync["oldest"] > timedelta(seconds=45)
                    else "queued"
                )
            return Response(
                {
                    "state": box.state,
                    "automation_paused": box.automation_paused,
                    "last_success": box.last_success,
                    "start": box.start,
                    "watch_expires": box.watch_expires,
                    "stage": "queued"
                    if box.dirty != box.synced and (not run or run.stage == "done")
                    else run.stage
                    if run
                    else "queued",
                    "error": run.error if run else "",
                    "recovering_history": bool(box.last_success and not box.cursor),
                    "counts": counts,
                    "failures": jobs.filter(status=JobStatus.FAILED).count(),
                    "sync_activity": activity,
                    **results,
                    "tracking": box.tracking_since is not None,
                    "discovering": bool(running.get("mailbox.sync")),
                    "parsing": running.get("mailbox.fetch", 0),
                    "analyzing": running.get("mailbox.interpret", 0),
                    "auto_workers": getattr(settings, "AUTO_WORKERS", False),
                    "shadow_enabled": interpretation.available(request.user),
                    "shadow_counts": shadow_counts,
                }
            )

    @extend_schema(request=ControlSerializer, responses={204: None})
    def post(self, request):
        fields = ControlSerializer(data=request.data)
        fields.is_valid(raise_exception=True)
        action = fields.validated_data["action"]
        owner = request.user
        with owner_scope(owner.pk):
            User.objects.select_for_update().get(pk=owner.pk, is_active=True)
            box = (
                Mailbox.objects.select_for_update()
                .filter(owner=owner, identity__startswith="google:")
                .exclude(state=State.DISCONNECTED)
                .first()
            )
            if not box:
                return Response(status=404)
            if action == "disconnect":
                row = Credential.objects.get(mailbox=box)
                try:
                    data = google.unseal(box, row)
                except ERRORS:
                    data = None
                invalidate(box, State.DISCONNECTED)
                row.delete()
                request.session.pop("gmail_consent", None)
            elif action == "pause" and box.state == State.ACTIVE:
                invalidate(box, State.PAUSED)
            elif action == "resume" and box.state == State.PAUSED:
                resume(owner, box)
            elif action == "sync" and box.state == State.ACTIVE:
                schedule(owner=owner, force=True)
            elif action in ("pause_automation", "resume_automation"):
                box.automation_paused = action == "pause_automation"
                box.save(update_fields=["automation_paused"])
                if box.automation_paused:
                    interpretation.defer(box)
                elif box.state == State.ACTIVE:
                    interpretation.resume_deferred(owner, box)
            else:
                return Response({"code": "invalid_state"}, status=409)
        if action == "disconnect" and (not data or not revoke(data)):
            return Response({"code": "revoke_manually"}, status=202)
        return Response(status=204)


@extend_schema(exclude=True)
class ShadowInbox(APIView):
    def get(self, request):
        from kairo.applications.models import MailEvent

        from .shadow_links import applications

        owner = request.user
        if not interpretation.available(owner):
            return Response(status=404)
        with owner_scope(owner.pk):
            box = Mailbox.objects.filter(
                owner=owner, identity__startswith="google:", state=State.ACTIVE
            ).first()
            if not box:
                return Response(status=409)
            ready = Communication.objects.filter(
                owner=owner, mailbox=box, state="ready"
            )
            recent = list(
                ready.filter(shadow__state="done").order_by("-received_at", "-pk")[:100]
            )
            labels = {
                "job/" + str(r.pk): r.company + " · " + r.role
                for r in applications(owner)
            }
            labels.update(
                {
                    "mail/" + str(r.pk): "Email · "
                    + r.received_at.strftime("%b %d, %H:%M UTC")
                    + " · "
                    + r.shadow["label"]
                    for r in recent
                }
            )
            events = {
                e.source_id: e
                for e in MailEvent.objects.filter(
                    owner=owner, source__mailbox=box, source__in=recent
                ).select_related("application")
            }
            rows = []
            for r in recent:
                event = events.get(r.pk)
                link = r.shadow.get("link", {})
                rows.append(
                    {
                        "at": r.received_at,
                        "tracking": (
                            "Dismissed"
                            if event.dismissed
                            else "Recorded"
                            if event.application_id
                            else "Review"
                        )
                        if event
                        else r.shadow.get("tracking"),
                        "detail": (event.reason or event.stage) if event else "",
                        "classifier": r.shadow.get("method")
                        or r.shadow.get("model", ""),
                        "validation": r.shadow.get("reason", ""),
                        "primary": r.shadow.get("primary_label", ""),
                        "unsupported": r.shadow.get("unsupported_fields", []),
                        "second": r.shadow.get("second_label", ""),
                        "fallback_failed": r.shadow.get("fallback_unavailable", False),
                        "card": str(event.application_id)
                        if event and event.application_id
                        else None,
                        "id": str(r.pk),
                        "gmail": r.message_id,
                        "label": r.shadow["label"],
                        "reason": link.get(
                            "reason", r.shadow.get("reason", "Classification only")
                        ),
                        "target": labels.get(link.get("target")),
                        "candidates": link.get("candidates", 0),
                        "model": link.get("model_used", False),
                    }
                )
            return Response(
                {
                    "rows": rows,
                    "automatic": interpretation.automatic(),
                    "completed": ready.filter(shadow__state="done").count(),
                    "total": ready.count(),
                    "paused": box.automation_paused,
                    "tracking": box.tracking_since is not None,
                    "eligible": interpretation.trackable(ready).count(),
                    "pending": ready.filter(shadow__state="pending").count(),
                    "deferred": ready.filter(shadow__state="deferred").count(),
                    "unprocessed": ready.filter(shadow__isnull=True).count(),
                },
                headers={"Cache-Control": "no-store"},
            )

    def post(self, request):
        owner = request.user
        if not interpretation.available(owner):
            return Response(status=404)
        if isinstance(request.data, dict) and request.data.get("action") in (
            "earlier",
            "recheck",
        ):
            from .review import investigate
            from .sync import Inactive

            field = serializers.UUIDField()
            try:
                event_id = field.run_validation(request.data.get("event"))
                result = investigate(owner, event_id, request.data["action"])
            except Inactive:
                return Response(status=409)
            except ERRORS:
                return Response(status=503)
            return Response(result, headers={"Cache-Control": "no-store"})
        actions = (
            "scan",
            "enable_tracking",
            "resume_tracking",
            "disable_tracking",
            "track_previous",
        )
        if not any(request.data == {"action": a} for a in actions):
            return Response(status=400)
        with owner_scope(owner.pk):
            User.objects.select_for_update().get(pk=owner.pk, is_active=True)
            box = (
                Mailbox.objects.select_for_update()
                .filter(
                    owner=owner,
                    identity__startswith="google:",
                    state=State.ACTIVE,
                )
                .first()
            )
            if not box:
                return Response(status=409)
            action = request.data["action"]
            if action == "resume_tracking":
                if not box.automation_paused:
                    return Response(status=409)
                box.automation_paused = False
                box.tracking_since = box.tracking_since or timezone.now()
                box.save(update_fields=["tracking_since", "automation_paused"])
                interpretation.resume_deferred(owner, box)
                return Response({"tracking": True})
            if action in {"enable_tracking", "disable_tracking"}:
                if action == "enable_tracking":
                    if box.automation_paused:
                        return Response(status=409)
                    box.tracking_since = box.tracking_since or timezone.now()
                else:
                    box.tracking_since = None
                box.save(update_fields=["tracking_since"])
                return Response({"tracking": bool(box.tracking_since)})
            if box.automation_paused:
                return Response(status=409)
            ready = Communication.objects.filter(
                owner=owner, mailbox=box, state="ready"
            )
            if action == "track_previous":
                if not box.tracking_since:
                    return Response(status=409)
                ready = interpretation.trackable(ready)
            else:
                ready = ready.filter(shadow__isnull=True)
            rows = list(ready.order_by("-received_at", "-pk")[:25])
            for row in reversed(rows):
                interpretation.queue(
                    owner,
                    box,
                    row,
                    requested=True,
                    include_earlier=action == "track_previous",
                )
        return Response({"queued": len(rows)}, status=202)
