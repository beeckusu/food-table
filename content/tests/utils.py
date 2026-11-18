import shutil
import tempfile

from django.test import override_settings


class TempMediaMixin:
    """Point MEDIA_ROOT at a fresh temp dir per test so uploads never touch the real media/ folder.

    Without this, saved images accumulate across runs and Django's storage appends a random
    suffix to colliding names, which breaks filename assertions.
    """

    def setUp(self):
        media_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media_root, ignore_errors=True)
        media_override = override_settings(MEDIA_ROOT=media_root)
        media_override.enable()
        self.addCleanup(media_override.disable)
        super().setUp()
