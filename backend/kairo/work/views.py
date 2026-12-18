import uuid

from django.db.models import Count, Min
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from kairo.accounts.scope import owner_scope

from .delivery import submit_test
from .models import Job
from .services import JobConflictError


class JobSerializer(serializers.ModelSerializer):
    class Meta:
        model = Job
        fields = (
            "id",
            "status",
            "attempts",
            "available_at",
            "last_error_code",
            "finished_at",
        )


class TestInputSerializer(serializers.Serializer):
    delay = serializers.IntegerField(default=0, min_value=0, max_value=3600)


class TestCommand(APIView):
    @extend_schema(
        request=TestInputSerializer,
        parameters=[
            OpenApiParameter(
                "Idempotency-Key", uuid.UUID, OpenApiParameter.HEADER, required=True
            )
        ],
        responses={202: JobSerializer},
    )
    def post(self, request):
        serializer = TestInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            key = str(uuid.UUID(request.headers.get("Idempotency-Key", "")))
        except ValueError:
            return Response({"code": "invalid_key"}, status=422)
        try:
            job, _ = submit_test(
                owner=request.user, key=key, **serializer.validated_data
            )
        except JobConflictError:
            return Response({"code": "key_conflict"}, status=409)
        return Response(
            JobSerializer(job).data,
            status=202,
            headers={"Location": f"/api/v1/jobs/{job.pk}/"},
        )


class JobDetail(APIView):
    @extend_schema(responses=JobSerializer)
    def get(self, request, job_id):
        with owner_scope(request.user.pk):
            job = get_object_or_404(Job, owner=request.user, pk=job_id)
            return Response(JobSerializer(job).data)


class MetricSerializer(serializers.Serializer):
    queue = serializers.CharField()
    status = serializers.CharField()
    total = serializers.IntegerField()
    oldest = serializers.DateTimeField()


class Metrics(APIView):
    @extend_schema(responses=MetricSerializer(many=True), filters=False)
    def get(self, request):
        with owner_scope(request.user.pk):
            rows = (
                Job.objects.filter(owner=request.user)
                .values("queue", "status")
                .annotate(total=Count("id"), oldest=Min("created_at"))
            )
            return Response(list(rows))
