from django.contrib.auth import authenticate, login, logout
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect

from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import LoginSerializer, UserSerializer

@method_decorator(never_cache, name='dispatch')
@method_decorator(csrf_protect, name='dispatch')
class SessionView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        user = request.user

        return Response(
            {
                "authenticated": user.is_authenticated,
                "user": (
                    UserSerializer(user).data if user.is_authenticated else None
                ),
                "csrfToken": get_token(request)
            }
        )

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = authenticate(
            request=request,
            username=serializer.validated_data["username"],
            password=serializer.validated_data["password"]
        )

        if user is None:
            return Response(
                {
                    "detail":"Invalid Username or Password"
                },
                status=status.HTTP_401_UNAUTHORIZED
            )

        login(request, user)

        return Response(
            {
                "authenticated": True,
                "user": UserSerializer(user).data,
                "csrfToken": get_token(request)
            }
        )

    def delete(slef, request):
        logout(request)

        return Response(
            {
                "authenticated": False,
                "user": None,
                "csrfToken": get_token(request)
            }
        )


@method_decorator(never_cache, name="dispatch")
class CurrentUserView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(
            UserSerializer(request.user).data
        )