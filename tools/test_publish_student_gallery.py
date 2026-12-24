"""Offline regression tests. Run python3 -m unittest discover -s tools."""

from contextlib import ExitStack, redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image

import gallery_photos as images
import publish_student_gallery as publisher
import update_student_gallery as local


class GalleryTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(redirect_stdout(StringIO()))
        self.root = Path(stack.enter_context(TemporaryDirectory()))
        self.gallery = self.root / "imgs/student-gallery"
        self.gallery.mkdir(parents=True)
        self.archive = self.root / "test.zip"
        for module, key, value in (
            (publisher, "GALLERY_FOLDER", self.gallery),
            (local, "GALLERY_FOLDER", self.gallery),
            (local, "SITE_ROOT", self.root),
            (publisher, "urlopen", self.unexpected_request),
        ):
            stack.enter_context(patch.object(module, key, value))
        publisher.save_published_sources({})

    def unexpected_request(self, *args, **kwargs):
        self.fail("Unexpected network request")

    def pack(self):
        return publisher.pack_gallery(self.archive, "test", publish_local=True)

    def test_first_upgrade_preserves_large_legacy_file_and_detects_same_name_change(self):
        path = self.gallery / "old.jpg"
        Image.new("RGB", (640, 480), "white").save(path)
        # A legal JPEG can carry additional data after its primary image.
        original = path.read_bytes().ljust(images.MAX_BYTES + 1, b"\0")
        path.write_bytes(original)
        web, thumb = images.public_images(images.read_photo(path, for_web=True))
        name = images.asset_name(Path(path.name), web, thumb)
        manifest = {"photos": [{"src": f"photos/{name}", "thumbnail": f"thumbnails/{name}"}]}
        (self.gallery / ".gallery-published.json").unlink()
        with patch.object(publisher, "urlopen", return_value=BytesIO(json.dumps(manifest).encode())):
            publisher.save_published_sources(self.pack())
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse((self.gallery / ".originals").exists())
        Image.new("RGB", (640, 480), "black").save(path)
        with self.assertRaisesRegex(ValueError, "old.jpg.*原图疑似黑图"):
            self.pack()

    def test_compress_backup_repeat_and_extract(self):
        path = self.gallery / "相册" / "01.png"
        path.parent.mkdir()
        Image.effect_noise((1500, 1100), 75).convert("RGB").save(path, compress_level=0)
        original = path.read_bytes()
        self.assertGreater(len(original), images.MAX_BYTES)
        publisher.save_published_sources(self.pack())
        target = path.with_suffix(".jpg")
        self.assertFalse(path.exists())
        self.assertLessEqual(target.stat().st_size, images.MAX_BYTES)
        self.assertEqual((self.gallery / ".originals/test/相册/01.png").read_bytes(), original)
        self.assertIn("01.jpg", (self.gallery / ".gallery-cache/index.js").read_text())
        with patch.object(images, "check_black", side_effect=AssertionError("checked twice")):
            self.pack()
        with ZipFile(self.archive) as packed:
            self.assertEqual(len(packed.namelist()), 3)
        publisher.extract_gallery(self.archive, self.root / "out", "test")

    def test_late_black_photo_prevents_any_replacement_or_upload(self):
        first = self.gallery / "a.jpg"
        Image.new("RGB", (64, 64), "white").save(first)
        original = first.read_bytes().ljust(images.MAX_BYTES + 1, b"\0")
        first.write_bytes(original)
        Image.new("RGB", (64, 64), (4, 4, 4)).save(self.gallery / "b.jpg")
        with patch("sys.argv", ["publish_student_gallery.py"]), redirect_stderr(StringIO()) as errors:
            with patch.object(publisher, "github_token", return_value="offline"), patch.object(publisher, "publish") as publish:
                with self.assertRaises(SystemExit):
                    publisher.main()
        publish.assert_not_called()
        self.assertIn("b.jpg", errors.getvalue())
        self.assertEqual(first.read_bytes(), original)
        self.assertFalse((self.gallery / ".gallery-cache/index.js").exists())

    def test_generated_black_thumbnail_and_broken_input(self):
        path = self.gallery / "bad.jpg"
        Image.new("RGB", (640, 480), "white").save(path)
        black = images.jpeg_bytes(Image.new("RGB", (640, 480)), 80)
        with patch.object(images, "public_images", return_value=(path.read_bytes(), black)):
            with self.assertRaisesRegex(ValueError, "bad.jpg.*缩略图疑似黑图"):
                self.pack()
        path.write_bytes(b"broken")
        with self.assertRaisesRegex(ValueError, "bad.jpg"):
            self.pack()

    def test_exact_limit_and_dark_photo_are_preserved(self):
        path = self.gallery / "night.jpg"
        image = Image.new("RGB", (640, 480), (3, 3, 3))
        image.paste("white", (290, 210, 350, 270))
        original = images.jpeg_bytes(image, 85).ljust(images.MAX_BYTES, b"\0")
        path.write_bytes(original)
        self.pack()
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse((self.gallery / ".originals").exists())

    def test_downscale_when_quality_alone_cannot_meet_limit(self):
        photo = Image.effect_noise((800, 600), 80).convert("RGB")
        with patch.object(images, "MAX_BYTES", 50_000):
            data = images.compress_photo(photo)
        self.assertLessEqual(len(data), 50_000)
        with Image.open(BytesIO(data)) as result:
            self.assertLess(result.width, photo.width)
            self.assertAlmostEqual(result.width / result.height, 4 / 3, places=2)
