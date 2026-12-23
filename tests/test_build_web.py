"""Check publication of Lifeboat's own offline asset in a private scratch directory."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.build_web import build, publish_page


class BuildTests(unittest.TestCase):
    def test_rebuild_failure_keeps_the_previous_page(self):
        with tempfile.TemporaryDirectory() as root:
            page = Path(root) / "index.html"
            publish_page(page, b"old")
            with (
                patch("scripts.build_web.os.replace", side_effect=OSError("interrupted")),
                self.assertRaises(OSError),
            ):
                publish_page(page, b"replacement")
            self.assertEqual(page.read_bytes(), b"old")
            self.assertEqual(list(Path(root).iterdir()), [page])
            ready = build()
            publish_page(page, ready)
            self.assertEqual(page.read_bytes(), ready)
