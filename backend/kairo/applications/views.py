import re

from django.db.models import Exists, OuterRef
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from kairo.accounts.models import Preferences, User
from kairo.accounts.scope import owner_scope

from .commitments import reconcile, summaries
from .corrections import correct
from .demo import preview, samples
from .examples import MESSAGES
from .models import STAGES, Application, Correction, MailEvent
from .rules import OPPORTUNITIES, TERMINAL
from .timeline import Conflict


class Fields(serializers.Serializer):
    company = serializers.CharField(max_length=160, allow_blank=True)
    role = serializers.CharField(max_length=160, allow_blank=True)
    stage = serializers.ChoiceField(choices=(*STAGES, "Review"))
    applied = serializers.DateField(allow_null=True)
    notes = serializers.CharField(max_length=5000, allow_blank=True)
    archived = serializers.BooleanField()

    def validate(self, attrs):
        if not attrs["company"] and not attrs["role"]:
            raise serializers.ValidationError("Enter an employer or role.")
        return attrs


class Change(Fields):
    version = serializers.IntegerField(min_value=0)


class Create(Fields):
    demo = serializers.BooleanField()


class Entry(serializers.Serializer):
    at = serializers.DateTimeField()
    text = serializers.CharField()


class Evidence(serializers.Serializer):
    subject = serializers.CharField()
    body = serializers.CharField()
    expected = serializers.CharField()


class Record(Change):
    id = serializers.UUIDField()
    demo = serializers.BooleanField()
    timeline_managed = serializers.BooleanField()
    updated = serializers.DateTimeField(allow_null=True)
    history = Entry(many=True)
    evidence = Evidence(allow_null=True)


class Opportunity(serializers.Serializer):
    id = serializers.UUIDField()
    company = serializers.CharField()
    role = serializers.CharField()
    opportunity = serializers.CharField()
    version = serializers.IntegerField()
    history = Entry(many=True)


class Claim(serializers.Serializer):
    family = serializers.CharField()
    agency = serializers.CharField()
    recruiter = serializers.CharField()
    requisition = serializers.CharField()
    recorded = serializers.DateTimeField(allow_null=True)
    received = serializers.DateTimeField(source="source.received_at")
    available = serializers.SerializerMethodField()
    gmail = serializers.SerializerMethodField()
    demo = serializers.SerializerMethodField()

    def get_demo(self, obj) -> bool:
        return obj.source.mailbox.identity.startswith("fake:")

    def get_available(self, obj) -> bool:
        return obj.source.state == "ready" and obj.source.revision == obj.revision

    def get_gmail(self, obj) -> str:
        if (
            self.get_available(obj)
            and obj.source.mailbox.identity.startswith("google:")
            and re.fullmatch("[a-fA-F0-9]{1,128}", obj.source.message_id)
        ):
            return f"https://mail.google.com/mail/#all/{obj.source.message_id}"
        return ""

    id = serializers.UUIDField()
    application_id = serializers.UUIDField(allow_null=True)
    version = serializers.IntegerField()
    effective = serializers.DateTimeField()
    company = serializers.CharField()
    role = serializers.CharField()
    identifier = serializers.CharField()
    stage = serializers.CharField()
    reason = serializers.CharField()
    dismissed = serializers.BooleanField()
    can_undo = serializers.BooleanField()
    message = serializers.CharField(source="source.message_id")
    body = serializers.SerializerMethodField()

    def get_body(self, obj) -> str:
        if not self.get_available(obj):
            return ""
        return obj.excerpt or (
            MESSAGES.get(obj.source.message_id, ("", ""))[1]
            if self.get_demo(obj)
            else ""
        )

    thread = serializers.CharField(source="source.thread_id")
    revision = serializers.IntegerField()


class Decision(serializers.Serializer):
    operation = serializers.ChoiceField(
        source="action",
        choices=(
            "assign",
            "approve",
            "edit",
            "create",
            "merge",
            "split",
            "reject",
            "unlink",
            "dismiss",
            "undo",
        ),
    )
    version = serializers.IntegerField(min_value=1)
    corrected_stage = serializers.ChoiceField(
        source="stage", choices=STAGES, required=False
    )
    selected = serializers.ListField(
        child=serializers.UUIDField(), max_length=100, required=False
    )
    target = serializers.UUIDField(required=False)
    versions = serializers.DictField(
        child=serializers.IntegerField(min_value=1), required=False
    )


class Impact(serializers.Serializer):
    versions = serializers.DictField(child=serializers.IntegerField())
    changes = serializers.ListField(child=serializers.CharField())


class Decide(APIView):
    @extend_schema(request=Decision, responses=Impact)
    def post(self, request, pk):
        form = Decision(data=request.data)
        form.is_valid(raise_exception=True)
        try:
            result = correct(owner=request.user, event_id=pk, **form.validated_data)
        except Conflict:
            return Response(status=409)
        return Response(result)


class Priority(serializers.Serializer):
    application = serializers.UUIDField()
    title = serializers.CharField()
    status = serializers.CharField()
    issue = serializers.CharField()
    instant = serializers.DateTimeField(allow_null=True)


class Collection(serializers.Serializer):
    zone = serializers.CharField()
    priorities = Priority(many=True)
    opportunities = Opportunity(many=True)
    claims = Claim(many=True)
    stages = serializers.ListField(child=serializers.CharField())
    demo_available = serializers.BooleanField()
    records = Record(many=True)


def represent(item, source=None):
    item.evidence = source
    return Record(item).data


def save(item, values):
    terminal = values["stage"] in TERMINAL and item.stage != values["stage"]
    events = []
    if item._state.adding and item.version:
        events.append(f"Added as {values['stage']}")
    else:
        if item.stage != values["stage"]:
            if item.timeline_managed:
                item.manual_at = timezone.now()
                item.manual_stage = values["stage"]
            events.append(f"{item.stage} → {values['stage']}")
        if item.archived != values["archived"]:
            events.append("Archived" if values["archived"] else "Restored")
        for key in ("company", "role", "applied", "notes"):
            if getattr(item, key) != values[key]:
                events.append(
                    {
                        "company": "Company updated",
                        "role": "Role updated",
                        "applied": "Application date updated",
                        "notes": "Notes updated",
                    }[key]
                )
        if not events:
            return
        item.version += 1
    for key, value in values.items():
        setattr(item, key, value)
    if item._state.adding and item.timeline_managed:
        item.manual_stage = item.stage
        item.manual_at = timezone.now()
    item.history.append(
        {
            "at": timezone.now().isoformat(),
            "text": " · ".join(events),
            "terminal": terminal,
        }
    )
    item.save()
    reconcile(item)


class Applications(APIView):
    @extend_schema(responses=Collection)
    def get(self, request):
        owner = request.user
        sources = samples(owner)
        with owner_scope(owner.pk):
            processes = Application.objects.filter(owner=owner, merged_into=None)
            opportunities = Opportunity(
                processes.filter(opportunity__in=OPPORTUNITIES, archived=False),
                many=True,
            ).data
            items = processes.exclude(opportunity__in=OPPORTUNITIES).in_bulk()
            zone = (
                Preferences.objects.filter(owner=owner)
                .values_list("time_zone", flat=True)
                .first()
                or "UTC"
            )
            priorities = summaries(owner, items, timezone.now())
            claims = Claim(
                MailEvent.objects.filter(owner=owner, source__owner=owner)
                .select_related("source__mailbox")
                .annotate(
                    can_undo=Exists(
                        Correction.objects.filter(
                            owner=owner,
                            event=OuterRef("pk"),
                            version=OuterRef("version"),
                        ).exclude(action="undo")
                    )
                )
                .order_by("-effective", "pk"),
                many=True,
            ).data
        for key, row in sources.items():
            if key not in items:
                items[key] = preview(owner, key, row)
        return Response(
            {
                "zone": zone,
                "priorities": Priority(priorities, many=True).data,
                "opportunities": opportunities,
                "claims": claims,
                "demo_available": any(c["demo"] for c in claims)
                or bool(sources)
                or any(i.demo for i in items.values()),
                "stages": STAGES,
                "records": [
                    represent(item, sources.get(item.id)) for item in items.values()
                ],
            }
        )

    @extend_schema(request=Create, responses={201: Record})
    def post(self, request):
        form = Create(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        demo = values.pop("demo")
        item = Application(owner=request.user, demo=demo, timeline_managed=demo)
        with owner_scope(request.user.pk):
            User.objects.select_for_update().get(pk=request.user.pk, is_active=True)
            if (
                demo
                and not Application.objects.filter(
                    owner=request.user, demo=True
                ).exists()
                and not samples(request.user)
            ):
                return Response(status=400)
            save(item, values)
        return Response(represent(item), status=201)


class ApplicationDetail(APIView):
    @extend_schema(request=Change, responses=Record)
    def put(self, request, pk):
        form = Change(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        version = values.pop("version")
        owner = request.user
        source = samples(owner).get(pk)
        with owner_scope(owner.pk):
            User.objects.select_for_update().get(pk=owner.pk, is_active=True)
            item = Application.objects.filter(owner=owner, pk=pk).first()
            if item and (item.merged_into_id or item.opportunity in OPPORTUNITIES):
                return Response(status=409)
            if not item:
                if not source:
                    return Response(status=404)
                item = preview(owner, pk, source)
            if version != item.version:
                return Response(status=409)
            save(item, values)
        return Response(represent(item, source))
