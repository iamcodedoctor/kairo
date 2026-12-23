from django.contrib.auth import get_user_model
from rest_framework import serializers

User = get_user_model()


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User

        fields = ("id", "username", "email", "first_name", "last_name")

        read_only_fields = fields


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)

    password = serializers.CharField(
        write_only=True, trim_whitespace=False, max_length=1024
    )


class SignupSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    password1 = serializers.CharField(
        write_only=True, trim_whitespace=False, max_length=1024
    )
    password2 = serializers.CharField(
        write_only=True, trim_whitespace=False, max_length=1024
    )


class SessionSerializer(serializers.Serializer):
    autoWorkers = serializers.BooleanField(required=False)
    signupEnabled = serializers.BooleanField(required=False)
    authenticated = serializers.BooleanField()
    user = UserSerializer(allow_null=True)
    csrfToken = serializers.CharField()


class PreferenceSerializer(serializers.Serializer):
    time_zone = serializers.CharField(max_length=64)

    def validate_time_zone(self, value):
        from zoneinfo import available_timezones

        if value not in available_timezones():
            raise serializers.ValidationError("Unknown time zone.")
        return value
