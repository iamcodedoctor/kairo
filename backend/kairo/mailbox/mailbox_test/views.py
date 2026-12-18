import base64
import hashlib
import re
import secrets
import time
from urllib.parse import urlencode

from django.conf import settings
from django.shortcuts import redirect
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from kairo.accounts.scope import owner_scope

from .. import google
from ..models import Mailbox
from .batch import ERRORS, RECIPIENT, SEND, SIZES, TOTAL, batch, start


def enabled(request):
    return (
        not settings.DEBUG
        and getattr(settings, "MAIL_TEST_OWNER", "") == str(request.user.pk)
        and request.build_absolute_uri("/").rstrip("/") == settings.GOOGLE_ORIGIN
    )


def connected(owner):
    with owner_scope(owner.pk):
        return Mailbox.objects.filter(
            owner=owner, state=Mailbox.State.ACTIVE, identity=google.identity(RECIPIENT)
        ).exists()


def consent(request, sender, previous, size):
    state = "sender-" + secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    query = urlencode(
        {
            "client_id": google.config()["client_id"],
            "response_type": "code",
            "state": state,
            "scope": "openid email " + SEND,
            "login_hint": sender,
            "access_type": "online",
            "prompt": "consent",
            "redirect_uri": google.redirect_uri(),
            "code_challenge": base64.urlsafe_b64encode(
                hashlib.sha256(verifier.encode()).digest()
            )
            .decode()
            .rstrip("="),
            "code_challenge_method": "S256",
        }
    )
    request.session["test_consent"] = {
        "state": state,
        "verifier": verifier,
        "sender": sender,
        "previous": previous,
        "size": size,
        "owner": str(request.user.pk),
        "expires": time.time() + 600,
    }
    return Response({"url": "https://accounts.google.com/o/oauth2/v2/auth?" + query})


def callback(request):
    pending = request.session.pop("test_consent", None)
    target = "/mailbox-test?auth=failed"
    if (
        enabled(request)
        and pending
        and pending["owner"] == str(request.user.pk)
        and pending["expires"] > time.time()
        and request.GET.get("code")
        and secrets.compare_digest(
            pending["state"].encode(), request.GET["state"].encode()
        )
        and connected(request.user)
    ):
        try:
            web = google.config()
            data = google.request(
                "POST",
                google.TOKEN,
                data={
                    "client_id": web["client_id"],
                    "client_secret": web["client_secret"],
                    "grant_type": "authorization_code",
                    "code": request.GET["code"],
                    "code_verifier": pending["verifier"],
                    "redirect_uri": google.redirect_uri(),
                },
            )
            if SEND not in data["scope"].split():
                raise google.ProviderError
            account = google.request(
                "GET",
                "https://openidconnect.googleapis.com/v1/userinfo",
                token=data["access_token"],
            )
            if (
                account["email_verified"] is not True
                or account["email"].casefold() != pending["sender"]
            ):
                raise google.ProviderError
            start(
                pending["sender"],
                data["access_token"],
                time.time() + int(data["expires_in"]),
                previous=pending["previous"],
                size=pending["size"],
            )
            target = "/mailbox-test"
        except ERRORS:
            pass
    response = redirect(target)
    response["Referrer-Policy"] = "no-referrer"
    return response


@extend_schema(exclude=True)
class MailTest(APIView):
    def get(self, request):
        if not enabled(request):
            return Response(status=404)
        with batch() as state:
            return Response(
                {
                    "recipient": RECIPIENT,
                    "acknowledged": state.get("acknowledged", 0),
                    "connected": connected(request.user),
                    "total": len(state["plan"]) if "plan" in state else TOTAL,
                    "batchId": state.get("id"),
                    "archived": state.get("archived", 0),
                    "sizes": SIZES,
                    "sent": state.get("sent", 0),
                    "generated": len(state["samples"]),
                    "sender": state.get("sender", ""),
                    "status": state["status"],
                    "marker": state["samples"][-1]["marker"]
                    if state["status"] == "uncertain"
                    else "",
                },
                headers={"Cache-Control": "no-store"},
            )

    def post(self, request):
        if not enabled(request):
            return Response(status=404)
        action = request.data.get("action")
        if action != "pause" and not connected(request.user):
            return Response(status=409)
        with batch() as state:
            status = state["status"]
            if action == "authorize" and status in ("idle", "reauthorize", "complete"):
                if request.data.get("batchId") != state.get("id"):
                    return Response(status=409)
                size = request.data.get("size", TOTAL)
                if status == "reauthorize":
                    size = len(state["plan"])
                if type(size) is not int or size not in SIZES:
                    return Response(status=400)
                sender = str(request.data.get("sender", "")).strip().lower()
                if (
                    not re.fullmatch(r"[a-z0-9]+(?:\.[a-z0-9]+)*@gmail\.com", sender)
                    or sender.replace(".", "") == RECIPIENT.replace(".", "")
                    or (status == "reauthorize" and state["sender"] != sender)
                ):
                    return Response(status=400)
                try:
                    return consent(request, sender, state.get("id"), size)
                except ERRORS:
                    return Response(status=503)
            if action == "pause" and status in ("running", "sending"):
                if status == "sending":
                    state["pause"] = True
                else:
                    state["status"] = "paused"
            elif action == "resume" and status in ("paused", "generation_failed"):
                state["status"] = "running"
            elif (
                status == "uncertain"
                and action in ("delivered", "retry")
                and request.data.get("marker") == state["samples"][-1]["marker"]
            ):
                if action == "delivered":
                    state["samples"][-1]["manually_confirmed"] = True
                    state["sent"] += 1
                state.pop("pause", None)
                state["status"] = "paused"
                if state["sent"] == len(state["plan"]):
                    state["status"] = "complete"
                    state.pop("grant", None)
            else:
                return Response(status=409)
        return Response(status=204)
