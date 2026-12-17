"""Contracts through the actual pinned SDK and HTTPX transport; no live service calls."""

import asyncio
import base64
import hashlib
import json
import sqlite3
import tempfile
import time
import unittest
from copy import deepcopy
from dataclasses import asdict, replace
from pathlib import Path
from unittest.mock import patch

import httpx
from atproto import AsyncClient
from atproto_client.exceptions import AtProtocolError, RateLimitExceededError
from atproto_client.request import AsyncRequest

from skyloom.confirmed import ConfirmedChanges
from skyloom.credentials import KeyringError
from skyloom.domain import Author
from skyloom.errors import UserError, message
from skyloom.network import Request
from skyloom.service import Attachment, Service
from skyloom.storage import Storage

DID = "did:plc:abcdefghijklmnopqrstuvwx"
URI = f"at://{DID}/app.bsky.feed.post/test"
CID = "bafyreie5nqv6mse23zlpqzboxxjxmkq74i4wvs4jkxpxqdqmjpoa7mc5vu"


def jwt(exp=None, scope="com.atproto.access"):
    # Deliberately unsigned test-only material, never a service-issued credential.
    def enc(d):
        return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")

    return (
        enc({"alg": "none"})
        + "."
        + enc(
            {
                "sub": DID,
                "aud": "did:web:pds.invalid",
                "exp": exp or int(time.time()) + 3600,
                "iat": int(time.time()),
                "scope": scope,
            }
        )
        + ".test"
    )


class Secrets:
    def __init__(self):
        self.value = None
        self.locked = False
        self.saves = 0

    def save(self, value):
        if self.locked:
            raise KeyringError("Unlock your keyring.")
        self.value = value
        self.saves += 1

    def load(self):
        if self.locked:
            raise KeyringError("Unlock your keyring.")
        return self.value

    def clear(self):
        if self.locked:
            raise KeyringError("Unlock your keyring.")
        self.value = None


class Contract(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.secrets = Secrets()
        self.requests = []
        self.fail_response = None
        self.refreshes = 0
        self.profile = {
            "did": DID,
            "handle": "alice.invalid",
            "displayName": "Alice",
            "followersCount": 4,
            "followsCount": 2,
            "postsCount": 3,
        }
        self.post = {
            "uri": URI,
            "cid": CID,
            "author": self.profile,
            "record": {
                "$type": "app.bsky.feed.post",
                "text": "Hi 🌤️",
                "createdAt": "2026-10-26T10:00:00Z",
            },
            "likeCount": 1,
            "repostCount": 2,
            "replyCount": 0,
            "indexedAt": "2026-10-26T10:00:00Z",
        }
        self.factory = lambda base_url="https://pds.invalid": AsyncClient(
            base_url=base_url, request=AsyncRequest(transport=httpx.MockTransport(self.handle))
        )
        self.service = Service(
            client=self.factory(),
            secrets=self.secrets,
            storage=Storage(self.tmp.name),
            client_factory=self.factory,
        )

    async def asyncTearDown(self):
        await self.service.client.request.close()
        self.tmp.cleanup()

    def session(self):
        return {
            "did": DID,
            "handle": "alice.invalid",
            "accessJwt": jwt(),
            "refreshJwt": jwt(scope="com.atproto.refresh"),
            "didDoc": {
                "id": DID,
                "service": [
                    {
                        "id": "#atproto_pds",
                        "type": "AtprotoPersonalDataServer",
                        "serviceEndpoint": "https://pds.invalid",
                    }
                ],
            },
        }

    def handle(self, req):
        method = req.url.path.rsplit("/", 1)[-1]
        body = (
            json.loads(req.content)
            if req.content and req.headers.get("content-type", "").startswith("application/json")
            else None
        )
        self.requests.append((method, body, dict(req.url.params), req.headers.get("Authorization")))
        if self.fail_response and method == self.fail_response[0]:
            return httpx.Response(
                self.fail_response[1],
                json={
                    "error": self.fail_response[2]
                    if len(self.fail_response) > 2
                    else "TestFailure",
                    "message": "Sensitive exception body must not reach UI",
                },
                headers={"retry-after": "60"},
            )
        if method.endswith(("createSession", "refreshSession")):
            if method.endswith("refreshSession"):
                self.refreshes += 1
            value = self.session()
        elif method.endswith("getProfile"):
            value = self.profile
        elif method.endswith(("getTimeline", "getAuthorFeed", "getFeed")):
            value = {"feed": [{"post": self.post}], "cursor": "page-2"}
        elif method.endswith("getPostThread"):
            value = getattr(self, "thread_response", None) or {
                "thread": {
                    "$type": "app.bsky.feed.defs#threadViewPost",
                    "post": self.post,
                    "replies": [],
                }
            }
        elif method.endswith("createRecord"):
            value = {"uri": f"at://{DID}/{body['collection']}/own-record", "cid": CID}
        elif method.endswith("getRecord"):
            params = dict(req.url.params)
            collection = params["collection"]
            subject = (
                {"uri": URI, "cid": CID}
                if collection in ("app.bsky.feed.like", "app.bsky.feed.repost")
                else "did:example:other"
            )
            value = {
                "uri": f"at://{DID}/{collection}/{params['rkey']}",
                "cid": CID,
                "value": {
                    "$type": collection,
                    "subject": getattr(self, "deletion_subject", subject),
                    "createdAt": "2026-10-26T10:00:00Z",
                },
            }
        elif method.endswith("getPreferences"):
            value = {
                "preferences": getattr(self, "feed_preferences", None)
                or [
                    {
                        "$type": "app.bsky.actor.defs#savedFeedsPrefV2",
                        "items": [
                            {
                                "id": "1",
                                "type": "feed",
                                "value": f"at://{DID}/app.bsky.feed.generator/custom",
                                "pinned": True,
                            }
                        ],
                    }
                ]
            }
        elif method.endswith("getFeedGenerators"):
            self.feed_generator_uris = req.url.params.get_list("feeds")
            value = {"feeds": []}
        elif method.endswith("resolveHandle"):
            value = {"did": DID}
        elif method.endswith("listNotifications"):
            value = {
                "notifications": [
                    {
                        "uri": URI,
                        "cid": CID,
                        "author": self.profile,
                        "reason": "like",
                        "reasonSubject": URI,
                        "record": self.post["record"],
                        "isRead": getattr(self, "notice_read", False),
                        "indexedAt": "2026-10-26T10:00:00Z",
                    }
                ]
            }
        elif method.endswith("getUnreadCount"):
            value = {"count": 1}
        elif method.endswith("searchPosts"):
            value = {"posts": [self.post], "cursor": "more"}
        elif method.endswith("searchActors"):
            value = {"actors": [self.profile]}
        elif method.endswith("uploadBlob"):
            value = {
                "blob": {
                    "$type": "blob",
                    "ref": {"$link": CID},
                    "mimeType": "image/png",
                    "size": 50,
                }
            }
        else:
            value = {}
        return httpx.Response(200, json=value)

    async def login(self):
        return await self.service.sign_in(
            "alice.invalid", "test-only-never-valid", "https://pds.invalid"
        )

    async def test_current_feed_preferences_replace_legacy_even_when_empty(self):
        await self.login()
        self.feed_preferences = [
            {
                "$type": "app.bsky.actor.defs#savedFeedsPref",
                "pinned": [f"at://{DID}/app.bsky.feed.generator/old"],
                "saved": [],
            },
            {"$type": "app.bsky.actor.defs#savedFeedsPrefV2", "items": []},
        ]
        self.assertEqual(await self.service.feeds(), [("following", "Following")])
        self.assertFalse(any(r[0].endswith("getFeedGenerators") for r in self.requests))

    async def test_current_feed_order_excludes_legacy_and_unpinned(self):
        await self.login()
        base = f"at://{DID}/app.bsky.feed.generator/"
        self.feed_preferences = [
            {
                "$type": "app.bsky.actor.defs#savedFeedsPrefV2",
                "items": [
                    {"id": str(i), "type": "feed", "value": base + name, "pinned": pinned}
                    for i, (name, pinned) in enumerate(
                        [("second", True), ("first", True), ("second", True), ("hidden", False)]
                    )
                ],
            },
            {"$type": "app.bsky.actor.defs#savedFeedsPref", "pinned": [base + "old"], "saved": []},
        ]
        await self.service.feeds()
        self.assertEqual(self.feed_generator_uris, [base + "second", base + "first"])

    async def test_login_restore_refresh_and_signout(self):
        a = await self.login()
        self.assertEqual(a.did, DID)
        self.assertIsNotNone(self.secrets.value)
        self.assertNotIn("test-only-never-valid", self.secrets.value)
        self.assertEqual(self.secrets.saves, 1)
        self.assertEqual((await self.service.restore()).did, DID)
        self.service.client._session.access_jwt = jwt(exp=int(time.time()) - 10)
        await asyncio.gather(self.service.feed(), self.service.profile(DID))
        self.assertEqual(self.refreshes, 1)
        self.assertGreaterEqual(self.secrets.saves, 3)
        self.service.storage.put(DID, "draft:new", {"text": "private draft"})
        refresh_jwt = self.service.client._session.refresh_jwt
        await self.service.sign_out()
        self.assertIsNone(self.secrets.value)
        self.assertIsNone(self.service.account)
        self.assertIsNone(self.service.storage.get(DID, "draft:new"))
        delete = next(r for r in self.requests if r[0].endswith("deleteSession"))
        self.assertEqual(delete[3], "Bearer " + refresh_jwt)

    async def test_locked_keyring_and_revoked_refresh(self):
        self.secrets.locked = True
        with self.assertRaises(KeyringError):
            await self.login()
        with self.assertRaises(KeyringError):
            await self.service.restore()
        self.secrets.locked = False
        await self.login()
        self.secrets.locked = True
        with self.assertRaises(KeyringError):
            await self.service.sign_out()
        self.assertIsNotNone(self.service.account)
        self.secrets.locked = False
        self.service.client._session.access_jwt = jwt(exp=int(time.time()) - 10)
        self.fail_response = ("com.atproto.server.refreshSession", 401)
        with self.assertRaises(AtProtocolError) as caught:
            await self.service.feed()
        self.assertIn("session", message(caught.exception))
        self.assertIsNotNone(self.secrets.value)

    async def test_signout_retry_finishes_cache_and_prepared_media_cleanup(self):
        await self.login()
        storage = self.service.storage
        token = storage.token(DID)
        await self.service.draft_save("new", {"text": "Invented draft"})
        stem = hashlib.sha256(DID.encode()).hexdigest()
        database = storage.base / (stem + ".db")
        prepared = storage.base / (stem + "-images")
        prepared.mkdir()
        (prepared / "invented.png").write_bytes(b"fixture")

        with (
            patch.object(storage.images, "clear", side_effect=PermissionError),
            self.assertRaisesRegex(UserError, "Try signing out again"),
        ):
            await self.service.sign_out()
        self.assertIsNotNone(self.secrets.value)
        self.assertTrue(database.exists())
        with self.assertRaisesRegex(UserError, "Finish signing out"):
            await self.service.feed()
        self.assertIsNone(storage.run(DID, token, "get", "draft:new"))

        clear_images = storage.images.clear

        def deny_prepared(path):
            if path == prepared:
                raise PermissionError
            raise FileNotFoundError

        with (
            patch.object(storage.images, "clear", wraps=clear_images) as image_clear,
            patch("skyloom.storage.shutil.rmtree", side_effect=deny_prepared),
            self.assertRaisesRegex(UserError, "Try signing out again"),
        ):
            await self.service.sign_out()
        image_clear.assert_called_once_with(DID)
        self.assertFalse(database.exists())
        self.assertTrue(prepared.exists())
        self.assertIsNone(storage.run(DID, storage.token(DID), "put", "draft:stale", {}))

        await self.service.sign_out()
        self.assertIsNone(self.service.account)
        self.assertIsNone(self.secrets.value)
        self.assertFalse(database.exists())
        self.assertFalse(prepared.exists())
        self.assertEqual(sum(r[0].endswith("deleteSession") for r in self.requests), 1)

    async def test_feed_pagination_profile_and_thread(self):
        await self.login()
        page = await self.service.feed(cursor="cursor-value")
        self.assertEqual(page.posts[0].text, "Hi 🌤️")
        self.assertEqual(page.cursor, "page-2")
        self.assertEqual(self.requests[-1][2]["cursor"], "cursor-value")
        await self.service.feed()
        self.assertEqual((await self.service.cached("following")).posts[0].uri, URI)
        requests = len(self.requests)
        self.assertEqual((await self.service.cached_post(URI)).uri, URI)
        self.assertEqual(len(self.requests), requests)
        self.assertEqual((await self.service.thread(URI)).posts[0].context, "Selected post")
        self.assertEqual((await self.service.author_feed(DID)).posts[0].uri, URI)
        self.assertEqual((await self.service.profile(DID)).followers, 4)
        self.assertTrue(await self.service.feeds())
        await self.service.feed("at://custom/feed")
        self.assertEqual(self.requests[-1][2]["feed"], "at://custom/feed")

    async def test_conversation_context_incremental_requests_and_unavailable_posts(self):
        await self.login()
        parent = deepcopy(self.post)
        parent["uri"] = URI.rsplit("/", 1)[0] + "/parent"
        selected = deepcopy(self.post)
        selected["record"]["reply"] = {
            "root": {"uri": parent["uri"], "cid": CID},
            "parent": {"uri": parent["uri"], "cid": CID},
        }
        child = deepcopy(self.post)
        child["uri"] = URI.rsplit("/", 1)[0] + "/child"
        child["replyCount"] = 2
        child["record"]["reply"] = {
            "root": {"uri": parent["uri"], "cid": CID},
            "parent": {"uri": URI, "cid": CID},
        }
        self.thread_response = {
            "thread": {
                "$type": "app.bsky.feed.defs#threadViewPost",
                "post": selected,
                "parent": {"$type": "app.bsky.feed.defs#threadViewPost", "post": parent},
                "replies": [{"$type": "app.bsky.feed.defs#threadViewPost", "post": child}],
            }
        }
        page = await self.service.thread(URI)
        self.assertEqual([p.uri for p in page.posts], [parent["uri"], URI, child["uri"]])
        self.assertEqual(page.branches, (child["uri"],))
        self.assertEqual(page.posts[1].parent, (parent["uri"], CID))
        self.assertEqual(self.requests[-1][2]["depth"], "2")
        self.assertEqual(self.requests[-1][2]["parentHeight"], "20")
        await self.service.thread(child["uri"], replies_only=True)
        self.assertEqual(self.requests[-1][2]["parentHeight"], "0")
        await self.service.thread(parent["uri"], earlier=True)
        self.assertEqual(self.requests[-1][2]["depth"], "0")
        self.thread_response = {
            "thread": {
                "$type": "app.bsky.feed.defs#notFoundPost",
                "uri": URI,
                "notFound": True,
            }
        }
        with self.assertRaisesRegex(UserError, "deleted, blocked or unavailable"):
            await self.service.thread(URI)

    async def test_own_record_mutations_and_failure(self):
        await self.login()
        p = (await self.service.feed()).posts[0]
        liked = await self.service.mutate(p, "like")
        self.assertIn("app.bsky.feed.like/own-record", liked.like_uri)
        restored = await self.service.mutate(liked, "like")
        self.assertFalse(restored.like_uri)
        deletion = next(r for r in self.requests if r[0].endswith("deleteRecord"))
        self.assertEqual(deletion[1]["rkey"], "own-record")
        self.assertEqual(deletion[1]["collection"], "app.bsky.feed.like")
        reposted = await self.service.mutate(p, "repost")
        self.assertFalse((await self.service.mutate(reposted, "repost")).repost_uri)
        self.fail_response = ("com.atproto.repo.createRecord", 500)
        with self.assertRaises(AtProtocolError):
            await self.service.mutate(p, "like")
        self.assertFalse(p.like_uri)  # Immutable snapshot is rollback source.

    async def test_post_reply_quote_images_facets(self):
        await self.login()
        p = (await self.service.feed()).posts[0]
        from dataclasses import replace

        reply = replace(p, root=("at://root/post/1", CID))
        await self.service.send(
            "🌤️ https://example.invalid @alice.invalid #GNOME", reply=reply, quote=p
        )
        record = self.requests[-1][1]["record"]
        self.assertEqual(record["reply"]["root"]["uri"], "at://root/post/1")
        self.assertEqual(record["reply"]["parent"]["uri"], URI)
        self.assertEqual(record["embed"]["record"]["uri"], URI)
        self.assertEqual(len(record["facets"]), 3)
        path = Path(self.tmp.name) / "image.png"
        path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"test-only-mocked-image")
        await self.service.send("Image", [Attachment(str(path), "A test image")], quote=p)
        record = self.requests[-1][1]["record"]
        self.assertEqual(record["embed"]["media"]["images"][0]["alt"], "A test image")
        self.assertEqual(record["embed"]["$type"], "app.bsky.embed.recordWithMedia")
        with self.assertRaises(UserError):
            await self.service.send("a" * 301)
        with self.assertRaises(UserError):
            await self.service.send("", [Attachment(str(path), "")])
        path.unlink()
        with self.assertRaisesRegex(UserError, "no longer available"):
            await self.service.send("Kept image post", [Attachment(str(path), "Description kept")])

    async def test_untrusted_viewer_uris_cannot_choose_deletion_target(self):
        from dataclasses import replace

        await self.login()
        post = (await self.service.feed()).posts[0]
        author = Author("did:example:other", "other.invalid", "Other")
        for field, collection in (
            ("like_uri", "app.bsky.feed.like"),
            ("repost_uri", "app.bsky.feed.repost"),
            ("following", "app.bsky.graph.follow"),
            ("blocking", "app.bsky.graph.block"),
        ):

            async def act(uri, field=field):
                if field in ("like_uri", "repost_uri"):
                    return await self.service.mutate(
                        replace(post, **{field: uri}), "like" if field == "like_uri" else "repost"
                    )
                target = replace(author, **{field: uri})
                return (
                    await self.service.follow(target)
                    if field == "following"
                    else await self.service.moderate(target, "block")
                )

            prefix = f"at://{DID}/{collection}/"
            for uri in (
                f"at://{DID}/app.bsky.feed.post/valuable-post",
                f"at://did:example:other/{collection}/record",
                f"https://{DID}/{collection}/record",
                prefix,
                *(prefix + key for key in (".", "..", "a/b", "a?x", "a#x", "%61", "a" * 513)),
            ):
                with self.subTest(field=field, uri=uri):
                    count = len(self.requests)
                    with self.assertRaises(UserError):
                        await act(uri)
                    self.assertEqual(len(self.requests), count)
            await act(prefix + "valid_key:~.1-2")
            deletion = next(r for r in reversed(self.requests) if r[0].endswith("deleteRecord"))
            self.assertEqual(
                deletion[1],
                {
                    "repo": DID,
                    "collection": collection,
                    "rkey": "valid_key:~.1-2",
                    "swapRecord": CID,
                },
            )
            self.deletion_subject = (
                {"uri": URI + "-other", "cid": CID}
                if field in ("like_uri", "repost_uri")
                else "did:example:unrelated"
            )
            count = len(self.requests)
            with self.assertRaises(UserError):
                await act(prefix + "unrelated-record")
            self.assertEqual(len(self.requests), count + 1)
            self.assertTrue(self.requests[-1][0].endswith("getRecord"))
            del self.deletion_subject

    async def test_delete_post_checks_ownership_and_version_and_keeps_tombstone(self):
        from dataclasses import replace

        await self.login()
        post = (await self.service.feed()).posts[0]
        count = len(self.requests)
        for target in (
            replace(post, author=Author("did:example:other", "other.invalid", "Other")),
            replace(post, uri=URI.replace("app.bsky.feed.post", "app.bsky.feed.like")),
            replace(post, uri=URI + "/extra"),
        ):
            with self.assertRaises(UserError):
                await self.service.delete_post(target)
        self.assertEqual(len(self.requests), count)
        with self.assertRaisesRegex(UserError, "changed"):
            await self.service.delete_post(replace(post, cid="different"))
        result = await self.service.delete_post(post)
        self.assertTrue(result.unavailable)
        self.assertEqual(result.text, "")
        deletion = next(r for r in reversed(self.requests) if r[0].endswith("deleteRecord"))
        self.assertEqual(
            deletion[1],
            {"repo": DID, "collection": "app.bsky.feed.post", "rkey": "test", "swapRecord": CID},
        )
        # AppView can still return the old record after the PDS confirms deletion.
        self.assertTrue((await self.service.feed()).posts[0].unavailable)
        self.assertTrue((await self.service.thread(URI)).posts[0].unavailable)
        cached = await self.service.cached_post(URI)
        self.assertEqual(cached.text, "")
        self.assertTrue(cached.unavailable)

    async def test_delete_post_errors_are_not_retried_or_hidden(self):
        await self.login()
        post = (await self.service.feed()).posts[0]
        self.fail_response = ("com.atproto.repo.deleteRecord", 409)
        count = len(self.requests)
        with self.assertRaises(AtProtocolError):
            await self.service.delete_post(post)
        self.assertEqual(len(self.requests), count + 2)
        self.assertFalse((await self.service.cached_post(URI)).unavailable)
        self.fail_response = ("com.atproto.repo.getRecord", 400)
        with self.assertRaises(AtProtocolError):
            await self.service.delete_post(post)
        self.assertFalse((await self.service.cached_post(URI)).unavailable)
        self.fail_response = ("com.atproto.repo.getRecord", 400, "RecordNotFound")
        count = len(self.requests)
        self.assertTrue((await self.service.delete_post(post)).unavailable)
        self.assertEqual(len(self.requests), count + 1)

    async def test_delete_post_stays_confirmed_if_cache_scrubbing_fails(self):
        await self.login()
        page = await self.service.feed()
        post = page.posts[0]
        storage = self.service.storage
        with (
            patch.object(storage, "_scrub_deleted", side_effect=sqlite3.OperationalError),
            self.assertLogs("skyloom.storage", "WARNING"),
        ):
            result = await self.service.delete_post(post)
        self.assertTrue(result.unavailable)

        # A new Storage instance has no in-memory deletion state and the cached
        # payload has not been scrubbed. Every read still uses the durable marker.
        fresh = Storage(storage.base)
        self.assertTrue(fresh.cached(DID, "following").posts[0].unavailable)
        self.assertTrue(fresh.cached_page(DID, "following", None).posts[0].unavailable)
        self.assertTrue(fresh.cached_state(DID, "following").pager.posts[0].unavailable)
        self.assertTrue(fresh.cached_post(DID, URI).unavailable)
        self.assertTrue(fresh.reconcile_page(DID, page).posts[0].unavailable)

        count = len(self.requests)
        self.assertTrue((await self.service.delete_post(post)).unavailable)
        self.assertEqual(len(self.requests), count)

    async def test_failed_tombstone_insert_recovers_on_a_local_read(self):
        await self.login()
        post = (await self.service.feed()).posts[0]
        storage = self.service.storage
        with storage.connect(DID) as db:
            db.execute("""
                CREATE TRIGGER fail_tombstone BEFORE INSERT ON deleted_posts
                BEGIN SELECT RAISE(ABORT, 'simulated write failure'); END
                """)
        with self.assertLogs("skyloom.storage", "WARNING"):
            self.assertTrue((await self.service.delete_post(post)).unavailable)
        self.assertTrue(storage.cached_post(DID, URI).unavailable)
        with storage.connect(DID) as db:
            db.execute("DROP TRIGGER fail_tombstone")
        storage._next_deletion_flush[DID] = 0
        count = len(self.requests)
        self.assertTrue((await self.service.cached_post(URI)).unavailable)
        self.assertEqual(len(self.requests), count)
        self.assertTrue(Storage(storage.base).cached_post(DID, URI).unavailable)

    async def test_deleted_content_scrub_continues_past_malformed_cache_rows(self):
        await self.login()
        page = await self.service.feed()
        post = page.posts[0]
        quote = replace(post, uri=URI + "-quote", quote=post)
        outer = replace(post, uri=URI + "-outer", quote=quote)
        storage = self.service.storage
        with storage.connect(DID) as db:
            db.execute(
                "INSERT INTO feed_posts VALUES (?, ?, ?, ?)",
                ("broken", URI, "{" + URI, time.time()),
            )
        storage.cache(DID, "quoted", replace(page, posts=(outer,)))
        storage.put(DID, "feed:legacy", {"posts": [None, asdict(outer)]})
        self.assertTrue((await self.service.delete_post(post)).unavailable)
        with storage.connect(DID) as db:
            raw = db.execute(
                "SELECT value FROM feed_posts WHERE feed='quoted' AND uri=?", (outer.uri,)
            ).fetchone()[0]
        self.assertEqual(json.loads(raw)["quote"]["quote"]["text"], "")
        legacy = storage.get(DID, "feed:legacy")["posts"]
        self.assertEqual(legacy[1]["quote"]["quote"]["text"], "")

    async def test_unknown_mutation_cannot_fall_through_to_repost(self):
        await self.login()
        post = (await self.service.feed()).posts[0]
        count = len(self.requests)
        with self.assertRaises(UserError):
            await self.service.mutate(post, "unexpected")
        self.assertEqual(len(self.requests), count)

    async def test_unblock_uri_cannot_delete_a_post(self):
        await self.login()
        author = Author("did:example:other", "other.invalid", "Other", blocking=URI)
        count = len(self.requests)
        with self.assertRaises(UserError):
            await self.service.moderate(author, "block")
        self.assertEqual(len(self.requests), count)

    async def test_deletion_verification_failure_and_concurrent_change_are_not_retried(self):
        from dataclasses import replace

        await self.login()
        post = replace(
            (await self.service.feed()).posts[0],
            like_uri=f"at://{DID}/app.bsky.feed.like/own-record",
        )
        for method, status in (("getRecord", 500), ("deleteRecord", 409)):
            self.fail_response = ("com.atproto.repo." + method, status)
            count = len(self.requests)
            with self.subTest(method=method), self.assertRaises(AtProtocolError):
                await self.service.mutate(post, "like")
            methods = [r[0].rsplit(".", 1)[-1] for r in self.requests[count:]]
            self.assertEqual(
                methods, ["getRecord"] if method == "getRecord" else ["getRecord", "deleteRecord"]
            )
            self.assertTrue(post.like_uri)
        self.fail_response = ("com.atproto.repo.getRecord", 404)
        count = len(self.requests)
        self.assertFalse((await self.service.mutate(post, "like")).like_uri)
        self.assertEqual(len(self.requests), count + 1)

    async def test_session_discovered_http_endpoint_never_receives_tokens(self):
        session = self.session()
        session["didDoc"]["service"][0]["serviceEndpoint"] = "http://pds.invalid"
        self.session = lambda: session
        self.service.client_factory = lambda base_url: AsyncClient(
            base_url=base_url, request=Request(transport=httpx.MockTransport(self.handle))
        )
        # The SDK adopts the discovered endpoint before fetching the profile.
        with self.assertRaises(UserError):
            await self.login()
        self.assertEqual(len(self.requests), 1)
        self.assertTrue(self.requests[0][0].endswith("createSession"))

    async def test_search_notifications_follow_moderation(self):
        await self.login()
        self.assertTrue((await self.service.search("hi")).posts)
        self.assertEqual((await self.service.search("Alice", True))[0][0].did, DID)
        notices, _cursor, timestamp = await self.service.notifications()
        self.assertEqual(notices[0].subject, URI)
        self.assertEqual(await self.service.unread(), 1)
        await self.service.mark_seen(timestamp)
        self.assertEqual(self.requests[-1][1]["seenAt"], timestamp)
        a = Author("did:example:other", "other.invalid", "Other")
        followed = await self.service.follow(a)
        self.assertTrue(followed.following)
        self.assertFalse((await self.service.follow(followed)).following)
        await self.service.moderate(a, "mute")
        self.assertTrue(any(r[0].endswith("muteActor") for r in self.requests))
        await self.service.moderate(a, "block")
        self.assertTrue(
            any(r[1] and r[1].get("collection") == "app.bsky.graph.block" for r in self.requests)
        )

    async def test_offline_restore_and_refresh_persistence_retry(self):
        await self.login()
        await self.service.feed()
        self.fail_response = ("app.bsky.actor.getProfile", 500)
        self.assertEqual((await self.service.restore()).did, DID)
        self.assertTrue((await self.service.cached("following")).posts)
        self.fail_response = None
        self.secrets.locked = True
        self.service.client._session.access_jwt = jwt(exp=int(time.time()) - 10)
        with self.assertRaises(KeyringError):
            await self.service.feed()
        with self.assertRaises(KeyringError):
            await self.service.feed()
        self.secrets.locked = False
        self.assertTrue((await self.service.feed()).posts)
        self.assertIsNone(self.service.persist_error)

    async def test_restart_restores_selected_feed_only_when_still_in_saved_choices(self):
        await self.login()
        selected = "at://did:example:feed/app.bsky.feed.generator/invented"
        self.service.storage.put(
            DID, "feed-options", [("following", "Following"), (selected, "Invented")]
        )
        await self.service.save_active_feed(selected, self.service.account)
        await self.service.restore()
        self.assertEqual(self.service.reading_feed, selected)
        self.assertEqual(self.service.reading_choices[1], (selected, "Invented"))
        self.service.storage.put(DID, "feed-options", [("following", "Following")])
        await self.service.restore()
        self.assertEqual(self.service.reading_feed, "following")

    async def test_old_account_checkpoint_cannot_recreate_data_after_sign_out(self):
        from skyloom.domain import Pager
        from skyloom.feed_state import Bookmark

        await self.login()
        old_account = self.service.account
        page = await self.service.feed(cursor="invented-cursor")
        self.assertEqual(
            (await self.service.cached_page("following", "invented-cursor")).posts, page.posts
        )
        pager = Pager(list(page.posts), page.cursor)
        bookmark = Bookmark(page.posts[0].uri, -12)
        await self.service.save_feed_state("following", pager, bookmark, old_account)
        self.assertEqual((await self.service.cached_state("following")).bookmark, bookmark)
        await self.service.sign_out()
        await self.service.save_feed_state("following", pager, bookmark, old_account)
        self.assertFalse(self.service.storage.cached_state(DID, "following").pager.posts)
        await self.login()
        await self.service.save_feed_state("following", pager, bookmark, old_account)
        self.assertFalse((await self.service.cached_state("following")).pager.posts)

    async def test_draft_serialization_and_discovery(self):
        await self.login()
        value = {"text": "Kept draft", "attachments": [], "reply": None, "quote": None}
        await asyncio.gather(
            *(self.service.draft_save("new", {**value, "text": str(i)}) for i in range(8))
        )
        self.assertEqual((await self.service.draft_get("new"))["text"], "7")
        self.assertEqual((await self.service.drafts())[0][0], "new")
        await self.service.draft_save("new", {})
        self.assertEqual(await self.service.drafts(), [])

    async def test_errors_are_safe_and_cancellable(self):
        await self.login()
        for status, word in [
            (401, "session"),
            (403, "permitted"),
            (429, "limiting"),
            (500, "connection"),
        ]:
            self.fail_response = ("app.bsky.feed.getTimeline", status)
            with self.assertRaises(AtProtocolError) as caught:
                await self.service.feed()
            text = message(caught.exception)
            self.assertIn(word, text)
            self.assertNotIn("Sensitive", text)
        self.assertNotIn("token", message(RuntimeError("token")))
        with self.assertRaises(UserError):
            await self.service.sign_in("x", "test", "http://insecure.invalid")

    async def test_invalid_custom_servers_rejected_before_client_replacement(self):
        original = self.service.client
        for server in (
            "https://@pds.invalid",
            "https://[malformed",
            "https://pds.invalid:bad",
            "https://pds.invalid?",
            "https://pds.invalid#",
            "https://pds.invalid\n/",
        ):
            with self.subTest(server=server), self.assertRaisesRegex(UserError, "HTTPS"):
                await self.service.sign_in("x", "test", server)
            self.assertIs(self.service.client, original)

    async def test_moderation_success_never_depends_on_profile_read(self):
        await self.login()
        author = Author("did:example:other", "other.invalid", "Other")
        self.fail_response = ("app.bsky.actor.getProfile", 503)
        muted = await self.service.moderate(author, "mute")
        self.assertTrue(muted.muted)
        self.assertFalse((await self.service.moderate(muted, "mute")).muted)
        blocked = await self.service.moderate(author, "block")
        self.assertTrue(blocked.blocking.startswith(f"at://{DID}/app.bsky.graph.block/"))
        self.assertFalse((await self.service.moderate(blocked, "block")).blocking)

    async def test_relationships_survive_stale_profiles_and_failed_write_does_not_override(self):
        await self.login()
        author = await self.service.profile(DID)
        followed = await self.service.follow(author)
        self.assertEqual((await self.service.profile(DID)).following, followed.following)
        muted = await self.service.moderate(author, "mute")
        self.assertTrue((await self.service.profile(DID)).muted)
        self.fail_response = ("app.bsky.graph.unmuteActor", 503)
        with self.assertRaises(AtProtocolError):
            await self.service.moderate(muted, "mute")
        self.fail_response = None
        self.assertTrue((await self.service.profile(DID)).muted)
        # An explicit reversal replaces the confirmed state.
        self.deletion_subject = DID
        await self.service.follow(followed)
        self.assertFalse((await self.service.profile(DID)).following)

    async def test_reactions_survive_feed_profile_search_thread_and_cache_reads(self):
        await self.login()
        post = (await self.service.feed()).posts[0]
        liked = await self.service.mutate(post, "like")
        reposted = await self.service.mutate(liked, "repost")
        for page in (
            await self.service.feed(),
            await self.service.author_feed(DID),
            await self.service.search("Invented"),
            await self.service.thread(URI),
        ):
            self.assertEqual(page.posts[0].like_uri, liked.like_uri)
            self.assertEqual(page.posts[0].repost_uri, reposted.repost_uri)
        self.assertEqual((await self.service.cached("following")).posts[0].like_uri, liked.like_uri)
        await self.service.mutate(reposted, "like")
        self.assertFalse((await self.service.feed()).posts[0].like_uri)
        self.assertEqual((await self.service.feed()).posts[0].repost_uri, reposted.repost_uri)

    async def test_new_session_same_did_and_expiry_discard_confirmations(self):
        await self.login()
        now = [0]
        self.service._confirmed = ConfirmedChanges(self.service.account, clock=lambda: now[0])
        author = await self.service.profile(DID)
        await self.service.follow(author)
        now[0] = 121
        self.assertFalse((await self.service.profile(DID)).following)
        await self.service.follow(author)
        self.service.account = replace(self.service.account)
        self.assertFalse((await self.service.profile(DID)).following)

    async def test_stale_positive_badge_is_checked_against_visible_notifications(self):
        await self.login()
        self.notice_read = True
        self.assertEqual(await self.service.unread(), 0)
        self.notice_read = False
        self.assertEqual(await self.service.unread(), 1)

    async def test_seen_marker_preserves_new_notifications_and_uses_cutoff_query(self):
        await self.login()
        await self.service.mark_seen("2026-10-26T10:00:00Z")
        self.assertTrue((await self.service.notifications())[0][0].read)
        self.assertEqual(await self.service.unread(), 0)
        self.assertEqual(self.requests[-2][2]["seenAt"], "2026-10-26T10:00:00Z")
        self.service.confirmed().remember("notification", "seen", timestamp="2026-10-26T09:59:00Z")
        self.assertFalse((await self.service.notifications())[0][0].read)

    async def test_successful_publish_visible_until_indexing_without_duplicates_or_filter_leak(
        self,
    ):
        await self.login()
        result = await self.service.send("Invented newly published post")
        feed = await self.service.feed()
        own = next(p for p in feed.posts if p.uri == result.uri)
        self.assertEqual((own.cid, own.text), (result.cid, "Invented newly published post"))
        self.assertEqual((await self.service.author_feed(DID)).posts[0].uri, result.uri)
        self.assertFalse(
            any(
                p.uri == result.uri
                for p in (await self.service.author_feed("did:example:other")).posts
            )
        )
        self.assertFalse(
            any(p.uri == result.uri for p in (await self.service.feed(cursor="page-2")).posts)
        )
        self.assertFalse(
            any(
                p.uri == result.uri
                for p in (await self.service.author_feed(DID, feed_filter="posts_with_media")).posts
            )
        )
        self.post = {**self.post, "uri": result.uri, "cid": result.cid}
        indexed = await self.service.feed()
        self.assertEqual(sum(p.uri == result.uri for p in indexed.posts), 1)
        self.assertEqual(indexed.posts[0].text, "Hi 🌤️")

    async def test_reply_is_visible_in_parent_thread_but_not_posts_only(self):
        await self.login()
        parent = (await self.service.thread(URI)).posts[0]
        result = await self.service.send("Invented reply", reply=parent)
        thread = await self.service.thread(URI)
        own = next(p for p in thread.posts if p.uri == result.uri)
        self.assertEqual(own.parent, (parent.uri, parent.cid))
        self.assertIn((result.uri, URI), thread.edges)
        self.assertFalse(
            any(
                p.uri == result.uri
                for p in (await self.service.author_feed(DID, feed_filter="posts_no_replies")).posts
            )
        )
        self.assertTrue(
            any(
                p.uri == result.uri
                for p in (
                    await self.service.author_feed(DID, feed_filter="posts_with_replies")
                ).posts
            )
        )

    async def test_failed_publish_never_adds_a_post(self):
        await self.login()
        self.fail_response = ("com.atproto.repo.createRecord", 503)
        with self.assertRaises(AtProtocolError):
            await self.service.send("Invented failed post")
        self.assertFalse(self.service.confirmed().published())

    async def test_published_post_deletion_and_direct_not_found_do_not_resurrect(self):
        await self.login()
        result = await self.service.send("Invented own post")
        self.thread_response = {
            "thread": {
                "$type": "app.bsky.feed.defs#notFoundPost",
                "uri": result.uri,
                "notFound": True,
            }
        }
        own = (await self.service.thread(result.uri)).posts[0]
        self.assertEqual(own.text, "Invented own post")
        self.assertEqual(own.context, "Selected post")
        self.fail_response = ("app.bsky.feed.getPostThread", 404)
        self.assertEqual((await self.service.thread(result.uri)).posts[0].uri, result.uri)
        self.fail_response = None
        await self.service.delete_post(own)
        self.assertFalse(self.service.confirmed().published())
        self.assertFalse(any(p.uri == result.uri for p in (await self.service.feed()).posts))

    async def test_pending_quote_and_image_keep_real_identity_media_and_facets(self):
        await self.login()
        quoted = (await self.service.feed()).posts[0]
        path = Path(self.tmp.name) / "prepared.png"
        path.write_bytes(b"\x89PNG" + b"invented fixture")
        result = await self.service.send(
            "An invented @alice.invalid quote",
            (Attachment(str(path), "Invented image description"),),
            quote=quoted,
        )
        own = next(p for p in (await self.service.feed()).posts if p.uri == result.uri)
        self.assertEqual(own.quote.uri, quoted.uri)
        self.assertEqual(own.images[0].url, str(path))
        self.assertTrue(own.images[0].local)
        self.assertEqual(own.images[0].alt, "Invented image description")
        self.assertEqual(own.facets[0]["features"][0]["did"], DID)

    async def test_post_image_read_is_bounded_before_upload(self):
        from io import BytesIO

        await self.login()
        path = "invented-prepared.png"
        source = BytesIO(b"\x89PNG" + b"x" * 1_000_000)
        self.requests.clear()
        with (
            patch("skyloom.service.Path") as image,
            patch.object(source, "read", wraps=source.read) as read,
            self.assertRaisesRegex(UserError, "larger than 1 MB"),
        ):
            image.return_value.open.return_value = source
            await self.service.send("Invented oversized image", (Attachment(path, "Image"),))
        image.assert_called_once_with(path)
        image.return_value.open.assert_called_once_with("rb")
        read.assert_called_once_with(1_000_001)
        self.assertEqual(self.requests, [])

    async def test_failed_seen_marker_keeps_previous_cutoff_and_newer_seen_cannot_regress(self):
        await self.login()
        await self.service.mark_seen("2026-11-14T10:00:00Z")
        await self.service.mark_seen("2026-11-14T09:00:00Z")
        self.assertEqual(self.requests[-1][1]["seenAt"], "2026-11-14T10:00:00Z")
        self.fail_response = ("app.bsky.notification.updateSeen", 503)
        with self.assertRaises(AtProtocolError):
            await self.service.mark_seen("2026-11-14T11:00:00Z")
        self.fail_response = None
        self.assertEqual(await self.service.unread(), 0)
        self.assertEqual(self.requests[-2][2]["seenAt"], "2026-11-14T10:00:00Z")


class CooldownTests(unittest.IsolatedAsyncioTestCase):
    async def test_procedure_redirects_cannot_leave_origin(self):
        for status in (301, 302, 303, 307, 308):
            for location in ("https://other.invalid/end", "https://pds.invalid:8443/end"):
                with self.subTest(status=status, location=location):
                    calls = []

                    def handler(request, status=status, location=location, calls=calls):
                        calls.append(request)
                        if request.url.path == "/start":
                            return httpx.Response(status, headers={"Location": "/middle"})
                        if request.url.path == "/middle":
                            return httpx.Response(307, headers={"Location": location})
                        return httpx.Response(200, json={"ok": True})

                    request = Request(transport=httpx.MockTransport(handler))
                    try:
                        with self.assertRaisesRegex(UserError, "redirected.*different origin"):
                            await request.post(
                                "https://pds.invalid/start", json={"fixture": "body"}
                            )
                        self.assertEqual([r.url.path for r in calls], ["/start", "/middle"])
                    finally:
                        await request.close()

    async def test_cloned_request_keeps_hooks_timeout_and_cross_origin_reads(self):
        urls, requests = [], []

        async def installed_hook(request):
            urls.append(request.url)

        def handler(request):
            requests.append(request)
            if request.url.host == "pds.invalid":
                return httpx.Response(307, headers={"Location": "https://other.invalid/end"})
            return httpx.Response(200, json={"ok": True})

        original = Request(
            timeout=12,
            event_hooks={"request": [installed_hook]},
            transport=httpx.MockTransport(handler),
        )
        clone = original.clone()
        try:
            await clone.get(
                "https://pds.invalid/start", headers={"Authorization": "Bearer fixture"}
            )
            self.assertEqual(urls, [request.url for request in requests])
            self.assertEqual([r.url.host for r in requests], ["pds.invalid", "other.invalid"])
            self.assertEqual([r.extensions["timeout"]["read"] for r in requests], [12, 12])
            self.assertNotIn("Authorization", requests[-1].headers)
            with self.assertRaisesRegex(UserError, "redirected.*different origin"):
                await clone.post("https://pds.invalid/start", json={"fixture": "body"})
            self.assertEqual(len(requests), 3)
        finally:
            await clone.close()
            await original.close()

    async def test_redirects_cannot_send_signin_body_over_http(self):
        for status in (301, 302, 303, 307, 308):
            calls = []

            def handler(request, status=status, calls=calls):
                calls.append(request)
                if request.url.scheme == "https":
                    return httpx.Response(status, headers={"Location": "http://pds.invalid/next"})
                return httpx.Response(200, json={"ok": True})

            request = Request(transport=httpx.MockTransport(handler))
            try:
                with self.subTest(status=status), self.assertRaises(UserError):
                    await request.post(
                        "https://pds.invalid/session", data={"password": "test-only-never-valid"}
                    )
                self.assertEqual(len(calls), 1)
                self.assertEqual(calls[0].url.scheme, "https")
            finally:
                await request.close()

    async def test_https_redirects_still_work_and_direct_http_is_blocked(self):
        calls = []

        def handler(request):
            calls.append(request)
            if request.url.path == "/start":
                return httpx.Response(307, headers={"Location": "https://pds.invalid:443/end"})
            return httpx.Response(200, json={"ok": True})

        request = Request(transport=httpx.MockTransport(handler))
        try:
            await request.post("https://pds.invalid/start", data={"fixture": "body"})
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[0].content, calls[1].content)
            for url in ("http://pds.invalid/start", "https://user:pass@pds.invalid/start"):
                with self.subTest(url=url), self.assertRaises(UserError):
                    await request.get(url)
            self.assertEqual(len(calls), 2)
        finally:
            await request.close()

    async def test_login_replacement_preserves_cooldown(self):
        calls = []

        def handler(req):
            calls.append(req)
            return httpx.Response(
                429, json={"error": "RateLimitExceeded"}, headers={"Retry-After": "90"}
            )

        def factory(base_url="https://pds.invalid"):
            return AsyncClient(
                base_url=base_url, request=Request(transport=httpx.MockTransport(handler))
            )

        service = Service(client=factory(), client_factory=factory, secrets=Secrets())
        try:
            with self.assertRaises(RateLimitExceededError):
                await service.sign_in(
                    "alice.invalid", "test-only-never-valid", "https://pds.invalid"
                )
            with self.assertRaises(UserError):
                await service.sign_in(
                    "alice.invalid", "test-only-never-valid", "https://pds.invalid"
                )
            self.assertEqual(len(calls), 1)
        finally:
            await service.close()

    async def test_retry_after_blocks_repeated_requests(self):
        calls = []

        def handler(req):
            calls.append(req)
            return httpx.Response(
                429, json={"error": "RateLimitExceeded"}, headers={"Retry-After": "90"}
            )

        r = Request(transport=httpx.MockTransport(handler))
        try:
            with self.assertRaises(RateLimitExceededError):
                await r.get("https://pds.invalid/xrpc/test")
            with self.assertRaises(UserError):
                await r.get("https://pds.invalid/xrpc/test")
            self.assertEqual(len(calls), 1)
        finally:
            await r.close()
