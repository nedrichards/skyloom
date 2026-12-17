"""Rendered startup states with synthetic async session lookup, never a real keyring."""

import asyncio
import unittest
from unittest.mock import patch

from gtk_support import DISPLAY, settle
from startup_fixture import StartupFixture

if DISPLAY:
    from gi.repository import Adw, Gio, Gtk


@unittest.skipUnless(DISPLAY, "GNOME GTK display required")
class StartupTests(StartupFixture, unittest.TestCase):
    def test_visible_media_deferred_by_worker_capacity_loads_when_a_slot_opens(self):
        from dataclasses import replace

        from skyloom.domain import Media
        from skyloom.widgets import PreviewTexture
        from skyloom.worker import MAX_AUTOMATIC_MEDIA

        async def pending():
            await asyncio.Event().wait()

        blockers = [
            self.app.worker.submit(pending(), automatic_media=True)
            for _ in range(MAX_AUTOMATIC_MEDIA)
        ]
        service = self.app.service
        service.posts[0] = replace(
            service.posts[0], images=(Media("demo-landscape", "Invented landscape", local=True),)
        )
        self.open(self.restored_account)
        self.window.is_active = lambda: True
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.wait(lambda: self.window.feed_views["following"].media_deferred)
        view = self.window.feed_views["following"]
        request = next(
            request
            for request in view.pending_media
            if isinstance(request.widget, PreviewTexture) and request.widget.get_mapped()
        )
        self.assertFalse(request.active)
        for blocker in blockers:
            blocker.cancel()
        self.wait(lambda: request.widget.get_paintable() is not None)
        self.assertTrue(request.active)

    def test_failed_feed_head_jump_offers_retry_at_the_reading_position(self):
        from dataclasses import replace

        from skyloom.errors import UserError

        service = self.app.service
        first = service.posts[0]
        service.posts = [replace(first, uri=f"{first.uri}-{i}") for i in range(40)]
        original = service.feed
        attempts = []

        async def feed(feed_id, cursor=None):
            attempts.append((feed_id, cursor))
            if len(attempts) == 1:
                raise UserError("Invented feed timeout")
            return await original(feed_id, cursor)

        self.app.settings.set_boolean("load-images", False)
        service.feed = feed
        self.open(self.restored_account)
        self.window.is_active = lambda: True
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.wait(lambda: not self.window.startup_pending and not self.window.page_requests)
        view = self.window.feed_view()
        adjustment = view.scroll.get_vadjustment()
        self.wait(lambda: adjustment.get_upper() > adjustment.get_page_size() + 2500)
        adjustment.set_value(2500)
        self.assertTrue(settle(self.window, ready=lambda: not view.interaction.at_top()))
        position = adjustment.get_value()

        self.assertTrue(self.window.interactions.top())
        self.wait(lambda: view.feed.refresh_error is not None)
        toast = view.feed.refresh_error
        self.assertIn("Invented feed timeout", toast.get_title())
        self.assertEqual(toast.get_button_label(), "Try again")
        self.assertAlmostEqual(adjustment.get_value(), position, delta=1)
        self.assertEqual(len(attempts), 1)

        toast.emit("button-clicked")
        self.wait(lambda: not view.paging.busy and view.interaction.at_top())
        self.assertIsNone(view.feed.refresh_error)
        self.assertEqual(attempts, [("following", None), ("following", None)])

    def test_notifications_map_with_auto_refresh_and_stale_count(self):
        from skyloom.refresh import Connection

        self.open(self.restored_account)
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.wait(lambda: not self.app.worker.pending)
        self.window.is_active = lambda: True
        self.window.interactions.connection = Connection()
        self.app.settings.set_boolean("auto-refresh", True)
        self.app.service.seen = True
        self.window.unread_received(1)
        with patch("sys.excepthook") as errors:
            self.window.notifications()
            page = self.window.nav.get_visible_page()
            view = next(v for v in self.window.views if v.is_ancestor(page))
            self.wait(lambda: view.get_mapped() and view.model.get_n_items() > 0)
            errors.assert_not_called()
        self.assertEqual(self.window.notification_label.get_label(), "Notifications")

    def test_staged_notifications_apply_the_confirmed_seen_cutoff(self):
        from dataclasses import replace

        from skyloom.domain import Notice
        from skyloom.widgets import list_children

        old = Notice(
            self.account,
            "like",
            "at://did:example:notice/old",
            "",
            False,
            "2026-11-08T10:00:00Z",
        )
        new = replace(old, uri="at://did:example:notice/new", indexed_at="2026-11-08T12:00:01Z")
        cutoff = "2026-11-08T12:00:00Z"
        snapshot = [(old,)]

        async def notifications(_cursor):
            return snapshot[-1], None, cutoff

        self.app.service.notifications = notifications
        self.open(self.restored_account)
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.wait(lambda: not self.window.page_requests)
        self.window.notifications()
        page = self.window.nav.get_visible_page()
        view = next(v for v in self.window.views if v.is_ancestor(page))
        self.wait(lambda: not self.window.page_requests and view.model.get_n_items() == 1)
        snapshot.append((new, old))
        self.assertTrue(view.auto_refresh())
        self.wait(lambda: view.pending_update is not None)

        def walk(widget):
            yield widget
            for child in list_children(widget):
                yield from walk(child)

        mark = next(
            widget
            for widget in walk(page)
            if isinstance(widget, Gtk.Button)
            and widget.get_tooltip_text() == "Mark all notifications as seen"
        )
        self.assertEqual(mark.get_icon_name(), "object-select-symbolic")
        filters = next(widget for widget in walk(page) if isinstance(widget, Gtk.DropDown))
        filters.set_selected(1)
        self.assertEqual(view.model.get_n_items(), 0)
        filters.set_selected(2)
        self.assertEqual(view.model.get_n_items(), 1)
        mark.emit("clicked")
        self.wait(lambda: view.model.get_n_items() == 0)
        self.assertEqual(view.paging.message, "No unread notifications.")
        self.assertTrue(view.apply_update())
        self.assertEqual(view.model.get_n_items(), 1)
        self.assertEqual(view.model.get_item(0).post.uri, new.uri)
        filters.set_selected(1)
        self.assertEqual(view.model.get_item(0).post.uri, old.uri)
        filters.set_selected(0)
        self.assertEqual(
            [view.model.get_item(i).post.read for i in range(view.model.get_n_items())],
            [False, True],
        )

    def test_feed_renders_under_title_before_selector_and_metadata(self):
        from threading import Event

        release = Event()
        self.addCleanup(release.set)
        original = self.app.service.feed
        metadata = []

        async def delayed_feed(*args, **kwargs):
            await asyncio.to_thread(release.wait)
            return await original(*args, **kwargs)

        async def feeds():
            metadata.append("feeds")
            return [("following", "Following")]

        self.app.service.feed = delayed_feed
        self.app.service.feeds = feeds
        self.open(self.restored_account)
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.assertTrue(self.window.home_loading.get_visible())
        self.assertTrue(self.window.home_spinner.get_spinning())
        self.assertEqual(self.window.home_content.get_visible_child_name(), "loading")
        self.assertFalse(self.window.home_box.get_mapped())
        self.assertEqual(self.window.home_title.get_visible_child_name(), "title")
        self.assertEqual(metadata, [])
        rendered = []

        def frame(*_args):
            window = self.window
            if window.pagers[window.feed_id].posts:
                rendered.append(window.home_title.get_visible_child_name())
            return True

        tick = self.window.add_tick_callback(frame)
        try:
            release.set()
            self.wait(lambda: self.window.home_title.get_visible_child_name() == "feeds")
            self.wait(lambda: bool(metadata))
            self.assertIn("title", rendered)
            self.assertFalse(self.window.home_loading.get_visible())
            self.assertFalse(self.window.home_spinner.get_spinning())
            self.assertEqual(self.window.home_content.get_visible_child_name(), "feed")
            self.assertTrue(self.window.home_box.get_mapped())
        finally:
            self.window.remove_tick_callback(tick)

    def test_metadata_failure_identifies_request_and_retry_recovers(self):
        self.open(self.restored_account)
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.wait(lambda: self.window.home_title.get_visible_child_name() == "feeds")
        self.wait(lambda: not self.app.worker.pending)
        toasts = []

        async def unavailable():
            raise RuntimeError("Invented transport failure")

        async def recovered():
            return 7

        self.app.service.unread = unavailable
        with patch.object(self.window.overlay, "add_toast", toasts.append):
            self.window.load_metadata()
            self.wait(lambda: bool(toasts))
            self.assertIn("notification count", toasts[0].get_title())
            self.assertEqual(toasts[0].get_button_label(), "Retry")
            self.app.service.unread = recovered
            toasts[0].emit("button-clicked")
            self.wait(lambda: self.window.notification_label.get_label() == "Notifications (7)")

    def test_branch_completion_preserves_reading_after_scroll_during_request(self):
        from dataclasses import replace
        from threading import Event

        from test_conversation import node

        from skyloom.conversation import ThreadPage
        from skyloom.domain import post_from

        self.app.settings.set_boolean("load-images", False)
        self.open(self.restored_account)
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.wait(lambda: not self.window.page_requests)
        window = self.window
        window.is_active = lambda: False  # Only explicit fixture requests are allowed.
        root = post_from(node("cold-root")["post"])
        posts = [root] + [
            replace(
                root,
                uri=root.uri + f"-{n:03}",
                text=f"Invented message {n}. " * 8,
                parent=(root.uri, "cid"),
                created=f"2026-11-08T12:{n // 60:02}:{n % 60:02}Z",
            )
            for n in range(80)
        ]
        branch = posts[40]
        reply = replace(posts[-1], uri=root.uri + "-new-reply", parent=(branch.uri, "cid"))
        started, release = Event(), Event()
        self.addCleanup(release.set)

        async def thread(uri, **kwargs):
            if uri == root.uri:
                return ThreadPage(tuple(posts), branches=(branch.uri,))
            started.set()
            await asyncio.to_thread(release.wait)
            return ThreadPage((branch, reply))

        self.app.service.thread = thread
        window.thread(root.uri)
        self.wait(lambda: not window.page_requests)
        view = window.nav.get_visible_page().content_view
        self.assertTrue(settle(window, ready=lambda: view.position_tick is None))
        self.assertFalse(branch.author.following)
        view.load(branch=branch.uri)
        self.wait(started.is_set)
        view.interaction.move("last")

        def past_branch():
            place = view.interaction.capture()
            return (
                view.position_tick is None
                and place is not None
                and view.entries[place.key][0] > view.entries[branch.uri][0]
            )

        self.assertTrue(settle(window, ready=past_branch))
        reading = view.interaction.capture()
        release.set()
        self.wait(lambda: not window.page_requests)
        self.assertTrue(settle(window, ready=lambda: view.position_tick is None))
        self.assertIn(reply.uri, view.entries)
        actual = view.interaction.capture()
        self.assertEqual(actual.key, reading.key)
        self.assertAlmostEqual(actual.offset, reading.offset, delta=3)

    def test_thread_lookahead_renews_only_after_reading_progress(self):
        from dataclasses import replace
        from types import SimpleNamespace

        from test_conversation import node

        from skyloom.conversation import Continuation, ThreadPage
        from skyloom.domain import Post, post_from

        self.app.settings.set_boolean("load-images", False)
        self.open(self.restored_account)
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.wait(lambda: not self.window.page_requests)
        window = self.window
        window.is_active = lambda: False
        root = post_from(node("lookahead-root")["post"])
        posts = [root] + [
            replace(root, uri=root.uri + f"-{n}", parent=(root.uri, "cid")) for n in range(8)
        ]
        calls = []

        async def thread(uri, **kwargs):
            calls.append(uri)
            if uri == root.uri:
                return ThreadPage(tuple(posts), branches=tuple(post.uri for post in posts[1:]))
            return ThreadPage((next(post for post in posts if post.uri == uri),))

        self.app.service.thread = thread
        window.thread(root.uri)
        self.wait(lambda: not window.page_requests)
        view = window.nav.get_visible_page().content_view
        self.assertTrue(settle(window, ready=lambda: view.position_tick is None))
        marker = [root]
        lookahead_y = [1200]

        def visible(margin=0):
            rows = [(0, SimpleNamespace(_value=marker[0]))]
            if margin and view.state.next_branch:
                rows.append(
                    (lookahead_y[0], SimpleNamespace(_value=Continuation(view.state.next_branch)))
                )
            return rows

        original = view.interaction.visible_rows
        view.interaction.visible_rows = visible
        self.addCleanup(setattr, view.interaction, "visible_rows", original)
        original_restore = view.interaction.restore
        view.interaction.restore = lambda _place, **_kwargs: (
            True
        )  # Synthetic viewport tests request policy only.
        self.addCleanup(setattr, view.interaction, "restore", original_restore)
        for _ in range(3):
            self.assertTrue(view.check_start())
            self.wait(lambda: not window.page_requests)
        self.assertFalse(view.check_start())
        self.assertEqual(len(calls), 4)
        marker[0] = posts[-1]  # A different first visible post replenishes the budget.
        self.assertIsInstance(marker[0], Post)
        lookahead_y[0] = -200  # Behind a downward-moving reader: do not insert there.
        self.assertFalse(view.check_start())
        self.assertEqual(len(calls), 4)
        lookahead_y[0] = 1200
        self.assertTrue(view.check_start())
        self.wait(lambda: not window.page_requests)
        self.assertEqual(len(calls), 5)
        marker[0] = posts[3]
        lookahead_y[0] = -200  # Reading upwards: the same upper margin is now ahead.
        self.assertTrue(view.check_start())
        self.wait(lambda: not window.page_requests)
        self.assertEqual(len(calls), 6)

    def test_home_prefetch_enriches_visible_posts_and_opening_reuses_snapshot(self):
        from test_conversation import node

        from skyloom.conversation import ThreadPage
        from skyloom.domain import post_from

        self.open(self.restored_account)
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.wait(lambda: not self.window.page_requests)
        window = self.window
        window.is_active = lambda: True
        root_node = node("prefetch-root", reply_count=1)
        root = post_from(root_node["post"])
        child = post_from(node("prefetch-child", root_node)["post"])
        calls = []

        async def thread(uri, **_kwargs):
            calls.append(uri)
            return ThreadPage((root, child))

        self.app.service.thread = thread
        view = window.feed_views["following"]
        view.set_posts([root])
        view.list.grab_focus()
        view.queue_check()
        self.wait(lambda: window.thread_cache.get(child.uri) is not None)
        self.assertEqual(calls, [root.uri])
        self.assertEqual(view.model.get_n_items(), 1)
        self.assertEqual(window.post_positions.context.positions[root.uri], (1, 2, False))
        window.thread(child.uri)
        self.wait(lambda: window.nav.get_visible_page().get_title() == "Conversation")
        self.wait(lambda: not window.page_requests)
        conversation = window.nav.get_visible_page().content_view
        self.assertEqual([post.uri for post in conversation.state.posts], [root.uri, child.uri])
        self.assertEqual(conversation.state.anchor, child.uri)
        self.assertEqual(calls, [root.uri])

    def test_opening_cached_ancestor_fetches_its_own_replies_and_preserves_sibling(self):
        from test_conversation import node

        from skyloom.conversation import ThreadPage, thread_from
        from skyloom.domain import post_from

        self.open(self.restored_account)
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.wait(lambda: not self.window.page_requests)
        window = self.window
        window.is_active = lambda: False
        root_node = node("ancestor-root", reply_count=2)
        child_node = node("ancestor-child", root_node)
        root = post_from(root_node["post"])
        child = post_from(child_node["post"])
        sibling = post_from(node("ancestor-sibling", root_node)["post"])
        window.thread_cache.put(child.uri, thread_from(child_node))
        window.feed_views["following"].set_posts([root, child])
        calls = []

        async def thread(uri, **_kwargs):
            calls.append(uri)
            return ThreadPage((root, child, sibling))

        self.app.service.thread = thread
        window.thread(root.uri)
        self.wait(lambda: window.nav.get_visible_page().get_title() == "Conversation")
        self.wait(lambda: not window.page_requests)
        state = window.nav.get_visible_page().content_view.state
        self.assertEqual(calls, [root.uri])
        self.assertEqual(state.anchor, root.uri)
        self.assertEqual({post.uri for post in state.posts}, {root.uri, child.uri, sibling.uri})

    def test_cached_child_keeps_original_fetch_identity_and_unloaded_replies(self):
        from test_conversation import node

        from skyloom.conversation import ThreadPage
        from skyloom.domain import post_from

        self.open(self.restored_account)
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.wait(lambda: not self.window.page_requests)
        window = self.window
        window.is_active = lambda: False
        root_node = node("cached-root", reply_count=1)
        root = post_from(root_node["post"])
        child = post_from(node("cached-child", root_node, reply_count=1)["post"])
        window.thread_cache.put(root.uri, ThreadPage((root, child), branches=(child.uri,)))
        window.feed_views["following"].set_posts([root, child])
        window.thread(child.uri)
        self.wait(lambda: window.nav.get_visible_page().get_title() == "Conversation")
        self.wait(lambda: not window.page_requests)
        state = window.nav.get_visible_page().content_view.state
        self.assertEqual(state.anchor, child.uri)
        self.assertEqual(state.fetched, {root.uri})
        self.assertEqual(state.branches, [child.uri])
        self.assertFalse(state.unavailable)

    def test_opening_cached_descendant_does_not_renew_snapshot_freshness(self):
        from unittest.mock import Mock

        from test_conversation import node

        from skyloom.conversation import ThreadPage
        from skyloom.domain import post_from

        self.open(self.restored_account)
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.wait(lambda: not self.window.page_requests)
        window = self.window
        window.is_active = lambda: False
        clock = Mock(return_value=1000)
        window.thread_cache.clock = clock
        root_node = node("expiring-root", reply_count=1)
        root = post_from(root_node["post"])
        child = post_from(node("expiring-child", root_node)["post"])
        window.thread_cache.pages.clear()
        window.thread_cache.put(root.uri, ThreadPage((root, child)))
        window.feed_views["following"].set_posts([root, child])
        clock.return_value = 1110
        window.thread(child.uri)
        self.wait(lambda: window.nav.get_visible_page().get_title() == "Conversation")
        self.wait(lambda: not window.page_requests)
        self.assertEqual(len(window.thread_cache.pages), 1)
        snapshot = window.thread_cache.get_snapshot(child.uri)
        self.assertEqual(snapshot.created, 1000)
        self.assertEqual(snapshot.anchor, root.uri)
        clock.return_value = 1121
        self.assertIsNone(window.thread_cache.get(child.uri))

    def test_opening_prefetched_post_preserves_latest_local_reactions(self):
        from dataclasses import replace

        from test_conversation import node

        from skyloom.conversation import ThreadPage
        from skyloom.domain import post_from

        self.open(self.restored_account)
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.wait(lambda: not self.window.page_requests)
        window = self.window
        window.is_active = lambda: False
        root_node = node("reaction-root", reply_count=1)
        root = post_from(root_node["post"])
        child = post_from(node("reaction-child", root_node)["post"])
        window.thread_cache.put(root.uri, ThreadPage((root, child)))
        window.feed_views["following"].set_posts([root])
        latest = replace(
            root,
            likes=7,
            like_uri="at://invented/like/confirmed",
            reposts=3,
            repost_uri="at://invented/repost/confirmed",
        )
        window.update_post(latest)
        window.thread(root.uri)
        self.wait(lambda: window.nav.get_visible_page().get_title() == "Conversation")
        self.wait(lambda: not window.page_requests)
        state = window.nav.get_visible_page().content_view.state
        actual = next(post for post in state.posts if post.uri == root.uri)
        self.assertEqual((actual.likes, actual.like_uri), (latest.likes, latest.like_uri))
        self.assertEqual((actual.reposts, actual.repost_uri), (latest.reposts, latest.repost_uri))

    def test_dense_feed_resize_renders_sidebar_slide_after_content_reflow(self):
        from dataclasses import replace

        settings = Gtk.Settings.get_default()
        reduced = settings.get_property("gtk-interface-reduced-motion")
        self.addCleanup(settings.set_property, "gtk-interface-reduced-motion", reduced)
        settings.set_property("gtk-interface-reduced-motion", Gtk.ReducedMotion.NO_PREFERENCE)
        self.app.service.posts = [
            replace(
                self.app.service.posts[0],
                uri=f"at://did:example:sidebar/post/{i}",
                images=(),
                external=None,
            )
            for i in range(250)
        ]
        self.open(self.restored_account)
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.wait(lambda: not self.window.page_requests)
        self.assertTrue(settle(self.window, 250))
        split = self.window.split
        sidebar = split.get_sidebar()
        view = self.window.feed_views["following"]
        before = tuple(self.window.pagers["following"].posts)
        samples = []

        def frame(*_args):
            valid, bounds = sidebar.compute_bounds(split)
            if valid and sidebar.get_mapped():
                samples.append((bounds.origin.x, bounds.size.width))
            return True

        tick = self.window.add_tick_callback(frame)
        try:
            self.window.set_default_size(480, 820)
            self.assertTrue(settle(self.window, 1200, lambda: not sidebar.get_mapped()))
        finally:
            self.window.remove_tick_callback(tick)
        self.assertTrue(any(-width + 2 < x < -2 for x, width in samples))
        self.assertTrue(split.get_collapsed())
        self.assertFalse(split.get_show_sidebar())
        self.assertIs(self.window.feed_views["following"], view)
        self.assertEqual(tuple(self.window.pagers["following"].posts), before)
        self.assertIsNone(self.window.navigation.visibility_tick)

    def test_deep_cached_restart_restores_reading_then_accepts_fresh_order(self):
        from dataclasses import replace

        from skyloom.domain import POST_WINDOW, Page, Pager
        from skyloom.feed_state import Bookmark

        service = self.app.service
        invented = [
            replace(
                service.posts[0], uri=f"at://did:example:restart/post/{i}", images=(), external=None
            )
            for i in range(240)
        ]
        pager = Pager(invented, "real-tail")
        bookmark = Bookmark(
            invented[180].uri, -35, invented[182].uri, (invented[181].uri, invented[179].uri)
        )
        service.storage.cache(
            self.account.did, "following", Page(tuple(invented[:30]), "real-head")
        )
        service.storage.checkpoint(self.account.did, "following", pager, bookmark)
        service.offline = True
        self.open(self.restored_account)
        self.window.is_active = lambda: True
        covered_frames, reveal = [], []

        def startup_frame(*_args):
            window = self.window
            view = window.feed_views.get("following")
            if view is not None and window.home_restore_view is view and view.get_mapped():
                covered_frames.append(
                    (window.home_loading.get_mapped(), view.is_sensitive(), view.position_tick)
                )
            if view is not None and not window.startup_pending and not reveal:
                reveal.append(
                    (view.interaction.capture(), window.home_title.get_visible_child_name())
                )
            return True

        tick = self.window.add_tick_callback(startup_frame)
        try:
            self.wait(lambda: bool(reveal))
        finally:
            self.window.remove_tick_callback(tick)
        self.assertTrue(
            any(mapped and not sensitive and tick for mapped, sensitive, tick in covered_frames)
        )
        place, title = reveal[0]
        self.assertEqual(place.key, bookmark.uri)
        self.assertAlmostEqual(place.offset, bookmark.offset, delta=3)
        self.assertEqual(title, "title")
        view = self.window.feed_views["following"]
        self.assertTrue(settle(self.window, 500, lambda: view.position_tick is None))
        restored = self.window.pagers["following"]
        self.assertEqual(restored.posts, invented[-POST_WINDOW:])
        self.assertEqual(restored.cursor, "real-tail")
        self.assertEqual(view.interaction.capture().key, bookmark.uri)
        self.assertAlmostEqual(view.interaction.capture().offset, bookmark.offset, delta=3)
        self.assertEqual(view.interaction.selected().uri, bookmark.selected)
        new = replace(invented[0], uri="at://did:example:restart/post/new")
        self.window.show_feed_update(
            "following", Page((new, invented[180], invented[0]), "fresh"), automatic=True
        )
        self.assertTrue(settle(self.window, 250, lambda: view.position_tick is None))
        self.assertEqual(
            self.window.pagers["following"].posts[:3], [new, invented[180], invented[0]]
        )
        self.assertEqual(view.interaction.capture().key, bookmark.uri)
        self.assertAlmostEqual(view.interaction.capture().offset, bookmark.offset, delta=3)
        # A subsequent live reorder is ignored, while metadata still updates.
        before = list(self.window.pagers["following"].posts)
        changed = replace(invented[100], likes=23)
        with patch.object(view, "offer_update", wraps=view.offer_update) as offer:
            self.window.show_feed_update(
                "following", Page((changed, invented[99]), "later"), automatic=True
            )
            offer.assert_not_called()
        self.assertTrue(settle(self.window, 250, lambda: view.position_tick is None))
        current = self.window.pagers["following"].posts
        self.assertEqual([p.uri for p in current], [p.uri for p in before])
        self.assertEqual(next(p.likes for p in current if p.uri == changed.uri), 23)

    def test_opening_conversation_saves_the_last_reading_place_before_unmap(self):
        from dataclasses import replace

        service = self.app.service
        service.posts = [
            replace(
                service.posts[0], uri=f"at://did:example:leaving/post/{i}", images=(), external=None
            )
            for i in range(40)
        ]
        self.open(self.restored_account)
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.window.is_active = lambda: True
        self.wait(lambda: not self.window.page_requests)
        view = self.window.feed_views["following"]
        self.assertTrue(settle(self.window, 200))
        view.reading.flush()
        self.wait(lambda: view.reading.future is None)
        view.interaction.move("last")
        self.assertTrue(settle(self.window, 150, lambda: view.position_tick is None))
        bookmark = view.reading.capture()
        self.window.thread(view.interaction.selected().uri)
        self.wait(lambda: not view.get_mapped())
        self.wait(lambda: view.reading.future is None)
        restored = service.storage.cached_state(self.account.did, "following")
        self.assertEqual(restored.bookmark.uri, bookmark.uri)
        self.assertAlmostEqual(restored.bookmark.offset, bookmark.offset, delta=3)

    def test_evicted_feed_restores_its_reading_position_and_live_model(self):
        from dataclasses import replace
        from gc import collect
        from weakref import ref

        from skyloom.feed_memory import DEFAULT_FEED_VIEWS

        service = self.app.service
        service.posts = [
            replace(
                service.posts[0],
                uri=f"at://did:example:eviction/post/{i}",
                images=(),
                external=None,
            )
            for i in range(45)
        ]
        self.app.settings.set_boolean("load-images", False)
        with patch("skyloom.feed_memory.feed_view_capacity", return_value=DEFAULT_FEED_VIEWS):
            self.open(self.restored_account)
            self.wait(lambda: self.window.feed_memory.request is None)
        self.window.is_active = lambda: True
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.wait(lambda: not self.window.startup_pending and not self.window.page_requests)
        original = self.window.feed_views["following"]
        original.focus_post(service.posts[18].uri)
        self.assertTrue(settle(self.window, ready=lambda: original.position_tick is None))
        bookmark = original.reading.capture()
        self.assertIsNotNone(bookmark)
        original_ref = ref(original)
        row_refs = tuple(ref(row) for row in original.rows)
        self.wait(lambda: len(self.window.feed_options) > DEFAULT_FEED_VIEWS)

        for index in range(1, DEFAULT_FEED_VIEWS + 1):
            self.window.feed_picker.set_selected(index)
            self.wait(lambda: not self.window.page_requests)
        self.assertEqual(len(self.window.feed_views), DEFAULT_FEED_VIEWS)
        self.assertNotIn("following", self.window.feed_views)
        self.assertTrue(original.paging.closed)
        self.assertFalse(original.rows)
        self.assertIsNone(original.reading.view)

        self.window.update_post(replace(service.posts[18], likes=67))
        self.window.feed_picker.set_selected(0)
        restored = self.window.feed_views["following"]
        self.assertIsNot(restored, original)
        self.assertIs(restored.reading, original.reading)
        self.assertTrue(settle(self.window, ready=lambda: restored.position_tick is None))
        place = restored.reading.capture()
        self.assertEqual(place.uri, bookmark.uri)
        self.assertAlmostEqual(place.offset, bookmark.offset, delta=3)
        self.assertEqual(place.selected, bookmark.selected)
        self.assertEqual(restored.model.get_item(18).post.likes, 67)
        original = None
        collect()
        self.assertIsNone(original_ref())
        self.assertTrue(all(row() is None for row in row_refs))

    def test_memory_pressure_retires_hidden_feeds_and_allows_later_growth(self):
        choices = [("following", "Following"), *((f"feed-{i}", f"Feed {i}") for i in range(1, 5))]

        async def feeds():
            return choices

        self.app.service.feeds = self.app.service.cached_feeds = feeds
        with patch("skyloom.feed_memory.feed_view_capacity", return_value=4):
            self.open(self.restored_account)
            memory = self.window.feed_memory
            self.wait(lambda: memory.limit == 4 and len(self.window.feed_options) == 5)
            for index in range(1, 5):
                self.window.feed_picker.set_selected(index)
                self.wait(lambda: not self.window.page_requests)
            self.assertEqual(list(self.window.feed_views), ["feed-1", "feed-2", "feed-3", "feed-4"])
            active = self.window.feed_view()
            memory.monitor.emit("low-memory-warning", Gio.MemoryMonitorWarningLevel.LOW)
            self.assertEqual(memory.limit, 2)
            self.assertEqual(list(self.window.feed_views), ["feed-3", "feed-4"])
            memory.monitor.emit("low-memory-warning", Gio.MemoryMonitorWarningLevel.MEDIUM)
            self.assertEqual(memory.limit, 1)
            self.assertEqual(list(self.window.feed_views), ["feed-4"])
            self.assertIs(self.window.feed_view(), active)
            self.assertTrue(active.get_mapped())
            self.assertIsNone(memory.request)

            with patch("skyloom.feed_memory.monotonic", return_value=memory.pressure_until + 1):
                self.window.feed_picker.set_selected(0)
                self.wait(lambda: memory.limit == 4 and not self.window.page_requests)
            self.window.feed_picker.set_selected(2)
            self.wait(lambda: not self.window.page_requests)
            self.assertEqual(list(self.window.feed_views), ["following", "feed-2"])

    def test_profile_pager_request_uses_request_ownership_not_its_loading_presentation(self):
        from dataclasses import replace

        from skyloom.domain import Page

        self.open(self.restored_account)
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.wait(lambda: not self.window.page_requests)
        self.window.is_active = lambda: False
        calls = []

        async def author_feed(_actor, cursor=None, feed_filter="posts_no_replies"):
            calls.append(cursor)
            post = replace(
                self.app.service.posts[0], uri=f"at://did:example:paging/post/{len(calls)}"
            )
            return Page((post,), "second" if cursor is None else None)

        self.app.service.author_feed = author_feed
        self.window.profile(self.account.did)
        self.wait(lambda: not self.window.page_requests)
        page = self.window.nav.get_visible_page()
        view = page.content_view
        self.assertEqual(view.paging.cursor, "second")
        self.assertTrue(view.paging.request())
        self.wait(lambda: not self.window.page_requests)
        self.assertEqual(calls, [None, "second"])
        self.assertEqual(view.model.get_n_items(), 2)
        self.assertFalse(view.paging.busy)

    def test_search_retry_starts_a_new_owned_request_and_renders_its_results(self):
        from skyloom.domain import Page
        from skyloom.errors import UserError

        self.open(self.restored_account)
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.wait(lambda: not self.window.page_requests)
        calls = []

        async def search(_query, _people=False, _cursor=None):
            calls.append(True)
            if len(calls) == 1:
                raise UserError("Invented search failure")
            return Page((self.app.service.posts[0],))

        self.app.service.search = search
        self.window.search()
        page = self.window.nav.get_visible_page()
        view = page.content_view
        view.entry.set_text("invented")
        view.entry.emit("activate")
        self.wait(lambda: not self.window.page_requests)
        self.assertEqual(view.paging.error, "Invented search failure")
        view.status_action.emit("clicked")
        self.assertIn(page, self.window.page_requests)
        self.wait(lambda: not self.window.page_requests)
        self.assertEqual(len(calls), 2)
        self.assertEqual(view.model.get_n_items(), 1)
        self.assertFalse(view.paging.busy)
        self.assertFalse(view.paging.error)

    def test_fast_saved_session_never_maps_sign_in_or_flashes_a_spinner(self):
        self.open(self.restored_account)
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.assertTrue(settle(self.window, 300))
        self.assertTrue(self.frames)
        self.assertNotIn("welcome", [page for page, _spinner in self.frames])
        self.assertFalse(any(spinning for _page, spinning in self.frames))
        self.assertFalse(self.window.handle.get_mapped())
        self.assertIsNone(self.window.stack.loading_source)

    def test_slow_saved_session_stays_neutral_then_shows_delayed_feedback(self):
        async def slow():
            await asyncio.sleep(0.6)
            return await self.restored_account()

        self.open(slow)
        self.assertEqual(self.window.stack.get_visible_child_name(), "pending")
        self.assertFalse(self.window.stack.spinner.get_spinning())
        self.wait(lambda: self.window.stack.spinner.get_spinning())
        self.assertEqual(self.window.stack.get_visible_child_name(), "pending")
        self.assertFalse(self.window.handle.get_mapped())
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.assertNotIn("welcome", [page for page, _spinner in self.frames])
        self.assertFalse(self.window.stack.spinner.get_spinning())
        self.assertIsNone(self.window.stack.loading_source)

    def test_missing_session_shows_sign_in_only_after_lookup_finishes(self):
        async def missing():
            await asyncio.sleep(0.1)

        Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
        self.open(missing)
        self.assertEqual(self.window.stack.get_visible_child_name(), "pending")
        self.assertFalse(self.window.handle.get_mapped())
        self.wait(lambda: self.window.stack.get_visible_child_name() == "welcome")
        self.assertTrue(settle(self.window))
        self.assertTrue(self.window.handle.get_mapped())
        self.assertFalse(self.window.retry_restore.get_visible())
        self.assertFalse(self.window.stack.get_transition_running())
        self.assertFalse(self.window.stack.spinner.get_spinning())

    def test_lookup_error_keeps_recovery_and_retry_uses_the_same_pending_gate(self):
        from skyloom.errors import UserError

        async def fail():
            raise UserError("Invented locked keyring")

        self.open(fail)
        self.wait(lambda: self.window.stack.get_visible_child_name() == "recovery")
        self.assertEqual(self.window.login_feedback.get_text(), "Invented locked keyring")
        self.assertEqual(self.window.stack.error_page.get_description(), "Invented locked keyring")
        self.assertFalse(self.window.handle.get_mapped())
        self.app.service.restore = self.restored_account
        self.window.stack.retry_button.emit("clicked")
        self.assertEqual(self.window.stack.get_visible_child_name(), "pending")
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.assertTrue(settle(self.window, 300))
        self.assertIsNone(self.window.stack.loading_source)
        self.assertFalse(self.window.stack.spinner.get_spinning())

    def test_failed_lookup_can_open_sign_in_explicitly(self):
        from skyloom.errors import UserError

        async def fail():
            raise UserError("Invented expired saved session")

        self.open(fail)
        self.wait(lambda: self.window.stack.get_visible_child_name() == "recovery")
        self.assertFalse(self.window.handle.get_mapped())
        self.window.stack.sign_in_button.emit("clicked")
        self.assertTrue(settle(self.window, 200))
        self.assertEqual(self.window.stack.get_visible_child_name(), "welcome")
        self.assertTrue(self.window.handle.get_mapped())
        self.assertTrue(self.window.login_button.get_sensitive())

    def test_closing_cancels_lookup_timer_and_late_callbacks(self):
        async def slow():
            await asyncio.sleep(0.6)
            return await self.restored_account()

        self.open(slow)
        request = self.window.request
        self.window.close()
        self.assertTrue(self.window.closing)
        self.assertTrue(request.cancelled())
        self.assertIsNone(self.window.stack.loading_source)
        self.assertFalse(self.window.stack.spinner.get_spinning())
        self.window.restored(self.account)
        self.window.restore_error("Invented late failure")
        self.assertEqual(self.window.stack.get_visible_child_name(), "pending")

    def test_native_crossfade_runs_only_with_animations_enabled(self):
        from skyloom.startup import StartupStack

        stack = StartupStack()
        stack.add_named(Gtk.Label(label="Invented ready state"), "ready")
        window = Adw.Window(title="Skyloom startup motion fixture", content=stack)
        self.addCleanup(window.destroy)
        self.addCleanup(stack.close)
        self.assertTrue(settle(window))
        stack.resolve("ready")
        self.assertTrue(stack.get_transition_running())
        self.wait(lambda: not stack.get_transition_running())
        Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
        stack.begin()
        self.assertFalse(stack.get_transition_running())
        stack.resolve("ready")
        self.assertFalse(stack.get_transition_running())
        self.assertIsNone(stack.loading_source)
