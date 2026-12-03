"""A responsive composer with durable drafts and guarded close/send operations."""

import asyncio
import threading
from dataclasses import asdict, replace

from gi.repository import Adw, Gio, GLib, Gtk

from .keyboard import match
from .richtext import counts, validate
from .service import Attachment
from .storage import post_restore
from .video_upload import VideoAttachment, VideoPublish, VideoPublishCancelled
from .widgets import box, button, label


class Composer(Adw.Dialog):
    def __init__(self, window, reply=None, quote=None, draft_key=None):
        super().__init__(
            title="Reply" if reply else "Quote post" if quote else "New post",
            content_width=620,
            content_height=620,
            can_close=False,
        )
        self.window, self.reply, self.quote = window, reply, quote
        self.account = window.service.account
        self.generation = window.generation
        self.key = "reply:" + reply.uri if reply else "quote:" + quote.uri if quote else "new"
        self.key = draft_key or self.key
        self.attachments = []
        self.video = None
        self.preparing = False
        self.prepare_cancel = None
        self.sending = False
        self.video_publish = None
        self.ready = False
        self.closed = False
        self.saving_close = False
        self.save_timer = None
        self.revision = 0
        self.toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False)
        self.cancel_button = button("", "Keep or discard draft", self.close, "Cancel")
        self.send_button = button("", "Publish post (Ctrl+Enter)", self.send, "Post")
        self.send_button.add_css_class("suggested-action")
        self.send_button.set_sensitive(False)
        header.pack_start(self.cancel_button)
        header.pack_end(self.send_button)
        self.toolbar.add_top_bar(header)
        content = box(spacing=16, margin=20)
        self.context_label = box(spacing=6)
        content.append(self.context_label)
        if reply or quote:
            p = reply or quote
            self.context_label.append(
                label(("Replying to " if reply else "Quoting ") + p.author.name, "heading")
            )
            self.context_label.append(label(p.text[:200], "dim-label", lines=3))
        if window.demo:
            content.append(label("Demo · posts stay on this computer", "dim-label"))
        self.editor = Gtk.TextView(
            wrap_mode=Gtk.WrapMode.WORD_CHAR,
            top_margin=10,
            bottom_margin=10,
            left_margin=10,
            right_margin=10,
            hexpand=True,
            vexpand=True,
        )
        self.editor.update_property([Gtk.AccessibleProperty.LABEL], ["Post text"])
        self.editor.set_size_request(-1, 160)
        self.editor.set_editable(False)
        self.buffer = self.editor.get_buffer()
        self.buffer.set_enable_undo(True)
        self.buffer.connect("changed", self.changed)
        content.append(self.editor)
        self.attach_box = Gtk.FlowBox(
            selection_mode=Gtk.SelectionMode.NONE,
            homogeneous=True,
            min_children_per_line=1,
            max_children_per_line=2,
            row_spacing=10,
            column_spacing=10,
        )
        content.append(self.attach_box)
        footer = Adw.WrapBox(child_spacing=6, line_spacing=6)
        self.add = button(
            "insert-image-symbolic", "Attach JPEG or PNG image", self.choose_image, "Add image"
        )
        self.add.set_sensitive(False)
        footer.append(self.add)
        self.add_video = button(
            "camera-video-symbolic", "Attach an MP4 video", self.choose_video, "Add video"
        )
        self.add_video.set_sensitive(False)
        footer.append(self.add_video)
        self.count = label("", "dim-label", hexpand=True, xalign=1)
        content.append(footer)
        content.append(self.count)
        self.feedback = label("Loading saved draft…", "dim-label", selectable=True)
        content.append(self.feedback)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=content)
        self.toolbar.set_content(scroll)
        self.set_child(self.toolbar)
        self.connect("close-attempt", self.close_attempt)
        self.connect("closed", self.on_closed)
        key = Gtk.EventControllerKey()
        key.connect("key-pressed", self.key_pressed)
        self.add_controller(key)
        self.load_request = self.window.worker.submit(
            window.service.draft_get(self.key), self.loaded, self.load_error
        )

    def key_pressed(self, _controller, keyval, _code, state):
        if (binding := match(keyval, state, "composer")) and binding.command == "publish":
            if self.send_button.get_sensitive():
                self.send()
            return True
        return False

    def text(self):
        return self.buffer.get_text(self.buffer.get_start_iter(), self.buffer.get_end_iter(), True)

    def alive(self):
        return (
            not self.closed
            and self.window.generation == self.generation
            and self.window.service.account is self.account
        )

    def validation(self):
        return validate(self.text(), self.attachments, self.video)

    def loaded(self, saved):
        self.load_request = None
        if not self.alive():
            return
        try:
            text = saved.get("text", "")
            attachments = [Attachment(**x) for x in saved.get("attachments", [])]
            video = VideoAttachment(**saved["video"]) if saved.get("video") else None
            reply = post_restore(saved["reply"]) if saved.get("reply") else None
            quote = post_restore(saved["quote"]) if saved.get("quote") else None
            media = [*attachments, video] if video else attachments
            if not isinstance(text, str) or any(
                not isinstance(item.path, str) or not isinstance(item.alt, str) for item in media
            ):
                raise TypeError
            if video and not isinstance(video.duration, (int, float)):
                raise TypeError
            if any(
                not isinstance(post.author.name, str) or not isinstance(post.text, str)
                for post in (reply, quote)
                if post
            ):
                raise TypeError
        except AttributeError, KeyError, TypeError, ValueError, RecursionError:
            self.load_error("The saved draft could not be read.")
            return
        if reply or quote:
            self.reply, self.quote = reply, quote
            while child := self.context_label.get_first_child():
                self.context_label.remove(child)
            p = self.reply or self.quote
            self.context_label.append(
                label(("Replying to " if self.reply else "Quoting ") + p.author.name, "heading")
            )
            self.context_label.append(label(p.text[:200], "dim-label", lines=3))
            self.set_title("Reply" if self.reply else "Quote post")
        self.buffer.set_text(text)
        self.attachments = attachments
        self.video = video
        self.ready = True
        self.editor.set_editable(True)
        self.render_attachments()
        self.update_controls()
        self.editor.grab_focus()

    def load_error(self, msg):
        self.load_request = None
        if not self.alive():
            return
        self.feedback.set_label("Couldn’t restore the draft. " + msg)

    def snapshot(self):
        if not self.text().strip() and not self.attachments and self.video is None:
            return {}
        return {
            "text": self.text(),
            "attachments": [asdict(a) for a in self.attachments],
            "video": asdict(self.video) if self.video else None,
            "reply": asdict(self.reply) if self.reply else None,
            "quote": asdict(self.quote) if self.quote else None,
        }

    def changed(self, *_args):
        if not self.ready or not self.alive() or self.saving_close:
            return
        self.revision += 1
        self.update_controls()
        if self.save_timer:
            GLib.source_remove(self.save_timer)
        self.save_timer = GLib.timeout_add(450, self.autosave)

    def update_controls(self):
        n, size = counts(self.text())
        self.count.set_label(f"{300 - n} characters · {size}/3000 bytes")
        error = self.validation()
        self.feedback.set_label(error or "Draft saves automatically on this device.")
        self.update_send_sensitivity()
        self.add.set_sensitive(
            len(self.attachments) < 4
            and self.video is None
            and not self.sending
            and not self.preparing
        )
        self.add_video.set_sensitive(
            not self.attachments and self.video is None and not self.sending and not self.preparing
        )

    def update_send_sensitivity(self):
        self.send_button.set_sensitive(
            self.ready
            and self.alive()
            and not self.saving_close
            and not self.window.read_only
            and not self.sending
            and not self.preparing
            and not self.validation()
        )

    def autosave(self):
        self.save_timer = None
        if not self.ready or not self.alive() or self.saving_close:
            return False

        def failed(msg):
            if self.alive() and not self.saving_close:
                self.feedback.set_label("Draft not saved. " + msg)

        self.window.worker.submit(
            self.window.service.draft_save(self.key, self.snapshot()),
            error=failed,
        )
        return False

    def choose_image(self):
        if (
            not self.ready
            or not self.alive()
            or self.saving_close
            or self.sending
            or self.video is not None
            or self.preparing
            or len(self.attachments) >= 4
        ):
            return
        service, account = self.window.service, self.account
        storage = service.storage
        token = storage.token(account.did)
        chooser = Gtk.FileDialog(title="Choose an image")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        f = Gtk.FileFilter(name="JPEG and PNG images")
        f.add_mime_type("image/jpeg")
        f.add_mime_type("image/png")
        filters.append(f)
        chooser.set_filters(filters)

        def picked(dialog, result):
            try:
                file = dialog.open_finish(result)
            except GLib.Error:
                return
            if (
                not self.alive()
                or self.saving_close
                or self.sending
                or not file
                or not file.get_path()
                or self.video is not None
                or self.preparing
                or len(self.attachments) >= 4
            ):
                return
            self.preparing = True
            self.add.set_sensitive(False)
            self.add_video.set_sensitive(False)
            self.update_send_sensitivity()

            async def make():
                return await asyncio.to_thread(
                    storage.run, account.did, token, "prepare_image", file.get_path()
                )

            def ready(path):
                if self.alive():
                    self.preparing = False
                    if path is not None:
                        self.attachments.append(Attachment(path, ""))
                        self.render_attachments()
                        self.changed()
                    else:
                        self.update_controls()

            def failed(msg):
                if self.alive():
                    self.preparing = False
                    self.update_controls()
                    self.feedback.set_label(msg)

            self.window.worker.submit(make(), ready, failed)

        chooser.open(self.window, None, picked)

    def choose_video(self):
        if (
            not self.ready
            or not self.alive()
            or self.saving_close
            or self.sending
            or self.preparing
            or self.attachments
            or self.video is not None
        ):
            return
        service, account = self.window.service, self.account
        storage, token = service.storage, service.storage.token(account.did)
        chooser = Gtk.FileDialog(title="Choose an MP4 video")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        file_filter = Gtk.FileFilter(name="MP4 videos")
        file_filter.add_mime_type("video/mp4")
        filters.append(file_filter)
        chooser.set_filters(filters)

        def picked(dialog, result):
            try:
                file = dialog.open_finish(result)
            except GLib.Error:
                return
            if (
                not self.alive()
                or self.saving_close
                or self.sending
                or not file
                or not file.get_path()
                or self.attachments
                or self.preparing
                or self.video is not None
            ):
                return
            self.preparing = True
            self.prepare_cancel = threading.Event()
            cancel = self.prepare_cancel
            self.changed()
            self.feedback.set_label("Preparing video… The original file is unchanged.")

            async def make():
                return await asyncio.to_thread(
                    storage.run, account.did, token, "prepare_video", file.get_path(), cancel
                )

            def ready(video):
                if self.alive():
                    self.preparing = False
                    self.prepare_cancel = None
                    self.video = video
                    self.render_attachments()
                    self.changed()

            def failed(msg):
                if self.alive():
                    self.preparing = False
                    self.prepare_cancel = None
                    self.changed()
                    self.feedback.set_label(msg)

            self.window.worker.submit(make(), ready, failed)

        chooser.open(self.window, None, picked)

    def render_attachments(self):
        while child := self.attach_box.get_first_child():
            self.attach_box.remove(child)
        if self.video is not None:
            group = box(spacing=8, margin=8)
            group.add_css_class("card")
            group.append(label(f"Video · {self.video.duration:.0f} seconds", "heading"))
            group.append(label("Description required", "caption"))
            description = Gtk.Entry(
                text=self.video.alt, placeholder_text="Describe what matters in this video"
            )
            description.update_property([Gtk.AccessibleProperty.LABEL], ["Video description"])

            def describe(entry):
                if self.video is not None:
                    self.video = replace(self.video, alt=entry.get_text())
                    self.changed()

            description.connect("changed", describe)
            group.append(description)

            def preview():
                from .domain import Video
                from .video_player import open_video

                open_video(self.window, Video(self.video.path, self.video.alt, local=True))

            group.append(
                button("media-playback-start-symbolic", "Preview video", preview, "Preview")
            )

            def remove_video():
                self.video = None
                self.render_attachments()
                self.changed()

            group.append(
                button("edit-delete-symbolic", "Remove video", remove_video, "Remove video")
            )
            self.attach_box.append(group)
        for index, attachment in enumerate(self.attachments):
            group = box(spacing=8, margin=8)
            group.add_css_class("card")
            preview = Gtk.Picture(
                can_shrink=True, height_request=90, content_fit=Gtk.ContentFit.CONTAIN
            )
            group.append(Adw.Clamp(maximum_size=200, tightening_threshold=160, child=preview))

            def loaded(pix, pic=preview):
                if self.alive():
                    pic.set_paintable(pix)

            def failed(msg):
                if self.alive():
                    self.feedback.set_label("Preview unavailable. " + msg)

            self.window.worker.submit(
                self.window.images.get(attachment.path, local=True),
                loaded,
                failed,
            )
            alt = Gtk.Entry(
                placeholder_text="Describe what matters in this image",
                text=attachment.alt,
                max_length=2000,
                width_chars=12,
                max_width_chars=16,
            )
            alt.update_property(
                [Gtk.AccessibleProperty.LABEL], [f"Description for image {index + 1}"]
            )

            def edited(entry, i=index):
                if i < len(self.attachments):
                    self.attachments[i] = Attachment(self.attachments[i].path, entry.get_text())
                    self.changed()

            alt.connect("changed", edited)
            group.append(label(f"Image {index + 1} · description required", "caption"))
            group.append(alt)

            def remove(i=index):
                self.attachments.pop(i)
                self.render_attachments()
                self.changed()

            group.append(
                button("edit-delete-symbolic", f"Remove image {index + 1}", remove, "Remove image")
            )
            self.attach_box.append(group)

    def send(self):
        if (
            not self.ready
            or not self.alive()
            or self.saving_close
            or self.preparing
            or self.sending
            or self.window.read_only
            or self.validation()
        ):
            return
        self.sending = True
        self.send_button.set_sensitive(False)
        self.add.set_sensitive(False)
        self.add_video.set_sensitive(False)
        self.editor.set_editable(False)
        self.attach_box.set_sensitive(False)
        self.feedback.set_label("Saving draft…" if self.video else "Publishing…")
        if self.save_timer:
            GLib.source_remove(self.save_timer)
            self.save_timer = None

        service, account = self.window.service, self.account
        snapshot, text = self.snapshot(), self.text()
        attachments, video = tuple(self.attachments), self.video
        draft_saved = False

        def show_phase(phase):
            if self.alive() and self.video_publish is progress and not progress.cancelled:
                self.feedback.set_label(phase)
                self.feedback.announce(phase, Gtk.AccessibleAnnouncementPriority.MEDIUM)
                if progress.posting:
                    self.publish_cancel_button("Cancel", False)
            return False

        progress = VideoPublish(lambda phase: GLib.idle_add(show_phase, phase)) if video else None
        self.video_publish = progress
        self.publish_cancel_button("Cancel upload" if progress else "Cancel", bool(progress))

        def send():
            kwargs = {"video": video, "video_publish": progress} if progress else {}
            return service.send(
                text, attachments, self.reply, self.quote, expected_account=account, **kwargs
            )

        async def publish():
            nonlocal draft_saved
            if service.account is not account:
                return None
            await service.draft_save(self.key, snapshot)
            draft_saved = True
            if service.account is not account:
                return None
            result = await progress.run(send) if progress else await send()
            cleanup_failed = False
            if service.account is account:
                try:
                    await service.draft_save(self.key, {})
                except Exception:  # noqa: BLE001 — publishing succeeded; never invite a duplicate retry.
                    cleanup_failed = True
            return result, cleanup_failed

        def success(outcome):
            if not self.alive():
                return
            if outcome and outcome[1]:
                self.window.toast(
                    "Post published. The saved draft could not be cleared; remove it before publishing again."
                )
            else:
                self.window.toast("Demo post added" if self.window.demo else "Post published")
            self.force_close()
            self.window.thread_cache.clear()
            current = self.window.interactions.current_view(mapped=False)
            if current and current not in self.window.feed_views.values():
                current.refresh()
            self.window.refresh()

        def failure(msg):
            if not self.alive():
                return
            self.sending = False
            self.video_publish = None
            self.publish_cancel_button("Cancel", True)
            self.editor.set_editable(True)
            self.attach_box.set_sensitive(True)
            self.changed()
            if draft_saved and progress and progress.cancelled:
                msg = str(VideoPublishCancelled())
                self.editor.grab_focus()
            elif draft_saved:
                msg += (
                    " Your draft is saved. If the connection failed, check your profile "
                    "before trying again to avoid a duplicate."
                )
            else:
                msg += " Publishing did not start. Your edits are still open in the composer."
            self.feedback.set_label(msg)

        self.window.worker.submit(publish(), success, failure)

    def publish_cancel_button(self, text, sensitive):
        self.cancel_button.set_label(text)
        description = "Keep or discard draft" if text == "Cancel" else "Cancel video publishing"
        self.cancel_button.set_tooltip_text(description)
        self.cancel_button.update_property([Gtk.AccessibleProperty.LABEL], [description])
        self.cancel_button.set_sensitive(sensitive)

    def close_attempt(self, *_args):
        if self.closed:
            return
        if not self.alive() or not self.ready:
            self.force_close()
            return
        if self.saving_close:
            return
        if self.sending:
            if self.video_publish and self.video_publish.cancel():
                self.publish_cancel_button("Cancel upload", False)
                self.feedback.set_label("Cancelling video publishing…")
            return
        if not self.text().strip() and not self.attachments and self.video is None:
            if self.revision:
                self.save_and_close({})
            else:
                self.force_close()
            return
        alert = Adw.AlertDialog(
            heading="Keep this draft?",
            body="Keep it on this device to finish later, or discard it.",
        )
        alert.add_response("cancel", "Continue writing")
        alert.add_response("discard", "Discard")
        alert.add_response("keep", "Keep draft")
        alert.set_response_appearance("discard", Adw.ResponseAppearance.DESTRUCTIVE)
        alert.set_default_response("keep")
        alert.set_close_response("cancel")

        def response(_a, value):
            if value in ("keep", "discard"):
                self.save_and_close(self.snapshot() if value == "keep" else {})

        alert.connect("response", response)
        alert.present(self.window)

    def save_and_close(self, snapshot):
        if not self.ready or not self.alive() or self.saving_close:
            return
        self.saving_close = True
        if self.save_timer:
            GLib.source_remove(self.save_timer)
            self.save_timer = None
        self.set_sensitive(False)

        def saved(_):
            if not self.closed:
                self.force_close()

        def failed(msg):
            if self.alive():
                self.saving_close = False
                self.set_sensitive(True)
                self.update_controls()
                self.feedback.set_label(msg)

        self.window.worker.submit(self.window.service.draft_save(self.key, snapshot), saved, failed)

    def on_closed(self, *_args):
        self.closed = True
        if self.load_request is not None:
            self.load_request.cancel()
            self.load_request = None
        if self.prepare_cancel is not None:
            self.prepare_cancel.set()
        if self.save_timer:
            GLib.source_remove(self.save_timer)
            self.save_timer = None
        if self.window.composer is self:
            self.window.composer = None
