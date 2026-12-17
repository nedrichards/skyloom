"""Real GTK disclosure/model integration using invented posts, no service calls."""

import unittest
from dataclasses import replace
from types import SimpleNamespace
from weakref import WeakSet

from content_fixture import ContentFixture
from gtk_support import DISPLAY, settle

if DISPLAY:
    from gi.repository import Adw, Gio, Gtk

    from skyloom.widgets import PreviewTexture


@unittest.skipUnless(DISPLAY, "GNOME GTK display required")
class ContentTests(unittest.TestCase):
    def setUp(self):
        fixture = ContentFixture()
        self.window, self.post, self.requests = fixture.window, fixture.post, fixture.requests

    labels = ContentFixture.labels
    walk = ContentFixture.walk
    pump = ContentFixture.pump

    def test_unrelated_prefetch_does_not_rewrite_unchanged_mounted_pills(self):
        from test_conversation import node

        from skyloom.domain import post_from
        from skyloom.widgets import PostPositions

        class Row:
            def __init__(self, post):
                self.post = post
                self.updates = []

            def update_position(self, position):
                self.updates.append(position)

        owner = PostPositions()
        plain = post_from(node("independent")["post"])
        owner.remember([plain])
        row = Row(plain)
        owner.rows.add(row)
        root_node = node("root", reply_count=1)
        posts = [post_from(root_node["post"]), post_from(node("child", root_node)["post"])]
        owner.remember(posts)
        self.assertEqual(row.updates, [])
        connected = Row(posts[0])
        owner.rows.add(connected)
        owner.remember([replace(posts[0], replies=3)])
        self.assertEqual(connected.updates, [(1, 2, True)])

    def test_profile_and_label_targets_match_visible_controls_at_both_widths(self):
        from skyloom.content import LabelledContent
        from skyloom.widgets import PostRow

        for width in (480, 800):
            with self.subTest(width=width):
                row = PostRow(replace(self.post, images=()), self.window)
                window = Adw.Window(content=row, default_width=width, default_height=500)
                try:
                    window.present()
                    self.assertTrue(settle(window))
                    profile = row.author_button
                    valid, bounds = profile.compute_bounds(row)
                    self.assertTrue(valid)
                    self.assertLess(bounds.size.width, width * 0.7)
                    # Empty header space opens the conversation, never the profile.
                    picked = row.pick(
                        bounds.origin.x + bounds.size.width + 12,
                        bounds.origin.y + bounds.size.height / 2,
                        Gtk.PickFlags.DEFAULT,
                    )
                    self.assertIsNot(picked, profile)
                    self.assertFalse(picked.is_ancestor(profile))
                    gate = next(w for w in self.walk(row) if isinstance(w, LabelledContent))
                    self.assertFalse(any(isinstance(w, Gtk.FlowBoxChild) for w in self.walk(gate)))
                    chip = gate.chips[0]
                    self.assertLess(chip.get_width(), width * 0.7)
                    valid, chip_bounds = chip.compute_bounds(row)
                    self.assertTrue(valid)
                    picked = row.pick(
                        chip_bounds.origin.x + chip_bounds.size.width / 2,
                        chip_bounds.origin.y + chip_bounds.size.height / 2,
                        Gtk.PickFlags.DEFAULT,
                    )
                    self.assertTrue(picked is chip or picked.is_ancestor(chip))
                finally:
                    row.cancel()
                    window.destroy()

    def test_native_feed_activation_opens_post_but_never_footer(self):
        from skyloom.widgets import FeedView

        opened = []
        self.window.thread = opened.append
        view = FeedView(self.window)
        view.set_posts([self.post])
        try:
            self.assertFalse(
                view.list.get_single_click_activate(),
                "Hover must not move the keyboard cursor; row gestures provide single-click opening",
            )
            view.list.emit("activate", 0)
            view.list.emit("activate", 1)
            self.assertEqual(opened, [self.post.uri])
        finally:
            view.close()

    def test_counter_refresh_keeps_media_and_body_widgets_without_new_jobs(self):
        from skyloom.widgets import FeedView

        view = FeedView(self.window)
        window = Adw.Window(content=view, default_width=800, default_height=500)
        self.addCleanup(window.destroy)
        self.addCleanup(view.close)
        view.set_posts([self.post])
        window.present()
        self.assertTrue(settle(window))
        row = next(row for row in view.rows if row._value == self.post)
        widgets = list(self.walk(row))
        requests = self.requests.copy()
        self.assertTrue(requests)
        obj = view.model.get_item(0)
        for count in range(1, 11):
            view.set_posts([replace(self.post, likes=count, replies=count, reposts=count)])
        self.assertTrue(settle(window))
        self.assertIs(view.model.get_item(0), obj)
        self.assertEqual(list(self.walk(row)), widgets)
        self.assertEqual(self.requests, requests)
        self.assertEqual(row.post.likes, 10)

    def test_prefetched_rows_only_request_media_near_the_viewport_and_cancel_on_close(self):
        from skyloom.domain import Media
        from skyloom.widgets import FeedView

        posts = [
            replace(
                self.post,
                uri=f"at://invented/{i}",
                labels=(),
                images=(Media(f"https://cdn.bsky.app/img/invented-{i}.png", "Invented image"),),
            )
            for i in range(100)
        ]
        view = FeedView(self.window)
        window = Adw.Window(content=view, default_width=800, default_height=500)
        self.addCleanup(window.destroy)
        self.addCleanup(view.close)
        view.set_posts(posts)
        self.assertFalse(self.requests)
        window.present()
        self.assertTrue(settle(window, ready=lambda: not view.check_pending))
        self.assertGreater(len(self.requests), 0)
        self.assertLess(len(self.requests), 8)
        self.assertTrue(view.pending_media)
        view.interaction.move("last")
        self.assertTrue(
            settle(window, ready=lambda: view.position_tick is None and not view.check_pending)
        )
        self.assertIn(posts[-1].images[0].url, self.requests)
        self.assertLess(len(self.requests), 16)
        view.close()
        self.assertFalse(view.pending_media)

    def test_offscreen_pictures_release_textures_and_ignore_late_callbacks(self):
        from gi.repository import Gdk, GLib

        from skyloom.domain import Media
        from skyloom.media import Images
        from skyloom.widgets import FeedView, image_callback

        images = Images(".")
        self.window.images = images
        posts = [
            replace(
                self.post,
                uri=f"at://invented/residency/{i}",
                labels=(),
                images=(Media(f"https://cdn.bsky.app/img/invented-{i}.png", "Invented"),),
            )
            for i in range(30)
        ]
        for i, post in enumerate(posts):
            images.cache[(post.images[0].url, False)] = Gdk.MemoryTexture.new(
                8, 8, Gdk.MemoryFormat.R8G8B8A8, GLib.Bytes.new(bytes([i, 0, 0, 255]) * 64), 32
            )
        view = FeedView(self.window)
        window = Adw.Window(content=view, default_width=800, default_height=500)
        self.addCleanup(window.destroy)
        self.addCleanup(view.close)
        view.set_posts(posts)
        window.present()
        self.assertTrue(settle(window, ready=lambda: not view.check_pending))
        self.assertGreater(images.residency()["bound_consumers"], 0)
        self.assertLess(images.residency()["bound_consumers"], 8)
        first = next(row for row in view.rows if row._value == posts[0])
        picture = next(w for w in self.walk(first) if isinstance(w, PreviewTexture))
        self.assertIsNotNone(picture.get_paintable())
        calls = []
        late = image_callback(picture, calls.append)
        view.interaction.move("last")
        self.assertTrue(settle(window, ready=lambda: not view.check_pending))
        self.assertIsNone(picture.get_paintable())
        self.assertEqual(
            picture.get_parent().measure(Gtk.Orientation.VERTICAL, 480)[:2], (360, 360)
        )
        late(images.cache[(posts[0].images[0].url, False)])
        self.assertEqual(calls, [])
        self.assertLess(images.residency()["bound_consumers"], 8)
        view.close()
        self.assertEqual(images.residency()["bound_consumers"], 0)

    def test_reaction_feedback_only_follows_viewer_state_not_counts_or_acknowledgements(self):
        from skyloom.widgets import PostRow

        flashes = []
        self.window.motion = SimpleNamespace(
            fade=lambda widget, **kwargs: flashes.append(widget), finish=lambda widget: None
        )
        post = replace(self.post, labels=(), images=(), like_uri="", repost_uri="")
        row = PostRow(post, self.window)
        self.addCleanup(row.cancel)
        row.update_counters(replace(post, likes=3))
        self.assertFalse(flashes)
        row.update_counters(replace(post, likes=4, like_uri="pending"))
        self.assertEqual(flashes, [row.action_buttons[2]])
        self.assertTrue(row.action_buttons[2].has_css_class("reaction-selected"))
        row.update_counters(replace(post, likes=4, like_uri="at://invented/like"))
        self.assertEqual(len(flashes), 1)
        row.update_counters(post)
        self.assertEqual(len(flashes), 2)
        self.assertFalse(row.action_buttons[2].has_css_class("reaction-selected"))

    def test_notification_activation_and_keyboard_links_use_the_same_target(self):
        from skyloom.domain import Notice
        from skyloom.interactions import Interactions
        from skyloom.widgets import FeedView, NoticeRow

        opened = []
        self.window.profile = self.window.thread = opened.append
        window = Adw.Window()
        self.addCleanup(window.destroy)
        interactions = Interactions(window)
        view = FeedView(self.window, render=lambda n: NoticeRow(n, self.window))
        self.addCleanup(view.close)
        actor = self.post.author
        own = self.post.uri
        parent = "at://did:example:other/app.bsky.feed.post/2"
        notice = Notice(actor, "reply", own, parent, False, self.post.created)
        row = NoticeRow(notice, self.window)
        self.addCleanup(row.retire)
        for reason, subject, target in (
            ("reply", parent, own),
            ("quote", parent, own),
            ("mention", parent, own),
            ("subscribed-post", "", own),
            ("repost", parent, parent),
            ("like", parent, parent),
            ("like-via-repost", parent, parent),
            ("repost-via-repost", parent, parent),
            ("follow", parent, actor.did),
            ("starterpack-joined", parent, actor.did),
            ("like", "at://did:example:b/app.bsky.feed.generator/key", actor.did),
            ("like", "at://did:example:b/app.bsky.feed.post/..", actor.did),
            ("repost", parent + "x" * 512, actor.did),
            ("verified", "", actor.did),
            ("future-event", "", actor.did),
        ):
            with self.subTest(reason=reason):
                current = replace(notice, reason=reason, subject=subject)
                row.bind_notice(current)
                row.row.emit("activated")
                view.set_items([current], lambda item: item.uri)
                view.list.emit("activate", 0)
                self.assertEqual(opened[-2:], [target, target])
                path = target.removeprefix("at://").replace("/app.bsky.feed.post/", "/post/")
                self.assertEqual(
                    interactions.selected_link(current), "https://bsky.app/profile/" + path
                )

    def test_notification_read_updates_preserve_objects_widgets_and_focus(self):
        from skyloom.domain import Notice
        from skyloom.widgets import FeedView, NoticeRow

        jobs = []

        def submit(coro, *_args, automatic_media=False):
            coro.close()
            job = SimpleNamespace(cancelled=False, add_done_callback=lambda _callback: None)
            job.cancel = lambda: setattr(job, "cancelled", True)
            jobs.append(job)
            return job

        self.window.worker.submit = submit
        author = replace(self.post.author, avatar="https://cdn.bsky.app/img/invented-avatar.png")
        notices = [
            Notice(
                author,
                "like",
                f"at://invented/notice/{i}",
                self.post.uri,
                False,
                self.post.created,
            )
            for i in range(100)
        ]
        view = FeedView(
            self.window,
            render=lambda value: NoticeRow(value, self.window),
            update=NoticeRow.update_notice,
        )
        window = Adw.Window(content=view, default_width=800, default_height=500)
        self.addCleanup(window.destroy)
        self.addCleanup(view.close)
        view.set_items(notices, lambda notice: notice.uri)
        window.present()
        self.assertTrue(settle(window))
        rows = {row._value.uri: row for row in view.rows if row._value is not None}
        objects = [view.model.get_item(i) for i in range(100)]
        rows[notices[0].uri].row.grab_focus()
        focus = window.get_focus()
        changes = []
        view.model.connect("items-changed", lambda _model, *args: changes.append(args))
        view.set_items([replace(n, read=True) for n in notices], lambda notice: notice.uri)
        self.assertTrue(settle(window))
        self.assertFalse(changes)
        self.assertIs(window.get_focus(), focus)
        self.assertTrue(all(view.model.get_item(i) is obj for i, obj in enumerate(objects)))
        self.assertTrue(all(row.notice.read for row in rows.values()))
        self.assertTrue(
            all(
                row.row.get_subtitle() == f"Liked your post ·\u00a0@{author.handle}"
                for row in rows.values()
            )
        )
        changed = [replace(n, read=True) for n in notices]
        changed[0] = replace(changed[0], reason="reply")
        view.set_items(changed, lambda notice: notice.uri)
        self.assertIsNot(view.model.get_item(0), objects[0])
        self.assertTrue(jobs)
        view.close()
        self.assertTrue(all(job.cancelled for job in jobs))

    def test_recycled_notice_refreshes_handle_and_timestamp(self):
        from skyloom.domain import Notice
        from skyloom.widgets import NoticeRow

        actor = self.post.author
        notice = Notice(actor, "reply", self.post.uri, "", False, self.post.created)
        row = NoticeRow(notice, self.window)
        self.addCleanup(row.retire)
        self.assertEqual(row.marker.get_label(), "Unread")
        row.bind_notice(replace(notice, read=True))
        self.assertFalse(row.marker.get_can_target())
        row.bind_notice(replace(notice, read=False))
        self.assertTrue(row.marker.get_can_target())
        self.assertIn(actor.handle, row.row.get_subtitle())
        self.assertIn("2026", row.timestamp.get_tooltip_text())
        self.assertIn(row, self.window.timestamp_rows)
        row.cancel()
        self.assertNotIn(row, self.window.timestamp_rows)
        row.bind_notice(replace(notice, indexed_at="invalid"))
        self.assertFalse(row.timestamp.get_tooltip_text())
        self.assertEqual(row.timestamp.get_text(), "")

    def test_post_menu_is_lazy_and_uses_the_current_reaction_snapshot(self):
        from skyloom.widgets import PostRow

        quoted = []
        self.window.compose = lambda **kwargs: quoted.append(kwargs["quote"])
        row = PostRow(self.post, self.window)
        window = Adw.Window(content=row, default_width=800, default_height=500)
        self.addCleanup(window.destroy)
        self.addCleanup(row.cancel)
        window.present()
        self.assertTrue(settle(window))
        self.assertIsNone(row.menu.get_popover())
        updated = replace(self.post, likes=12, like_uri="invented-like")
        row.update_counters(updated)
        row.menu.popup()
        self.assertTrue(settle(window))
        popover = row.menu.get_popover()
        quote = next(
            widget
            for widget in self.walk(popover)
            if isinstance(widget, Gtk.Button) and widget.get_label() == "Quote post"
        )
        quote.emit("clicked")
        self.assertEqual(quoted, [updated])

    def test_post_menu_taps_dispatch_each_available_action_after_dismissal(self):
        from skyloom.widgets import PostRow

        events = []
        self.window.compose = lambda **kwargs: events.append(("quote", kwargs["quote"]))
        self.window.copy = lambda value: events.append(("copy", value))
        self.window.open_uri = lambda value: events.append(("open", value))
        self.window.bookmark = lambda value: events.append(("bookmark", value))
        post = replace(self.post, labels=(), images=())
        row = PostRow(post, self.window)
        window = Adw.Window(content=row, default_width=800, default_height=500)
        self.addCleanup(window.destroy)
        self.addCleanup(row.cancel)
        window.present()
        self.assertTrue(settle(window))

        for title, expected in (
            ("Quote post", "quote"),
            ("Copy link", "copy"),
            ("Open in Bluesky / report", "open"),
            ("Bookmark post", "bookmark"),
        ):
            with self.subTest(action=title):
                row.menu.popup()
                self.assertTrue(settle(window))
                popover = row.menu.get_popover()
                action = next(
                    widget
                    for widget in self.walk(popover)
                    if isinstance(widget, Gtk.Button) and widget.get_label() == title
                )
                action.emit("clicked")
                self.assertFalse(popover.get_visible())
                self.assertEqual(events[-1][0], expected)
                if expected == "quote":
                    self.assertIs(events[-1][1], post)

    def test_post_and_quote_use_inner_padding_without_open_buttons(self):
        from skyloom.widgets import PostRow

        quoted = replace(self.post, uri="at://invented/quoted", labels=(), images=())
        row = PostRow(replace(self.post, quote=quoted), self.window)
        self.addCleanup(row.cancel)
        quote = row.quoted_rows[0]
        self.assertEqual(row.get_margin_start(), 0)
        self.assertEqual(quote.get_margin_start(), 0)
        self.assertEqual(row.body.get_margin_start(), 20)
        self.assertEqual(quote.body.get_margin_start(), 16)
        self.assertEqual(quote.body.get_margin_end(), quote.body.get_margin_start())
        self.assertNotIn("Read post", self.labels(row))
        self.assertNotIn("Open image", self.labels(row))
        self.assertFalse(
            any(widget.get_tooltip_text() == "Read conversation" for widget in self.walk(row))
        )

    def test_text_click_waits_for_selection_and_is_cancelled_on_unbind(self):
        from gi.repository import Gdk

        from skyloom.widgets import PostRow

        opened = []
        self.window.thread = opened.append
        row = PostRow(replace(self.post, labels=(), images=()), self.window)
        window = Adw.Window(content=row, default_width=800, default_height=500)
        settings = Gtk.Settings.get_default()
        previous = settings.get_property("gtk-double-click-time")
        settings.set_property("gtk-double-click-time", 30)
        try:
            window.present()
            self.pump()
            text = next(
                w
                for w in self.walk(row)
                if isinstance(w, Gtk.Label) and w.get_text() == self.post.text
            )
            click = next(
                c
                for c in text.observe_controllers()
                if isinstance(c, Gtk.GestureClick) and c.get_button() == Gdk.BUTTON_PRIMARY
            )
            text.select_region(0, 0)
            click.emit("pressed", 1, 0.0, 0.0)
            click.emit("released", 1, 0.0, 0.0)
            self.assertFalse(opened)
            self.pump()
            self.assertEqual(opened, [self.post.uri])
            opened.clear()
            click.emit("pressed", 1, 0.0, 0.0)
            click.emit("released", 1, 0.0, 0.0)
            click.emit("pressed", 2, 0.0, 0.0)
            text.select_region(0, 5)
            self.pump()
            self.assertFalse(opened)
            text.select_region(0, 0)
            click.emit("pressed", 1, 0.0, 0.0)
            click.emit("released", 1, 0.0, 0.0)
            row.cancel()
            self.pump()
            self.assertFalse(opened)
        finally:
            settings.set_property("gtk-double-click-time", previous)
            row.cancel()
            window.destroy()

    def test_quoted_keyboard_and_child_controls_keep_their_own_targets(self):
        from gi.repository import Gdk

        from skyloom.widgets import PostRow

        opened, profiles = [], []
        self.window.thread = opened.append
        self.window.profile = profiles.append
        quoted = replace(self.post, uri="at://invented/quoted", labels=(), images=())
        row = PostRow(replace(self.post, quote=quoted), self.window)
        window = Adw.Window(content=row, default_width=800, default_height=500)
        try:
            window.present()
            self.pump()
            quote = row.quoted_rows[0]
            quote.grab_focus()
            keys = next(
                c for c in quote.observe_controllers() if isinstance(c, Gtk.EventControllerKey)
            )
            self.assertTrue(keys.emit("key-pressed", Gdk.KEY_Return, 0, Gdk.ModifierType(0)))
            self.assertEqual(opened, [quoted.uri])
            self.assertTrue(quote.activate())
            self.assertEqual(opened, [quoted.uri, quoted.uri])
            profile = next(
                w
                for w in self.walk(quote)
                if isinstance(w, Gtk.Button) and w.get_tooltip_text() == "View profile"
            )
            profile.emit("clicked")
            self.assertEqual(profiles, [quoted.author.did])
            self.assertEqual(opened, [quoted.uri, quoted.uri])
        finally:
            row.cancel()
            window.destroy()

    def test_text_pointer_jitter_opens_but_deliberate_selection_does_not(self):
        from gi.repository import Gdk

        from skyloom.widgets import PostRow

        opened = []
        self.window.thread = opened.append
        row = PostRow(replace(self.post, labels=(), images=()), self.window)
        window = Adw.Window(content=row, default_width=800, default_height=500)
        settings = Gtk.Settings.get_default()
        previous = settings.get_property("gtk-double-click-time")
        settings.set_property("gtk-double-click-time", 30)
        try:
            window.present()
            self.assertTrue(settle(window))
            text = next(
                w for w in self.walk(row) if isinstance(w, Gtk.Label) and w.get_selectable()
            )
            click = next(
                c
                for c in text.observe_controllers()
                if isinstance(c, Gtk.GestureClick) and c.get_button() == Gdk.BUTTON_PRIMARY
            )
            click.emit("pressed", 1, 10.0, 10.0)
            text.select_region(0, 1)  # Native selection caused by a tiny pointer movement.
            click.emit("released", 1, 11.0, 10.0)
            self.pump()
            self.assertEqual(opened, [self.post.uri])
            self.assertFalse(text.get_selection_bounds()[0])
            opened.clear()
            click.emit("pressed", 1, 10.0, 10.0)
            row.text_motion(click, 100.0, 10.0)
            text.select_region(0, 5)
            click.emit("released", 1, 11.0, 10.0)  # Return near the origin after dragging.
            self.pump()
            self.assertFalse(opened)
            self.assertTrue(text.get_selection_bounds()[0])
            click.emit("pressed", 1, 10.0, 10.0)  # Dismiss an existing selection.
            text.select_region(0, 0)
            click.emit("released", 1, 10.0, 10.0)
            self.pump()
            self.assertFalse(opened)
            shift = SimpleNamespace(
                get_widget=lambda: text,
                get_current_event_state=lambda: Gdk.ModifierType.SHIFT_MASK,
                get_device=lambda: None,
                set_state=lambda _state: None,
            )
            row.text_pressed(shift, 1, 10, 10)
            text.select_region(0, 5)
            row.text_clicked(shift, 1, 10, 10)
            self.pump()
            self.assertFalse(opened)
            self.assertTrue(text.get_selection_bounds()[0])
        finally:
            settings.set_property("gtk-double-click-time", previous)
            row.cancel()
            window.destroy()

    def test_thread_pills_share_context_across_views_and_quotes_without_rebinding(self):
        from skyloom.widgets import FeedView, PostRow, post_positions

        root = replace(self.post, labels=(), images=(), replies=1)
        reply = replace(root, uri=root.uri + "-reply", parent=(root.uri, root.cid), replies=0)
        feed = FeedView(self.window)
        search = FeedView(self.window, render=lambda value: PostRow(value, self.window))
        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        container.append(feed)
        container.append(search)
        window = Adw.Window(content=container, default_width=800, default_height=700)
        try:
            feed.set_posts([reply])
            search.set_posts([replace(root, quote=reply)])
            window.present()
            self.assertTrue(settle(window))
            row = next(row for row in feed.rows if isinstance(row, PostRow))
            other = next(row for row in search.rows if isinstance(row, PostRow))
            body = row.body
            self.assertEqual(row.position_pill.get_label(), "2/2")
            self.assertEqual(other.position_pill.get_label(), "1/2")
            self.assertEqual(other.quoted_rows[0].position_pill.get_label(), "2/2")
            earlier = replace(root, uri=root.uri + "-earlier", replies=1, quote=None)
            post_positions(self.window).remember([earlier], parents={root.uri: earlier.uri})
            post_positions(self.window).remember([root, earlier], parents={root.uri: earlier.uri})
            self.assertIs(row.body, body)
            self.assertEqual(row.position_pill.get_label(), "3/3")
            self.assertEqual(other.quoted_rows[0].position_pill.get_label(), "3/3")
        finally:
            feed.close()
            search.close()
            window.destroy()

    def test_links_and_reactions_keep_their_own_actions(self):
        from gi.repository import Gdk

        from skyloom.widgets import PostRow

        opened, links, reactions = [], [], []
        self.window.thread = opened.append
        self.window.open_uri = links.append
        self.window.mutate = lambda post, kind: reactions.append((post.uri, kind))
        url = "https://example.invalid/context"
        post = replace(
            self.post,
            labels=(),
            images=(),
            text="Link text",
            facets=(
                {
                    "index": {"byteStart": 0, "byteEnd": 4},
                    "features": [{"$type": "app.bsky.richtext.facet#link", "uri": url}],
                },
            ),
        )
        row = PostRow(post, self.window)
        self.addCleanup(row.cancel)
        text = next(
            w for w in self.walk(row) if isinstance(w, Gtk.Label) and w.get_text() == post.text
        )
        claimed = []
        text.select_region(1, 1)
        self.assertEqual(text.get_current_uri(), url)
        gesture = SimpleNamespace(
            get_widget=lambda: text,
            get_current_event_state=lambda: Gdk.ModifierType(0),
            get_device=lambda: None,
            set_state=claimed.append,
        )
        row.text_pressed(gesture, 1, 10, 10)
        row.text_clicked(gesture, 1, 10, 10)
        self.assertEqual(claimed, [Gtk.EventSequenceState.CLAIMED])
        like = next(
            w
            for w in self.walk(row)
            if isinstance(w, Gtk.Button) and (w.get_tooltip_text() or "").startswith("Like ·")
        )
        like.emit("clicked")
        self.assertEqual(links, [url])
        self.assertEqual(reactions, [(post.uri, "like")])
        self.assertFalse(opened)
        self.assertIsNone(row.text_open_source)

    def test_labelled_post_and_media_visible_by_default(self):
        from skyloom.widgets import PostRow

        row = PostRow(self.post, self.window)
        gate = next(iter(self.window.content_gates))
        self.assertTrue(gate.get_revealed())
        self.assertIn(self.post.text, self.labels(row))
        self.assertIn("demo-landscape", self.requests)
        self.assertTrue("Sexually suggestive" in self.labels(row))

    def test_warning_reveal_survives_row_rebind(self):
        from skyloom.widgets import PostRow

        self.window.settings.set_boolean("warn-labelled-content", True)
        row = PostRow(self.post, self.window)
        gate = next(iter(self.window.content_gates))
        self.assertFalse(gate.get_revealed())
        self.assertIsNone(gate.revealer.get_child())
        self.assertFalse(self.requests)
        row.update_counters(replace(self.post, likes=2))
        gate.show_button.emit("clicked")
        self.assertEqual(row.action_buttons[2].count.get_label(), "2")
        self.assertIn(self.post.text, self.labels(row))
        self.assertEqual(self.requests, ["demo-landscape"])
        rebound = PostRow(replace(self.post, likes=2), self.window)
        self.assertIn(self.post.text, self.labels(rebound))
        gate.hide_button.emit("clicked")
        self.assertFalse(gate.get_revealed())

    def test_labelled_quote_can_be_revealed_independently(self):
        from skyloom.domain import post_from
        from skyloom.widgets import PostRow

        self.window.settings.set_boolean("warn-labelled-content", True)
        photo = "https://images.example/quoted-photo"
        quote = post_from(
            {
                "embed": {
                    "$type": "app.bsky.embed.record#view",
                    "record": {
                        "$type": "app.bsky.embed.record#viewRecord",
                        "uri": self.post.uri,
                        "author": {"did": self.post.author.did},
                        "value": {"text": self.post.text},
                        "labels": [{"val": "sexual"}],
                        "embeds": [
                            {
                                "$type": "app.bsky.embed.gallery#view",
                                "items": [
                                    {
                                        "$type": "app.bsky.embed.gallery#viewImage",
                                        "thumbnail": photo,
                                        "fullsize": photo,
                                        "alt": "A photo",
                                    },
                                    {"$type": "example.invalid.gallery#unsupported"},
                                ],
                            }
                        ],
                    },
                },
            }
        ).quote
        outer = replace(
            self.post,
            uri="at://did:example:outer/app.bsky.feed.post/2",
            text="A quote",
            labels=(),
            images=(),
            quote=quote,
        )
        row = PostRow(outer, self.window)
        self.assertIn("A quote", self.labels(row))
        self.assertNotIn(self.post.text, self.labels(row))
        child = row.quoted_rows[0]
        self.assertFalse(child.media_cells)
        self.assertNotIn("Open post in Bluesky", self.labels(row))
        gate = next(iter(self.window.content_gates))
        gate.show_button.emit("clicked")
        self.assertTrue(gate.get_revealed())
        self.assertIn(self.post.text, self.labels(row))
        opened = []
        self.window.view_media = opened.append
        child.media_cells[0].viewer.emit("clicked")
        self.assertEqual([(image.url, image.alt) for image in opened], [(photo, "A photo")])
        fallback = next(
            widget
            for widget in self.walk(child)
            if isinstance(widget, Gtk.Button) and widget.get_label() == "Open post in Bluesky"
        )
        links = []
        self.window.open_uri = links.append
        fallback.emit("clicked")
        self.assertEqual(links, [quote.link])

    def test_large_gallery_keeps_the_grid_bounded_and_opens_every_photo(self):
        from skyloom.domain import post_from
        from skyloom.widgets import PostRow

        urls = [f"https://images.example/photo-{i}" for i in range(10)]
        post = post_from(
            {
                "uri": self.post.uri,
                "author": {"did": self.post.author.did},
                "embed": {
                    "$type": "app.bsky.embed.gallery#view",
                    "items": [
                        {
                            "$type": "app.bsky.embed.gallery#viewImage",
                            "thumbnail": url,
                            "fullsize": url,
                            "alt": f"Photo {i}",
                            "aspectRatio": {"width": 800, "height": 600},
                        }
                        for i, url in enumerate(urls)
                    ],
                },
            }
        )
        self.window.settings.set_boolean("load-images", False)
        row = PostRow(post, self.window)
        self.addCleanup(row.cancel)
        self.assertEqual([image.url for image in post.images], urls)
        self.assertEqual(len(row.media_cells), 4)
        self.assertFalse(post.unsupported_attachment)
        opened = []
        self.window.view_media = lambda *args: opened.append(args)
        view_all = next(
            widget
            for widget in self.walk(row)
            if isinstance(widget, Gtk.Button) and widget.get_label() == "View all 10 photos"
        )
        view_all.emit("clicked")
        row.media_cells[3].viewer.emit("clicked")
        self.assertEqual(opened, [(post.images, 0), (post.images, 3)])
        row.bind_post(replace(post, images=post.images[:2]))
        self.assertIsNone(view_all.get_parent())

    def test_preference_reveals_existing_content_and_retains_labels(self):
        from skyloom.content import LabelledContent

        self.window.settings.set_boolean("warn-labelled-content", True)
        gate = LabelledContent(
            self.window,
            ("profile", "fixture"),
            ("adult",),
            lambda: Gtk.Label(label="Profile biography"),
        )
        self.assertIsNone(gate.revealer.get_child())
        self.window.settings.set_boolean("warn-labelled-content", False)
        gate.sync()
        self.assertTrue(gate.get_revealed())
        self.assertIn("Profile biography", self.labels(gate))
        self.assertTrue("Adult" in self.labels(gate))

    def test_label_details_preserve_scope_custom_values_and_bound_inline_chips(self):
        from skyloom.content import LabelledContent

        values = ("sexual", "sexual", "graphic-media", "bot", "<custom-label>", "x" * 200)
        gate = LabelledContent(
            self.window,
            ("post", "details"),
            values,
            lambda: Gtk.Label(label="Readable"),
            author_labels=("sexual", "nudity"),
        )
        self.assertEqual(len(gate.labels), 6)
        self.assertEqual(gate.labels[0].scopes, ("On this post", "On the author"))
        self.assertEqual(len(gate.chips), 4)
        self.assertTrue(all(chip.get_popover() is None for chip in gate.chips))
        popup = gate.details(gate.labels)
        texts = self.labels(popup)
        self.assertIn("On this post · On the author", texts)
        self.assertIn("<custom-label>", texts)
        self.assertIn("x" * 200, texts)
        self.assertIn("On the author", texts)
        self.assertIn(
            "No definition was supplied for this label. Its meaning depends on the labeller.", texts
        )
        profile = LabelledContent(self.window, ("profile", "p"), ("bot",), lambda: Gtk.Box())
        self.assertEqual(profile.labels[0].scopes, ("On this profile",))

    def test_label_controls_sync_mounted_copies_and_keep_keyboard_focus(self):
        from skyloom.content import LabelledContent

        builds = []

        def build():
            builds.append(True)
            return Gtk.Label(label="Readable")

        first = LabelledContent(self.window, ("post", "same"), ("sexual",), build)
        second = LabelledContent(self.window, ("post", "same"), ("sexual",), build)
        other = LabelledContent(self.window, ("post", "other"), ("sexual",), build)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        for gate in (first, second, other):
            body.append(gate)
        window = Gtk.Window(child=body, default_width=480, default_height=600)
        window.present()
        try:
            self.assertTrue(settle(window))
            first.hide_button.grab_focus()
            self.assertTrue(first.hide_button.is_focus())
            first.hide_button.emit("clicked")
            self.assertFalse(first.get_revealed())
            self.assertFalse(second.get_revealed())
            self.assertTrue(other.get_revealed())
            self.assertTrue(first.show_button.is_focus())
            first.show_button.emit("clicked")
            self.assertTrue(second.get_revealed())
            self.assertTrue(first.hide_button.is_focus())
            self.assertEqual(len(builds), 3)
            first.chips[0].popup()
            settle(window)
            popup = first.chips[0].get_popover()
            self.assertTrue(popup.get_mapped())
            self.assertIn("sexual", self.labels(popup))
            self.assertIsNotNone(window.get_focus())
            first.chips[0].popdown()
        finally:
            window.destroy()

    def test_label_controls_transfer_remembered_focus_in_an_inactive_window(self):
        from skyloom.content import LabelledContent

        gate = LabelledContent(
            self.window, ("post", "inactive"), ("sexual",), lambda: Gtk.Label(label="Readable")
        )
        window = Gtk.Window(child=gate)
        self.addCleanup(window.destroy)
        window.set_focus(gate.hide_button)
        self.assertTrue(gate.hide_button.is_focus())
        self.assertFalse(gate.hide_button.has_focus())
        gate.hide_button.emit("clicked")
        self.assertTrue(gate.show_button.is_focus())
        gate.show_button.emit("clicked")
        self.assertTrue(gate.hide_button.is_focus())

    def test_label_popover_actions_copy_exact_value_and_open_preferences(self):
        from skyloom.content import LabelledContent

        actions = []
        self.window.toast = actions.append
        self.window.preferences = lambda: actions.append("preferences")
        gate = LabelledContent(self.window, ("post", "actions"), ("test-label",), Gtk.Box)
        window = Gtk.Window(child=gate)
        window.present()
        try:
            settle(window)
            gate.chips[0].popup()
            settle(window)
            popup = gate.chips[0].get_popover()
            copy = next(
                w
                for w in self.walk(popup)
                if isinstance(w, Gtk.Button) and w.get_label() == "Copy label"
            )
            copy.emit("clicked")
            copied = []
            gate.get_clipboard().read_text_async(
                None, lambda clipboard, result: copied.append(clipboard.read_text_finish(result))
            )
            settle(window, ready=lambda: bool(copied))
            self.assertEqual(copied, ["test-label"])
            preferences = next(
                w
                for w in self.walk(popup)
                if isinstance(w, Gtk.Button) and w.get_label() == "Label preferences…"
            )
            preferences.emit("clicked")
            self.assertEqual(actions, ["Label copied", "preferences"])
            self.assertFalse(popup.get_visible())
        finally:
            window.destroy()

    def test_connectivity_updates_controls_without_rebinding_posts_or_reloading_media(self):
        from skyloom.widgets import FeedView
        from skyloom.window import Window

        fixture = self.window
        fixture.online_controls = WeakSet()
        fixture.online_control = lambda control, **kwargs: Window.online_control(
            fixture, control, **kwargs
        )
        fixture.service = SimpleNamespace(account=self.post.author)
        fixture.offline_banner = SimpleNamespace(set_revealed=lambda _: None)
        fixture.compose_button = Gtk.Button()
        fixture.composer = None
        view = FeedView(fixture)
        view.set_posts([self.post])
        window = Gtk.Window(child=view, default_width=800, default_height=600)
        window.present()
        try:
            self.assertTrue(settle(window))
            changes = []
            view.model.connect("items-changed", lambda *_: changes.append(True))
            requests = len(self.requests)
            controls = tuple(fixture.online_controls)
            self.assertEqual(len(controls), 2)
            for _ in range(5):
                Window.show_offline(fixture, False)
            Window.show_offline(fixture, True)
            self.assertTrue(all(not control.get_sensitive() for control in controls))
            self.assertTrue(fixture.compose_button.get_sensitive())
            Window.show_offline(fixture, False)
            self.assertTrue(all(control.get_sensitive() for control in controls))
            self.assertTrue(settle(window))
            self.assertFalse(changes)
            self.assertEqual(len(self.requests), requests)
            self.assertFalse(fixture.read_only)
        finally:
            view.close()
            window.destroy()

    def test_queued_media_rechecks_cache_before_starting_io(self):
        import asyncio

        from skyloom.media import Images

        async def run():
            images = Images(".")
            images.sem = asyncio.Semaphore(0)
            sentinel = object()
            task = asyncio.create_task(images.get("invented-no-network"))
            await asyncio.sleep(0)
            images.cache[("invented-no-network", False)] = sentinel
            images.sem.release()
            self.assertIs(await task, sentinel)

        asyncio.run(run())

    def test_unbound_post_cancels_avatar_work(self):
        from skyloom.widgets import PostRow

        cancelled = []

        def submit(coro, *_args, automatic_media=False):
            coro.close()
            return SimpleNamespace(
                cancel=lambda: cancelled.append(True), add_done_callback=lambda _callback: None
            )

        self.window.worker.submit = submit
        post = replace(
            self.post, images=(), author=replace(self.post.author, avatar="invented-avatar")
        )
        row = PostRow(post, self.window)
        row.cancel()
        self.assertEqual(cancelled, [True])

    def test_link_card_keeps_details_selectable_and_thumbnail_policy_scoped(self):
        from dataclasses import asdict

        from skyloom.domain import deleted_post, post_from
        from skyloom.storage import post_restore
        from skyloom.widgets import PostRow

        url = "https://example.invalid/story?q=one&part=two"
        thumb = "https://cdn.bsky.app/img/invented-preview"
        description = "An invented unabridged description. " * 30
        external = {
            "uri": url,
            "thumb": thumb,
            "title": "A <fictional> page",
            "description": description,
            "labels": [{"val": "sexual"}],
        }
        post = post_from(
            {
                "uri": self.post.uri,
                "record": {"text": "Invented link"},
                "embed": {"$type": "app.bsky.embed.external#view", "external": external},
            }
        )
        self.assertEqual(post_restore(asdict(post)), post)
        self.assertFalse(deleted_post(post).external_thumb)
        opened, copied = [], []
        self.window.open_uri = opened.append
        self.window.copy = copied.append
        self.window.settings.set_boolean("warn-labelled-content", True)
        row = PostRow(post, self.window)
        self.addCleanup(row.retire)
        self.assertFalse(self.requests)
        row.gate.show_button.emit("clicked")
        self.assertEqual(self.requests, [thumb])
        self.assertIn("example.invalid", self.labels(row))
        win = Adw.Window(content=row, default_width=360, default_height=600)
        self.addCleanup(win.destroy)
        win.present()
        self.assertTrue(settle(win))
        self.assertLessEqual(row.get_width(), 360)
        link = next(w for w in self.walk(row) if w.get_tooltip_text() == url)
        link.emit("clicked")
        self.assertEqual(opened, [url])
        info = next(w for w in self.walk(row) if w.get_tooltip_text() == "Link details")
        info.popup()
        self.assertTrue(settle(win))
        popup = info.get_popover()
        self.assertTrue(popup.get_mapped())
        self.assertLessEqual(popup.get_width(), win.get_width())
        selectable = [
            w.get_text()
            for w in self.walk(popup)
            if isinstance(w, Gtk.Label) and w.get_selectable()
        ]
        self.assertIn(description, selectable)
        self.assertIn(url, selectable)
        copy = next(
            w
            for w in self.walk(popup)
            if isinstance(w, Gtk.Button) and w.get_label() == "Copy link"
        )
        copy.emit("clicked")
        self.assertEqual(copied, [url])
        self.window.settings.set_boolean("load-images", False)
        row.bind_post(post)
        self.assertEqual(self.requests, [thumb])
        self.assertNotIn(PreviewTexture, [type(w) for w in self.walk(row)])
        row.bind_post(self.post)
        self.assertNotIn("example.invalid", self.labels(row))

    def test_external_preview_keeps_text_actions_and_parenting(self):
        from skyloom.widgets import PostRow

        row = PostRow(
            replace(self.post, external=("https://example.invalid", "Link title", "Preview")),
            self.window,
        )
        texts = self.labels(row)
        self.assertIn(self.post.text, texts)
        self.assertIn("Link title", texts)
        self.assertIn(row.action_buttons[2].count.get_label(), texts)
        self.assertEqual(row.action_buttons[2].glyph.get_icon_name(), "skyloom-like-symbolic")

    def test_explicit_mute_and_block_remain_separate(self):
        from skyloom.widgets import PostRow

        for author in (
            replace(self.post.author, muted=True),
            replace(self.post.author, blocking="at://example/block/1"),
            replace(self.post.author, blocked_by=True),
            replace(self.post.author, muted_by_list=True),
            replace(self.post.author, blocking_by_list=True),
        ):
            author = replace(author, avatar="https://cdn.bsky.app/img/invented")
            row = PostRow(replace(self.post, author=author), self.window)
            self.assertNotIn(self.post.text, self.labels(row))
            self.assertFalse(self.requests)

    def test_post_append_reports_progress_for_multiple_auto_pages(self):
        from skyloom.widgets import FeedView

        self.window.views = []
        view = FeedView(self.window)
        try:
            self.assertEqual(view.set_posts([self.post]), 1)
            view.paging.complete("two", 1)
            added = view.set_posts([self.post, replace(self.post, uri=self.post.uri + "2")])
            self.assertEqual(added, 1)
            view.paging.complete("three", added)
            self.assertTrue(view.paging.auto)
        finally:
            view.close()

    def test_native_list_recycles_post_cells_across_distant_scrolls(self):
        from unittest.mock import patch

        from skyloom.widgets import FeedView, PostRow

        bindings = {}
        original = PostRow.bind_post

        def bound(row, post):
            bindings.setdefault(row, set()).add(post.uri)
            original(row, post)

        view = FeedView(self.window)
        window = Gtk.Window(child=view, default_width=800, default_height=600)
        posts = [
            replace(
                self.post,
                uri=f"at://did:example:scroll/app.bsky.feed.post/{n}",
                text=f"Invented scroll post {n} " * 10,
                labels=(),
                images=(),
            )
            for n in range(250)
        ]
        try:
            with patch.object(PostRow, "bind_post", bound):
                view.set_posts(posts)
                window.present()
                self.assertTrue(settle(window, ready=lambda: not view.check_pending))
                for direction in ("last", "first", "last", "first"):
                    view.interaction.move(direction)
                    self.assertTrue(settle(window, ready=lambda: not view.check_pending))
                self.assertTrue(
                    any(len(uris) > 1 for uris in bindings.values()), "No cell was recycled"
                )
                for row in view.rows:
                    if isinstance(row, PostRow):
                        self.assertEqual(row.post.uri, row._value.uri)
                        self.assertEqual(row.text.get_text(), row.post.text)
        finally:
            view.close()
            window.destroy()

    def test_recycled_post_retains_controls_and_routes_only_to_current_data(self):
        from skyloom.widgets import PostRow

        first = replace(self.post, labels=(), images=(), like_uri="at://invented/like")
        row = PostRow(first, self.window)
        self.addCleanup(row.cancel)
        widgets = row.heading, row.text, row.actions, row.menu, row.author_button
        row.text.select_region(0, 10)
        row.create_post_menu(row.menu)
        row.text_press = (row.text, 0, 0, False, False)
        opened, profiles, mutations, replies = [], [], [], []
        self.window.thread = opened.append
        self.window.profile = profiles.append
        self.window.mutate = lambda post, kind: mutations.append((post, kind))
        self.window.compose = lambda **kwargs: replies.append(kwargs)
        for index in range(100):
            post = replace(
                first,
                uri=f"at://did:example:recycled/app.bsky.feed.post/{index}",
                text=f"Invented post {index}",
                author=replace(first.author, did=f"did:example:{index}", name=f"Author {index}"),
                like_uri="",
                repost_uri="",
                likes=index,
            )
            row.bind_post(post)
            self.assertEqual(
                widgets, (row.heading, row.text, row.actions, row.menu, row.author_button)
            )
            self.assertEqual(row.text.get_text(), post.text)
            self.assertFalse(row.text.get_selection_bounds()[0])
            self.assertIsNone(row.menu.get_popover())
            self.assertIsNone(row.text_press)
            self.assertFalse(row.action_buttons[2].has_css_class("reaction-selected"))
            self.assertEqual(row.action_buttons[2].glyph.get_icon_name(), "skyloom-like-symbolic")
        row.activate()
        row.author_button.emit("clicked")
        row.action_buttons[2].emit("clicked")
        row.action_buttons[0].emit("clicked")
        self.assertEqual(opened, [post.uri])
        self.assertEqual(profiles, [post.author.did])
        self.assertEqual(mutations, [(post, "like")])
        self.assertEqual(replies, [{"reply": post}])
        row.cancel()
        self.assertIsNone(row.post)
        self.assertIsNone(row._value)
        self.assertEqual(row.text.get_text(), "")
        self.assertNotIn(row, row.position_owner.rows)

    def test_recycled_post_respects_mute_and_lazy_label_disclosure(self):
        from skyloom.widgets import PostRow

        plain = replace(self.post, labels=(), images=())
        row = PostRow(plain, self.window)
        self.addCleanup(row.cancel)
        text = row.text
        row.bind_post(replace(plain, author=replace(plain.author, muted=True)))
        self.assertIn("This account is muted.", self.labels(row))
        self.assertNotIn(plain.text, self.labels(row))
        self.window.settings.set_boolean("warn-labelled-content", True)
        row.bind_post(self.post)
        gate = row.gate
        self.assertIsNone(gate.revealer.get_child())
        self.assertNotIn(plain.text, self.labels(row))
        gate.set_revealed(True)
        self.assertIs(row.text, text)
        self.assertIn(plain.text, self.labels(row))
        row.bind_post(plain)
        self.assertNotIn(gate, self.window.content_gates)
        self.assertIsNone(gate.revealer.get_child())
        self.assertIs(row.text, text)
        self.assertIn(plain.text, self.labels(row))

    def test_recycled_quote_reuses_text_and_clears_previous_binding(self):
        from skyloom.widgets import PostRow

        quote = replace(
            self.post, uri="at://did:example:quote/app.bsky.feed.post/1", labels=(), images=()
        )
        row = PostRow(replace(self.post, labels=(), images=(), quote=quote), self.window)
        self.addCleanup(row.cancel)
        child, text = row.quoted_rows[0], row.quoted_rows[0].text
        row.bind_post(replace(self.post, labels=(), images=(), quote=None))
        self.assertIsNone(child.post)
        self.assertIsNone(child.get_parent())
        newer = replace(quote, uri="at://did:example:quote/app.bsky.feed.post/2", text="New quote")
        row.bind_post(replace(self.post, labels=(), images=(), quote=newer))
        self.assertIs(row.quoted_rows[0], child)
        self.assertIs(child.text, text)
        self.assertEqual(child.text.get_text(), "New quote")

    def test_recycled_post_rejects_late_media_completion(self):
        from skyloom.widgets import PostRow

        callbacks = []

        def submit(coro, loaded, failed, *, automatic_media=False):
            coro.close()
            callbacks.append((loaded, failed))

        self.window.worker.submit = submit
        row = PostRow(self.post, self.window)
        self.addCleanup(row.cancel)
        picture = next(w for w in self.walk(row) if isinstance(w, PreviewTexture))
        loaded, failed = callbacks[-1]
        binds = []
        self.window.images.bind = lambda *args: binds.append(args)
        row.bind_post(replace(self.post, labels=(), images=(), text="New binding"))
        loaded(object())
        failed("Late failure")
        self.assertFalse(binds)
        self.assertIsNone(picture.get_paintable())
        self.assertIn("New binding", self.labels(row))

    def test_image_aspect_geometry_is_bounded_and_survives_decode_and_eviction(self):
        from gi.repository import Gdk, GLib

        from skyloom.domain import Media
        from skyloom.widgets import ImagePreview

        picture = PreviewTexture()
        preview = ImagePreview(picture)
        for width, height, expected in [
            (800, 400, 240),
            (800, 800, 480),
            (800, 1200, 560),
            (8000, 100, 160),
        ]:
            preview.set_media(Media("invented", "", width=width, height=height))
            reserved = preview.measure(Gtk.Orientation.VERTICAL, 480)[:2]
            self.assertEqual(reserved, (expected, expected))
            texture = Gdk.MemoryTexture.new(
                8, 8, Gdk.MemoryFormat.R8G8B8A8, GLib.Bytes.new(bytes([0, 0, 0, 255]) * 64), 32
            )
            picture.set_paintable(texture)
            self.assertEqual(preview.measure(Gtk.Orientation.VERTICAL, 480)[:2], reserved)
            picture.set_paintable(None)
            self.assertEqual(preview.measure(Gtk.Orientation.VERTICAL, 480)[:2], reserved)
        preview.set_media(Media("invented", "", width=800, height=1200))
        self.assertEqual(preview.measure(Gtk.Orientation.VERTICAL, 320)[:2], (480, 480))
        placeholder = Gtk.Label(label="View image")
        preview.set_child(placeholder)
        self.assertEqual(preview.measure(Gtk.Orientation.VERTICAL, 320)[:2], (480, 480))

    def test_failed_image_keeps_reserved_geometry_and_view_action(self):
        from skyloom.widgets import PostRow

        failures = []

        def submit(coro, loaded, failed, *, automatic_media=False):
            coro.close()
            failures.append(failed)

        self.window.worker.submit = submit
        row = PostRow(self.post, self.window)
        picture = next(widget for widget in self.walk(row) if isinstance(widget, PreviewTexture))
        preview = picture.get_parent()
        viewer = preview.get_parent()
        reserved = preview.measure(Gtk.Orientation.VERTICAL, 480)[:2]
        failures[-1]("Invented download failure")
        self.assertIs(viewer.get_child(), preview)
        self.assertTrue(viewer.get_visible())
        self.assertEqual(preview.measure(Gtk.Orientation.VERTICAL, 480)[:2], reserved)
        self.assertIn("unavailable", viewer.get_tooltip_text())
        opened = []
        self.window.view_media = opened.append
        viewer.emit("clicked")
        self.assertEqual(opened, list(self.post.images))
        row.cancel()

    def test_images_off_has_a_named_explicit_view_action(self):
        from skyloom.widgets import PostRow

        self.window.settings.set_boolean("load-images", False)
        row = PostRow(
            replace(self.post, images=(replace(self.post.images[0], alt=""),)), self.window
        )
        self.assertIn("View image", self.labels(row))
        self.assertFalse(self.requests)
        self.assertFalse(any(text.startswith("ALT") for text in self.labels(row)))

    def test_image_grid_reflows_recycled_cells_and_activates_in_post_order(self):
        from skyloom.widgets import PostRow

        image = self.post.images[0]
        images = tuple(replace(image, alt=f"Invented photo {n}") for n in range(4))
        post = replace(self.post, labels=(), images=images)
        self.window.settings.set_boolean("load-images", False)
        row = PostRow(post, self.window)
        self.addCleanup(row.cancel)
        opened = []
        self.window.view_media = lambda *args: opened.append(args)
        layouts = {
            4: [(0, 0, 1, 1), (1, 0, 1, 1), (0, 1, 1, 1), (1, 1, 1, 1)],
            3: [(0, 0, 2, 1), (0, 1, 1, 1), (1, 1, 1, 1)],
            2: [(0, 0, 1, 1), (1, 0, 1, 1)],
            1: [(0, 0, 1, 1)],
            0: [],
        }
        cells = tuple(row.media_cells)
        for count in (4, 3, 1, 2, 0, 4):
            with self.subTest(count=count):
                row.bind_post(replace(post, images=images[:count]))
                self.assertEqual(tuple(row.media_cells), cells)
                self.assertEqual(row.image_grid.get_visible(), bool(count))
                visible = [cell for cell in cells if cell.get_visible()]
                self.assertEqual(
                    [tuple(row.image_grid.query_child(cell)) for cell in visible],
                    layouts[count],
                )
                if count > 1:
                    visible[-1].viewer.emit("clicked")
                    self.assertEqual(opened[-1], (images[:count], count - 1))
                    for cell in visible:
                        self.assertLessEqual(
                            cell.preview.measure(Gtk.Orientation.VERTICAL, 900)[1], 200
                        )
        self.assertFalse(self.requests)

    def test_alt_text_preference_and_recycled_image(self):
        from skyloom.widgets import PostRow

        self.assertFalse(self.window.settings.get_boolean("show-alt-text"))
        row = PostRow(self.post, self.window)
        self.assertIsNone(row.media_cells[0].alt)
        self.assertEqual(row.media_cells[0].pic.get_alternative_text(), self.post.images[0].alt)
        opened = []
        self.window.view_media = opened.append
        row.media_cells[0].viewer.emit("clicked")
        self.assertEqual(opened, list(self.post.images))
        self.window.settings.set_boolean("show-alt-text", True)
        row.bind_post(self.post)
        caption = row.media_cells[0].alt
        self.assertTrue(caption.get_visible())
        self.assertEqual(caption.get_label(), "ALT · " + self.post.images[0].alt)
        self.window.settings.set_boolean("show-alt-text", False)
        row.bind_post(self.post)
        self.assertFalse(caption.get_visible())
        self.assertEqual(caption.get_label(), "")
        row.cancel()

    def test_empty_alt_has_no_visible_alt_section(self):
        from skyloom.widgets import PostRow

        self.window.settings.set_boolean("show-alt-text", True)
        images = (replace(self.post.images[0], alt=""), replace(self.post.images[0], alt="  "))
        row = PostRow(replace(self.post, images=images), self.window)
        texts = self.labels(row)
        self.assertFalse(any(text.startswith("ALT") or "No description" in text for text in texts))

    def test_decoded_preview_arrival_and_eviction_only_redraw_without_relayout(self):
        from gi.repository import Gdk, GLib

        from skyloom.widgets import ImagePreview

        class MeasuredPreview(ImagePreview):
            measures = 0
            allocations = 0

            def do_measure(self, orientation, for_size):
                self.measures += 1
                return super().do_measure(orientation, for_size)

            def do_size_allocate(self, *args):
                self.allocations += 1
                return super().do_size_allocate(*args)

        picture = PreviewTexture()
        picture.set_alternative_text("Invented preview description")
        self.assertEqual(picture.get_alternative_text(), "Invented preview description")
        self.assertEqual(picture.get_accessible_role(), Gtk.AccessibleRole.IMG)
        preview = MeasuredPreview(picture)
        window = Adw.Window(content=preview, default_width=480, default_height=360)
        self.addCleanup(window.destroy)
        self.assertTrue(settle(window))
        geometry = (preview.get_width(), preview.get_height())
        preview.measures = preview.allocations = 0
        for width, height in ((8, 16), (16, 8), (12, 12)):
            texture = Gdk.MemoryTexture.new(
                width,
                height,
                Gdk.MemoryFormat.R8G8B8A8,
                GLib.Bytes.new(bytes([64, 128, 192, 255]) * width * height),
                width * 4,
            )
            picture.set_paintable(texture)
            self.assertTrue(settle(window))
            self.assertIs(picture.get_paintable(), texture)
            picture.set_paintable(None)
            self.assertTrue(settle(window))
            self.assertEqual((preview.get_width(), preview.get_height()), geometry)
        self.assertEqual(preview.measures, 0)
        self.assertEqual(preview.allocations, 0)

    def test_active_mixed_media_window_does_not_recycle_during_long_scroll(self):
        from unittest.mock import patch

        from gi.repository import GLib

        from skyloom.domain import POST_WINDOW, Media, Page, Pager, Video
        from skyloom.widgets import FeedView, PostRow

        self.window.generation = 1
        self.window.settings.set_boolean("load-images", False)
        posts = [
            replace(
                self.post,
                uri=self.post.uri + f"/mixed-{i}",
                labels=(),
                quote=None,
                text=f"Invented mixed-media post {i}. " * 3,
                images=(Media("invented", "Portrait photo", width=800, height=1200),)
                if i % 2
                else (),
                video=Video(
                    "https://video.invalid/invented.m3u8", "Landscape video", width=1600, height=900
                )
                if not i % 2
                else None,
            )
            for i in range(250)
        ]
        pager = Pager()
        for start in range(0, len(posts), 25):
            pager.merge(Page(tuple(posts[start : start + 25]), str(start + 25)))
        self.assertEqual(len(pager.posts), POST_WINDOW)
        view = FeedView(self.window)
        window = Gtk.Window(child=view, default_width=800, default_height=600)
        bindings = []
        original = PostRow.bind_post

        def bound(row, post):
            bindings.append(post.uri)
            original(row, post)

        try:
            with patch.object(PostRow, "bind_post", bound):
                view.set_posts(pager.posts)
                view.paging.complete(None, len(pager.posts))
                self.assertTrue(settle(window, ready=lambda: not view.check_pending))
                self.assertLess(view.flat.get_n_items(), 200)
                initial = len(bindings)
                loop = GLib.MainLoop()
                steps = 0

                def scroll(*_args):
                    nonlocal steps
                    adjustment = view.scroll.get_vadjustment()
                    adjustment.set_value(adjustment.get_value() + (420 if steps < 70 else -420))
                    steps += 1
                    if steps == 140:
                        loop.quit()
                        return False
                    return True

                window.add_tick_callback(scroll)
                loop.run()
                self.assertEqual(
                    len(bindings), initial, "Mixed heights caused native row recycling"
                )
                self.assertEqual(len(view.rows), initial + 1)  # includes the pager footer
        finally:
            view.close()
            window.destroy()


@unittest.skipUnless(DISPLAY, "GNOME GTK display required")
class PagingWidgetTests(unittest.TestCase):
    def test_feed_end_requires_terminal_success_and_retained_posts(self):
        from skyloom.pagination import AutoPager
        from skyloom.widgets import PageFooter

        view = SimpleNamespace(
            feed=object(),
            model=Gio.ListStore.new(Gtk.Label),
            footers=WeakSet(),
            paging=AutoPager(lambda: None),
            pause_reason=lambda: "",
        )
        footer = PageFooter(view)
        self.assertFalse(footer.end.get_visible())
        view.model.append(Gtk.Label(label="Invented post"))
        view.paging.complete(None, 1)
        footer.sync()
        self.assertTrue(footer.end.get_visible())
        for cursor, added in (("next", 1), ("next", 0)):
            view.paging.complete(cursor, added)
            footer.sync()
            self.assertFalse(footer.end.get_visible())
        view.paging.complete(None, 1)
        view.paging.begin()
        footer.sync()
        self.assertFalse(footer.end.get_visible())
        view.paging.fail("Offline")
        footer.sync()
        self.assertFalse(footer.end.get_visible())
        self.assertTrue(footer.more.get_visible())
        view.paging.complete(None, 1)
        view.paging.manual_available = True
        footer.sync()
        self.assertFalse(footer.end.get_visible())
        view.paging.manual_available = False
        view.feed = None
        footer.sync()
        self.assertFalse(footer.end.get_visible())
        view.feed = object()
        view.model.remove_all()
        footer.sync()
        self.assertFalse(footer.end.get_visible())

    def flush(self):
        self.assertTrue(
            settle(self.native_window, ready=lambda: not self.native_view.check_pending),
            "Native paging window did not finish rendering/checking",
        )

    def test_single_virtualised_surface_appends_and_fallback_retries(self):
        from skyloom.widgets import FeedView

        view = FeedView(
            SimpleNamespace(views=[]), render=lambda n: Gtk.Label(label=str(n), height_request=40)
        )
        window = Adw.Window(content=view, default_width=1000, default_height=600)
        self.native_window, self.native_view = window, view
        calls = []
        view.load_more = lambda: calls.append(True)
        try:
            view.paging.begin()
            window.present()
            self.flush()
            view.set_items(list(range(40)), lambda n: n)
            first = view.model.get_item(0)
            view.paging.complete("next", 40)
            window.present()
            self.flush()
            self.assertFalse(calls)
            self.assertTrue(all(not footer.more.get_visible() for footer in view.footers))
            self.assertIs(view.scroll.get_child(), view.list)
            self.assertEqual(view.flat.get_n_items(), 41)
            adjustment = view.scroll.get_vadjustment()
            adjustment.set_value(adjustment.get_upper() - adjustment.get_page_size())
            self.flush()
            self.assertEqual(len(calls), 1)
            self.assertTrue(view.paging.busy)
            view.set_items(list(range(100)), lambda n: n)
            self.assertIs(view.model.get_item(0), first)
            view.paging.complete("last", 60)
            self.flush()
            self.assertEqual(len(calls), 1)
            adjustment.set_value(adjustment.get_upper() - adjustment.get_page_size())
            self.flush()
            self.assertEqual(len(calls), 2)
            view.paging.fail("Try later")
            self.flush()
            self.assertEqual(len(calls), 2)
            footer = next(iter(view.footers))
            self.assertTrue(footer.more.get_visible())
            footer.more.emit("clicked")
            self.assertEqual(len(calls), 3)
            view.paging.complete(None, 0)
        finally:
            view.close()
            window.destroy()
