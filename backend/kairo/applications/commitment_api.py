"""Owner-only manual revisions, with the same projection for preview and save."""

from decimal import Decimal
from uuid import uuid4

from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from kairo.accounts.models import Preferences, User
from kairo.accounts.scope import owner_scope

from .commitments import append, eligible, projection, reconcile
from .models import Application
from .schedules import safe_link

STATES = {
    "appointment": ("Tentative", "Confirmed", "Canceled", "Completed"),
    "task": ("Outstanding", "Completed", "Dismissed", "Canceled"),
    "terms": (
        "Expectation",
        "Budget",
        "Offer",
        "Counteroffer",
        "Agreed terms",
        "Accepted",
    ),
}


class DetailData(serializers.Serializer):
    kind = serializers.ChoiceField(choices=tuple(STATES))
    title = serializers.CharField(max_length=500)
    status = serializers.CharField(max_length=40)
    start = serializers.CharField(max_length=64, required=False, allow_blank=True)
    end = serializers.CharField(max_length=64, required=False, allow_blank=True)
    zone = serializers.CharField(max_length=80, required=False, allow_blank=True)
    end_zone = serializers.CharField(max_length=80, required=False, allow_blank=True)
    alternatives = serializers.ListField(
        child=serializers.CharField(max_length=120), max_length=6, required=False
    )
    link = serializers.CharField(max_length=500, required=False, allow_blank=True)
    location = serializers.CharField(max_length=500, required=False, allow_blank=True)
    format = serializers.CharField(max_length=100, required=False, allow_blank=True)
    round = serializers.CharField(max_length=100, required=False, allow_blank=True)
    requester = serializers.CharField(max_length=160, required=False, allow_blank=True)
    continuing = serializers.BooleanField(required=False)
    component = serializers.CharField(max_length=100, required=False, allow_blank=True)
    currency = serializers.RegexField(r"^[A-Z]{3}$", required=False, allow_blank=True)
    low = serializers.RegexField(
        r"^\d{1,15}(?:\.\d{1,2})?$", required=False, allow_blank=True
    )
    high = serializers.RegexField(
        r"^\d{1,15}(?:\.\d{1,2})?$", required=False, allow_blank=True
    )
    period = serializers.CharField(max_length=60, required=False, allow_blank=True)
    conditions = serializers.CharField(max_length=500, required=False, allow_blank=True)
    wording = serializers.CharField(required=False, read_only=True)

    def validate(self, attrs):
        kind = attrs["kind"]
        if attrs["status"] not in STATES[kind]:
            raise serializers.ValidationError("Unsupported status.")
        if attrs.get("link") and not safe_link(attrs["link"]):
            raise serializers.ValidationError("Only HTTPS meeting links are supported.")
        if attrs.get("high") and (
            not attrs.get("low") or Decimal(attrs["low"]) > Decimal(attrs["high"])
        ):
            raise serializers.ValidationError("Check the compensation range.")
        if attrs.get("continuing") and kind != "task":
            raise serializers.ValidationError("Only a task may continue after closure.")
        if attrs.get("alternatives") and attrs["status"] != "Tentative":
            raise serializers.ValidationError("Choose a single time before confirming.")
        if kind == "terms" and any(
            attrs.get(k) for k in ("start", "end", "zone", "link", "location")
        ):
            raise serializers.ValidationError("Compensation cannot schedule reminders.")
        if kind == "task" and any(
            attrs.get(k) for k in ("end", "link", "location", "alternatives")
        ):
            raise serializers.ValidationError("Task deadlines use one date or time.")
        return attrs


class Revision(serializers.Serializer):
    id = serializers.UUIDField()
    effective = serializers.DateTimeField()
    manual = serializers.BooleanField()
    event_id = serializers.UUIDField(allow_null=True)
    data = DetailData()


class Current(serializers.Serializer):
    id = serializers.UUIDField()
    data = DetailData()
    status = serializers.CharField()
    issue = serializers.CharField()
    instant = serializers.DateTimeField(allow_null=True)
    reminders = serializers.ListField(child=serializers.DateTimeField())
    history = Revision(many=True)


class Panel(serializers.Serializer):
    version = serializers.IntegerField()
    zone = serializers.CharField()
    entries = Current(many=True)


class Edit(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
    revision = serializers.UUIDField(required=False)
    data = DetailData()
    commit = serializers.BooleanField(default=False)


def panel(item, now):
    zone = (
        Preferences.objects.filter(owner_id=item.owner_id)
        .values_list("time_zone", flat=True)
        .first()
        or "UTC"
    )
    entries = projection(item, now)
    pending = eligible(item, entries, now)
    for entry in entries:
        entry["id"] = entry["revision"].pk
        entry["reminders"] = pending.get(entry["id"], [])
    return Panel({"version": item.version, "zone": zone, "entries": entries}).data


class Commitments(APIView):
    @extend_schema(responses=Panel)
    def get(self, request, pk):
        with owner_scope(request.user.pk):
            item = Application.objects.filter(
                owner=request.user, pk=pk, merged_into=None
            ).first()
            if not item:
                return Response(status=404)
            return Response(panel(item, timezone.now()))

    @extend_schema(request=Edit, responses=Panel)
    def post(self, request, pk):
        form = Edit(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        with owner_scope(request.user.pk):
            User.objects.select_for_update().get(pk=request.user.pk, is_active=True)
            item = Application.objects.filter(
                owner=request.user, pk=pk, merged_into=None
            ).first()
            if not item:
                return Response(status=404)
            if item.version != values["version"] or item.archived:
                return Response(status=409)
            now = timezone.now()
            data = values["data"]
            event = None
            origin = item
            data["key"] = str(uuid4())
            if "revision" in values:
                current = next(
                    (
                        e
                        for e in projection(item, now)
                        if e["revision"].pk == values["revision"]
                    ),
                    None,
                )
                if not current or current["kind"] != data["kind"]:
                    return Response(status=409)
                prior = current["revision"]
                event = prior.event
                origin = prior.application or item
                data["key"] = prior.identity
                for key in ("sequence", "deliverable"):
                    if key in current["data"]:
                        data[key] = current["data"][key]
            append(origin, event, data, manual=True, now=now)
            item.version += 1
            item.history.append(
                {
                    "at": now.isoformat(),
                    "text": f"Manual {data['kind']} · {data['title']} · {data['status']}",
                }
            )
            item.save()
            reconcile(item, now)
            result = panel(item, now)
            if not values["commit"]:
                transaction.set_rollback(True)
            return Response(result)
