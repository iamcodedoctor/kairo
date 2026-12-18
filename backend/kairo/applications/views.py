from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from kairo.accounts.models import User
from kairo.accounts.scope import owner_scope

from .demo import preview, samples
from .models import STAGES, Application


class Fields(serializers.Serializer):
    company = serializers.CharField(max_length=160)
    role = serializers.CharField(max_length=160)
    stage = serializers.ChoiceField(choices=(*STAGES, "Review"))
    applied = serializers.DateField(allow_null=True)
    notes = serializers.CharField(max_length=5000, allow_blank=True)
    archived = serializers.BooleanField()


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
    updated = serializers.DateTimeField(allow_null=True)
    history = Entry(many=True)
    evidence = Evidence(allow_null=True)


class Collection(serializers.Serializer):
    stages = serializers.ListField(child=serializers.CharField())
    demo_available = serializers.BooleanField()
    records = Record(many=True)


def represent(item, source=None):
    item.evidence = source
    return Record(item).data


def save(item, values):
    events = []
    if item._state.adding and item.version:
        events.append(f"Added as {values['stage']}")
    else:
        if item.stage != values["stage"]:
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
    item.history.append({"at": timezone.now().isoformat(), "text": " · ".join(events)})
    item.save()


class Applications(APIView):
    @extend_schema(responses=Collection)
    def get(self, request):
        owner = request.user
        sources = samples(owner)
        with owner_scope(owner.pk):
            items = Application.objects.filter(owner=owner).in_bulk()
        for key, row in sources.items():
            if key not in items:
                items[key] = preview(owner, key, row)
        return Response(
            {
                "demo_available": bool(sources) or any(i.demo for i in items.values()),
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
        if demo and not samples(request.user):
            return Response(status=400)
        item = Application(owner=request.user, demo=demo)
        with owner_scope(request.user.pk):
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
            if not item:
                if not source:
                    return Response(status=404)
                item = preview(owner, pk, source)
            if version != item.version:
                return Response(status=409)
            save(item, values)
        return Response(represent(item, source))
