"""Transient feed ordering, arrivals and gap traversal, separate from checkpoints."""

from gi.repository import Adw

from .feed_state import FeedGap


class FeedCoordination:
    def __init__(self, window, view, feed):
        self.window, self.view, self.feed = window, view, feed
        self.startup = True
        self.unseen = set()
        self.gap_states = {}
        self.gap_attempted = set()
        self.refresh_error = None
        unmap = view.connect("unmap", self.clear_refresh_error)
        view.cleanups.append(lambda: view.disconnect(unmap))
        view.cleanups.append(self.clear_refresh_error)

    def clear_refresh_error(self, *_args):
        toast, self.refresh_error = self.refresh_error, None
        if toast is not None:
            toast.dismiss()

    def refresh_failed(self, message):
        if self.window.interactions.current_view() is not self.view:
            return
        self.clear_refresh_error()
        generation = self.window.generation
        toast = Adw.Toast(
            title=f"Couldn’t load newest posts. {message}",
            button_label="Try again",
            use_markup=False,
        )
        self.refresh_error = toast

        def retry(_toast):
            if (
                self.refresh_error is toast
                and generation == self.window.generation
                and self.window.interactions.current_view() is self.view
            ):
                self.window.refresh()

        def dismissed(_toast):
            if self.refresh_error is toast:
                self.refresh_error = None

        toast.connect("button-clicked", retry)
        toast.connect("dismissed", dismissed)
        self.window.overlay.add_toast(toast)

    def autoload_gap(self):
        if len(self.gap_attempted) >= 8:
            return False
        for _y, row in self.view.interaction.visible_rows():
            gap = row._value
            if (
                isinstance(gap, FeedGap)
                and gap.cursor
                # A leading gap has no retained head to bridge from. Leave it
                # manual; Go to top fetches the actual newest page instead.
                and gap.before != self.window.pagers[self.feed].posts[0].uri
                and not gap.busy
                and not gap.error
                and (gap.before, gap.cursor) not in self.gap_attempted
            ):
                self.window.load_feed_gap(self.view, gap.before)
                return True
        return False
