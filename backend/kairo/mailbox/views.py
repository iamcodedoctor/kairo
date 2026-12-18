import base64
import hashlib
import secrets
import time
from datetime import timedelta
from urllib.parse import urlencode

from cryptography.exceptions import InvalidTag
from django.conf import settings
from django.db.models import Count
from django.shortcuts import redirect
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope
from kairo.work.models import Job, JobStatus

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
            defaults={"created_at": now, "start": now - timedelta(days=days)},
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
    error = serializers.CharField()
    recovering_history = serializers.BooleanField()
    counts = serializers.DictField(child=serializers.IntegerField())
    failures = serializers.IntegerField()
    shadow_enabled = serializers.BooleanField()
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
            failures = Job.objects.filter(
                owner=request.user,
                payload__mailbox=str(box.pk),
                generation=box.generation,
                status=JobStatus.FAILED,
            ).count()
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
                    "failures": failures,
                    "shadow_enabled": interpretation.enabled(request.user),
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
