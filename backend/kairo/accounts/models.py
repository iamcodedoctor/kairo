import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models

# Create your models here.


class User(AbstractUser):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    def __str__(self):
        return self.username


class Preferences(models.Model):
    owner = models.OneToOneField(User, primary_key=True, on_delete=models.CASCADE)
    time_zone = models.CharField(max_length=64, default="UTC")
