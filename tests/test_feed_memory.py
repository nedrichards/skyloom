"""Memory-cap tiers use available headroom as well as total system RAM."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from skyloom.feed_memory import GIB_IN_KIB, feed_view_capacity


class FeedMemoryTests(unittest.TestCase):
    def test_capacity_accounts_for_total_and_available_memory(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "meminfo"
            self.assertEqual(feed_view_capacity(path), 2)
            for total, available, limit in [
                (8, 5, 2),
                (16, 6, 3),
                (32, 6, 4),
                (32, 3, 3),
                (32, 1, 2),
                (32, 0.25, 1),
            ]:
                with self.subTest(total=total, available=available):
                    path.write_text(
                        f"MemTotal: {total * GIB_IN_KIB} kB\n"
                        f"MemAvailable: {int(available * GIB_IN_KIB)} kB\n",
                        encoding="ascii",
                    )
                    self.assertEqual(feed_view_capacity(path), limit)
            path.write_text("MemTotal: unreadable\n", encoding="ascii")
            self.assertEqual(feed_view_capacity(path), 2)
