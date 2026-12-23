"""Gmail REST adapter. No message contents or credentials in errors."""

import base64
import json
import secrets
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import requests
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings
from django.db import connections
from django.utils import timezone
from django.utils.crypto import salted_hmac

from kairo.accounts.scope import owner_scope

from .models import Credential
from .parsing import MAX_BYTES, Unsupported
from .providers import (
    HistoryExpired,
    InvalidPage,
    Missing,
    Page,
    Reference,
    Revoked,
    Throttled,
    Watch,
)
from .sync import Inactive, lock, snapshot

SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
API = "https://gmail.googleapis.com/gmail/v1/users/me/"
TOKEN = "https://oauth2.googleapis.com/token"
REVOKE = "https://oauth2.googleapis.com/revoke"


class ProviderError(Exception):
    pass


def identity(email):
    return (
        "google:"
        + salted_hmac(
            "mailbox", email.strip().casefold(), algorithm="sha256"
        ).hexdigest()
    )


def redirect_uri():
    return settings.GOOGLE_ORIGIN + "/api/v1/mailbox/callback/"


def config():
    web = json.loads(Path(settings.GOOGLE_CLIENT_FILE).read_bytes())["web"]
    if (
        web["project_id"] != settings.GOOGLE_PROJECT
        or redirect_uri() not in web["redirect_uris"]
        or not web["client_id"]
        or not web["client_secret"]
        or len(Path(settings.MAIL_KEY_FILE).read_bytes()) != 32
    ):
        raise ProviderError
    return web


def seal(box, data):
    nonce = secrets.token_bytes(12)
    cipher = AESGCM(Path(settings.MAIL_KEY_FILE).read_bytes())
    return nonce + cipher.encrypt(
        nonce, json.dumps(data).encode(), box.pk.bytes + box.owner_id.bytes
    )


def unseal(box, row):
    if row.key_version != 1:
        raise ProviderError
    raw = bytes(row.ciphertext)
    return json.loads(
        AESGCM(Path(settings.MAIL_KEY_FILE).read_bytes()).decrypt(
            raw[:12], raw[12:], box.pk.bytes + box.owner_id.bytes
        )
    )


def request(
    method, url, *, token=None, params=None, data=None, body=None, limit=2_000_000
):
    headers = {"Authorization": "Bearer " + token} if token else {}
    try:
        with requests.request(
            method,
            url,
            headers=headers,
            params=params,
            data=data,
            json=body,
            allow_redirects=False,
            timeout=(5, 20),
            stream=True,
        ) as response:
            status = response.status_code
            if status == 429 or status >= 500:
                retry = response.headers.get("Retry-After", "")
                raise Throttled(
                    int(retry) if retry.isdecimal() and len(retry) < 9 else 10
                )
            raw = bytearray()
            for chunk in response.iter_content(65536):
                raw.extend(chunk)
                if len(raw) > limit:
                    if params and params.get("format") == "raw":
                        raise Unsupported
                    raise ProviderError
            result = json.loads(raw) if raw else {}
            if status == 401 or result.get("error") == "invalid_grant":
                raise Revoked
            if status == 404:
                if url == API + "history":
                    raise HistoryExpired
                if url.startswith(API + "messages/"):
                    raise Missing
            if status == 400 and params and params.get("pageToken"):
                raise InvalidPage
            if status == 403 and any(
                e.get("reason")
                in ("rateLimitExceeded", "userRateLimitExceeded", "dailyLimitExceeded")
                for e in result.get("error", {}).get("errors", [])
            ):
                raise Throttled(60)
            if not 200 <= status < 300:
                raise ProviderError
            return result
    except (requests.RequestException, ValueError):
        raise ProviderError from None


def tokens(**fields):
    web = config()
    result = request(
        "POST",
        TOKEN,
        data={
            "client_id": web["client_id"],
            "client_secret": web["client_secret"],
            **fields,
        },
    )
    if SCOPE not in result.get("scope", SCOPE).split():
        raise ProviderError
    return {
        "access": result["access_token"],
        "refresh": result.get("refresh_token") or fields.get("refresh_token"),
        "expires": timezone.now().timestamp() + int(result["expires_in"]),
    }


class Gmail:
    def __init__(self, owner, box):
        self.owner = owner
        self.box = box
        self.identity = box.identity

    def check(self):
        if snapshot(self.owner, self.box.pk).generation != self.box.generation:
            raise Inactive

    def access(self, expired=None):
        # Serialize refresh with an expiring claim, releasing the lock before HTTP.
        with owner_scope(self.owner.pk):
            lock(self.owner, self.box)
            row = Credential.objects.select_for_update().get(mailbox=self.box)
            data = unseal(self.box, row)
            now = timezone.now()
            if data["expires"] > now.timestamp() + 60 and data["access"] != expired:
                return data["access"]
            if row.refreshing_until and row.refreshing_until > now:
                raise Throttled(5)
            until = now + timedelta(seconds=60)
            row.refreshing_until = until
            row.save(update_fields=["refreshing_until"])
        try:
            self.check()
            updated = tokens(grant_type="refresh_token", refresh_token=data["refresh"])
            with owner_scope(self.owner.pk):
                lock(self.owner, self.box)
                if not Credential.objects.filter(
                    pk=row.pk, refreshing_until=until
                ).update(ciphertext=seal(self.box, updated), refreshing_until=None):
                    raise Inactive
            return updated["access"]
        finally:
            with owner_scope(self.owner.pk):
                Credential.objects.filter(pk=row.pk, refreshing_until=until).update(
                    refreshing_until=None
                )

    def call(self, path, *, body=None, **params):
        token = self.access()
        for attempt in range(2):
            self.check()
            try:
                return request(
                    "POST" if body else "GET",
                    API + path,
                    token=token,
                    params=params,
                    body=body,
                )
            except Revoked:
                if attempt:
                    raise
                token = self.access(expired=token)
        raise Revoked

    def watch(self):
        data = self.call(
            "watch",
            body={
                "topicName": f"projects/{settings.GOOGLE_PROJECT}/topics/{settings.GOOGLE_TOPIC}"
            },
        )
        return Watch(data["historyId"], instant(data["expiration"]))

    def metadata(self, item):
        mid = item["id"]
        try:
            return reference(
                self.call(
                    "messages/" + quote(mid, safe=""),
                    format="metadata",
                    fields="id,threadId,labelIds,internalDate",
                )
            )
        except Missing:
            return Reference(
                mid, item.get("threadId", ""), self.box.start, removed=True
            )

    def references(self, items):
        """Emit metadata as it arrives, with bounded concurrent Gmail reads."""

        def load(item):
            try:
                return self.metadata(item)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(load, item) for item in items]
            try:
                for future in as_completed(futures):
                    yield future.result()
            finally:
                for future in futures:
                    future.cancel()

    def listing(self, start, end, token):
        page = self.call(
            "messages",
            q=f"after:{int(start.timestamp()) - 1} before:{int(end.timestamp()) + 1} -in:drafts -in:spam -in:trash",
            maxResults=25,
            pageToken=token or None,
        )
        refs = self.references(page.get("messages", []))
        return Page(
            (),
            page.get("nextPageToken", ""),
            stream=(r for r in refs if start <= r.received_at < end),
        )

    def history(self, anchor, token):
        page = self.call(
            "history", startHistoryId=anchor, pageToken=token or None, maxResults=25
        )
        changed = {}
        for event in page.get("history", []):
            for kind in (
                "messagesAdded",
                "messagesDeleted",
                "labelsAdded",
                "labelsRemoved",
            ):
                for change in event.get(kind, []):
                    item = change["message"]
                    changed[item["id"]] = item
        return Page(
            (),
            page.get("nextPageToken", ""),
            page["historyId"],
            stream=self.references(changed.values()),
        )

    def fetch(self, message_id):
        data = self.call(
            "messages/" + quote(message_id, safe=""),
            format="raw",
            fields="id,threadId,labelIds,internalDate,raw",
        )
        if len(data["raw"]) > 4 * ((MAX_BYTES + 2) // 3):
            raise Unsupported
        return reference(data), base64.urlsafe_b64decode(data["raw"] + "===")


def instant(ms):
    return datetime.fromtimestamp(int(ms) / 1000, UTC)


def reference(data):
    return Reference(
        data["id"],
        data["threadId"],
        instant(data["internalDate"]),
        frozenset(data.get("labelIds", [])),
    )
