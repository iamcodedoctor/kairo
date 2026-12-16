from contextlib import contextmanager
from functools import wraps

from django.core.exceptions import ValidationError
from django.db import connection, transaction


@contextmanager
def owner_scope(owner_id, *, durable=False):
    """Keep the PostgreSQL policy context local to this transaction."""
    with transaction.atomic(durable=durable):
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_setting('kairo.owner_id', true)")
            previous = cursor.fetchone()[0] or ""
            if previous and previous != str(owner_id):
                raise ValueError("Cannot switch owners within a transaction.")
            cursor.execute(
                "SELECT set_config('kairo.owner_id', %s, true)", [str(owner_id)]
            )
        yield
        if not connection.needs_rollback:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT set_config('kairo.owner_id', %s, true)", [previous]
                )


def scoped(*, durable=False):

    def decorate(fn):
        @wraps(fn)
        def call(*, owner, **kwargs):
            if owner is None or owner._state.adding:
                raise ValidationError("A saved owner is required.")
            with owner_scope(owner.pk, durable=durable):
                return fn(owner=owner, **kwargs)

        return call

    return decorate
