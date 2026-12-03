"""Composer draft restoration and publish completion."""

import asyncio
import unittest

from gtk_support import DISPLAY
from startup_fixture import StartupFixture


@unittest.skipUnless(DISPLAY, "GNOME GTK display required")
class ComposerCompletion(StartupFixture, unittest.TestCase):
    def test_closing_while_loading_keeps_editor_inactive_and_leaves_storage_untouched(self):
        self.open(self.restored_account)
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.window.show_offline(False)
        writes = []

        async def load(_key):
            await asyncio.Event().wait()

        async def save(*args):
            writes.append(args)

        self.app.service.draft_get = load
        self.app.service.draft_save = save
        self.window.compose(draft_key="invented-pending-restore")
        editor = self.window.composer
        self.addCleanup(editor.force_close)
        request = editor.load_request
        self.assertFalse(editor.editor.get_editable())
        self.assertFalse(editor.add.get_sensitive())
        self.assertFalse(editor.add_video.get_sensitive())
        self.assertFalse(editor.send_button.get_sensitive())
        editor.close()
        self.wait(lambda: self.window.composer is None)
        self.assertTrue(request.cancelled())
        self.assertEqual(writes, [])

    def test_failed_restore_closes_without_erasing_saved_draft(self):
        from skyloom.errors import UserError

        self.open(self.restored_account)
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.window.show_offline(False)
        key = "invented-failed-restore"
        service = self.app.service
        original_load = service.draft_get
        saved = {"text": "An invented draft that could not be read"}
        self.app.worker.submit(service.draft_save(key, saved)).result(timeout=2)

        async def fail_load(_key):
            raise UserError("Invented draft read failure")

        service.draft_get = fail_load
        self.window.compose(draft_key=key)
        editor = self.window.composer
        self.addCleanup(editor.force_close)
        self.wait(lambda: "Invented draft read failure" in editor.feedback.get_text())
        self.assertFalse(editor.ready)
        self.assertFalse(editor.editor.get_editable())
        self.assertFalse(editor.add.get_sensitive())
        self.assertFalse(editor.add_video.get_sensitive())
        editor.close()
        self.wait(lambda: self.window.composer is None)

        service.draft_get = original_load
        self.window.compose(draft_key=key)
        restored = self.window.composer
        self.addCleanup(restored.force_close)
        self.wait(lambda: restored.ready)
        self.assertEqual(restored.text(), saved["text"])
        self.assertIsNone(restored.save_timer)

    def test_unsaved_publish_reports_edits_are_open_and_skips_network(self):
        from skyloom.errors import UserError

        self.open(self.restored_account)
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.window.show_offline(False)
        self.window.compose(draft_key="invented-pre-publish-save-failure")
        editor = self.window.composer
        self.addCleanup(editor.force_close)
        self.wait(lambda: editor.ready)
        sends = []

        async def fail_save(*_args):
            raise UserError("Invented draft save failure")

        async def send(*args, **_kwargs):
            sends.append(args)

        self.app.service.draft_save = fail_save
        self.app.service.send = send
        editor.buffer.set_text("An unsaved revision")
        editor.send()
        self.wait(lambda: not editor.sending)
        self.assertEqual(sends, [])
        self.assertEqual(editor.text(), "An unsaved revision")
        self.assertTrue(editor.editor.get_editable())
        self.assertIn("Publishing did not start", editor.feedback.get_text())

    def test_published_post_closes_composer_refreshes_profile_and_reports_cleanup_separately(self):
        self.open(self.restored_account)
        self.wait(lambda: self.window.stack.get_visible_child_name() == "shell")
        self.window.show_offline(False)
        self.window.profile(self.account.did)
        page = self.window.nav.get_visible_page()
        self.wait(lambda: hasattr(page, "profile_edit"))
        refreshes, messages, attempts = [], [], []
        page.content_view.refresh = lambda: refreshes.append("profile")
        self.window.toast = messages.append
        original_save, original_send = self.app.service.draft_save, self.app.service.send

        async def save(key, value):
            if not value:
                raise OSError("Invented local storage failure after publishing")
            return await original_save(key, value)

        async def send(*args, **kwargs):
            attempts.append(args[0])
            return await original_send(*args, **kwargs)

        self.app.service.draft_save = save
        self.app.service.send = send
        self.window.compose(draft_key="invented-publish-cleanup")
        editor = self.window.composer
        self.addCleanup(editor.force_close)
        self.wait(lambda: editor.ready)
        editor.buffer.set_text("Invented successful post")
        editor.send()
        self.wait(lambda: self.window.composer is None)
        self.assertEqual(attempts, ["Invented successful post"])
        self.assertEqual(refreshes, ["profile"])
        self.assertTrue(any("Post published" in m and "draft" in m for m in messages))
        self.assertFalse(any("draft is kept" in m for m in messages))
