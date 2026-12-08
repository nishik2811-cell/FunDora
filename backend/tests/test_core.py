import io
import tempfile
import unittest
from pathlib import Path
from PIL import Image, PngImagePlugin
from app.config import Settings
from app.images import InvalidImage, normalize_image, store_image
from app.security import hash_password, new_token, token_hash, verify_password


def picture(format="PNG", size=(32, 24)):
    out = io.BytesIO()
    Image.new("RGB", size, (100, 50, 20)).save(out, format=format)
    return out.getvalue()


class SecurityTests(unittest.TestCase):
    def test_passwords_and_corrupt_hashes(self):
        password = "a long example password"
        encoded = hash_password(password)
        self.assertTrue(verify_password(password, encoded))
        self.assertFalse(verify_password("wrong", encoded))
        self.assertFalse(verify_password(password, "malformed"))
        self.assertNotEqual(encoded, hash_password(password))
        self.assertNotIn(password, encoded)
        with self.assertRaises(ValueError):
            hash_password("short")

    def test_tokens_are_random_and_stored_as_hashes(self):
        a, b = new_token(), new_token()
        self.assertNotEqual(a, b)
        self.assertNotEqual(a, token_hash(a))
        self.assertEqual(len(token_hash(a)), 64)

    def test_deployment_cookie_constraints(self):
        with self.assertRaises(ValueError):
            Settings(origin="https://clinic.example")
        with self.assertRaises(ValueError):
            Settings(origin="http://clinic.example", secure_cookies=True)
        Settings(origin="https://clinic.example", secure_cookies=True)


class ImageTests(unittest.TestCase):
    def normalize(self, data, **kwargs):
        return normalize_image(data, max_bytes=kwargs.get("max_bytes", 100_000), max_pixels=kwargs.get("max_pixels", 100_000))

    def test_valid_formats_are_rgb_png(self):
        for fmt in ("JPEG", "PNG"):
            with Image.open(io.BytesIO(self.normalize(picture(fmt)))) as img:
                self.assertEqual((img.format, img.mode, img.size), ("PNG", "RGB", (32, 24)))

    def test_metadata_removed(self):
        out = io.BytesIO()
        meta = PngImagePlugin.PngInfo()
        meta.add_text("patient", "sensitive identifier")
        Image.new("RGB", (32, 24)).save(out, "PNG", pnginfo=meta)
        data = self.normalize(out.getvalue())
        self.assertNotIn(b"sensitive identifier", data)
        with Image.open(io.BytesIO(data)) as img:
            self.assertEqual(img.info, {})

    def test_corrupt_unsupported_and_limits(self):
        for data in (b"", b"not an image", picture("GIF"), picture()[:35]):
            with self.assertRaises(InvalidImage):
                self.normalize(data)
        with self.assertRaises(InvalidImage):
            self.normalize(picture(), max_bytes=10)
        with self.assertRaises(InvalidImage):
            self.normalize(picture(), max_pixels=100)

    def test_orientation_normalization(self):
        out = io.BytesIO()
        exif = Image.Exif()
        exif[274] = 6
        Image.new("RGB", (32, 24)).save(out, "JPEG", exif=exif)
        with Image.open(io.BytesIO(self.normalize(out.getvalue()))) as image:
            self.assertEqual(image.size, (24, 32))
            self.assertEqual(len(image.getexif()), 0)

    def test_storage_prevents_traversal_and_overwrites(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = store_image(root, "abc123", picture())
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                store_image(root, "abc123", b"replacement")
            with self.assertRaises(ValueError):
                store_image(root, "../escape", picture())
            self.assertEqual(path.read_bytes(), picture())


if __name__ == "__main__":
    unittest.main()
