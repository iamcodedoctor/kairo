"""Opt-in local dashboard. Single owner, one background run, no Gmail adapter."""

import logging
import threading
from pathlib import Path

from django.conf import settings
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from .dataset import SPLITS, load
from .metrics import reports
from .runner import MODELS, PROMPTS, run

guard = threading.Lock()
active = None
failure = None


def work(folder, model, suite, prompt):
    global active, failure
    try:
        run(folder, model, suite, prompt)
    except Exception as exc:  # noqa: BLE001
        failure = type(exc).__name__
        logging.getLogger(__name__).warning("Local evaluation stopped (%s)", failure)
    finally:
        with guard:
            active = None


@extend_schema(exclude=True)
class Evaluation(APIView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)

        if settings.DEBUG or getattr(settings, "EVAL_OWNER", "") != str(
            request.user.pk
        ):
            raise Http404
        self.folder = Path(settings.MAIL_TEST_DIR) / str(request.user.pk)

    def get(self, request):
        suite = request.query_params.get("suite", "development")
        if suite not in SPLITS:
            return Response(status=400)
        try:
            sets = load(self.folder)
            scores = reports(self.folder, {suite: sets[suite]})
        except (OSError, KeyError, ValueError):
            return Response(
                {"detail": "The frozen dataset is unavailable."}, status=409
            )
        return Response(
            {
                "models": MODELS,
                "prompts": list(PROMPTS),
                "splits": {k: len(v) for k, v in sets.items()},
                "reports": scores,
                "active": active,
                "failure": failure,
            },
            headers={"Cache-Control": "no-store"},
        )

    def post(self, request):
        global active, failure
        args = {k: request.data.get(k) for k in ("model", "suite", "prompt")}
        if (
            args["model"] not in MODELS
            or args["suite"] not in SPLITS
            or args["prompt"] not in tuple(PROMPTS)
        ):
            return Response(status=400)
        try:
            load(self.folder)
        except (OSError, KeyError, ValueError):
            return Response(status=409)
        with guard:
            if active:
                return Response(status=409)
            active = args
            failure = None
            threading.Thread(
                target=work, args=(self.folder,), kwargs=args, daemon=True
            ).start()
        return Response(status=202)
