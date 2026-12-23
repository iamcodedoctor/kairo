from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.forms import UserCreationForm
from django.db import IntegrityError, transaction
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from .models import Preferences, User
from .scope import owner_scope
from .serializers import (
    LoginSerializer,
    PreferenceSerializer,
    SessionSerializer,
    SignupSerializer,
    UserSerializer,
)


@method_decorator(never_cache, name="dispatch")
@method_decorator(csrf_protect, name="dispatch")
@extend_schema_view(
    get=extend_schema(responses=SessionSerializer),
    post=extend_schema(request=LoginSerializer, responses=SessionSerializer),
    delete=extend_schema(responses=SessionSerializer),
)
class SessionView(APIView):
    permission_classes = (AllowAny,)

    def get_throttles(self):
        return [AnonRateThrottle()] if self.request.method == "POST" else []

    def get(self, request):
        user = request.user

        return Response(
            {
                "authenticated": user.is_authenticated,
                "autoWorkers": getattr(settings, "AUTO_WORKERS", False),
                "signupEnabled": getattr(settings, "SIGNUP_ENABLED", False),
                "user": (UserSerializer(user).data if user.is_authenticated else None),
                "csrfToken": get_token(request),
            }
        )

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = authenticate(
            request=request,
            username=serializer.validated_data["username"],
            password=serializer.validated_data["password"],
        )

        if user is None:
            return Response(
                {"detail": "Invalid Username or Password"},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        login(request, user)

        return Response(
            {
                "authenticated": True,
                "user": UserSerializer(user).data,
                "csrfToken": get_token(request),
            }
        )

    def delete(self, request):
        logout(request)

        return Response(
            {"authenticated": False, "user": None, "csrfToken": get_token(request)}
        )


@method_decorator(never_cache, name="dispatch")
@extend_schema_view(get=extend_schema(responses=UserSerializer))
class CurrentUserView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        return Response(UserSerializer(request.user).data)


class SignupForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username",)


@method_decorator(never_cache, name="dispatch")
@method_decorator(csrf_protect, name="dispatch")
class SignupView(APIView):
    permission_classes = (AllowAny,)
    throttle_classes = (AnonRateThrottle,)

    @extend_schema(request=SignupSerializer, responses={201: UserSerializer})
    def post(self, request):
        if (
            not getattr(settings, "SIGNUP_ENABLED", False)
            or request.user.is_authenticated
        ):
            return Response({"detail": "Registration is unavailable."}, status=403)
        serializer = SignupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        form = SignupForm(serializer.validated_data)
        if not form.is_valid():
            return Response({"detail": form.errors}, status=400)
        try:
            with transaction.atomic():
                user = form.save()
        except IntegrityError:
            if not User.objects.filter(username=form.cleaned_data["username"]).exists():
                raise
            return Response({"detail": "Username already taken."}, status=409)
        return Response(UserSerializer(user).data, status=201)


class SettingsView(APIView):
    @extend_schema(responses=PreferenceSerializer)
    def get(self, request):
        with owner_scope(request.user.pk):
            prefs = Preferences.objects.filter(
                owner=request.user
            ).first() or Preferences(owner=request.user)
            return Response(PreferenceSerializer(prefs).data)

    @extend_schema(request=PreferenceSerializer, responses=PreferenceSerializer)
    def patch(self, request):
        serializer = PreferenceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with owner_scope(request.user.pk):
            prefs, _ = Preferences.objects.update_or_create(
                owner=request.user, defaults=serializer.validated_data
            )
            return Response(PreferenceSerializer(prefs).data)
