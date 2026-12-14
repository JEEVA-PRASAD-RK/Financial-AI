"""Pictures in the AI chat: conversion, safety, and what the model receives."""
from backend import no_real_db  # noqa: F401  (must come first)
import asyncio
import base64
import io
import unittest
from unittest import mock

from PIL import Image
from starlette.datastructures import UploadFile

from backend import images, llm, main


def png_bytes(size=(400, 300), mode="RGBA"):
    img = Image.new(mode, size, (20, 120, 200, 128) if mode == "RGBA" else (20, 120, 200))
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def decode(data_url):
    assert data_url.startswith("data:image/jpeg;base64,")
    return Image.open(io.BytesIO(base64.b64decode(data_url.split(",", 1)[1])))


class ImageConversionTests(unittest.TestCase):
    def test_png_screenshot_becomes_jpeg(self):
        img = decode(images.to_data_url(png_bytes()))
        self.assertEqual(img.format, "JPEG")
        self.assertEqual(img.size, (400, 300))
        self.assertEqual(img.mode, "RGB")

    def test_large_photo_is_shrunk_and_metadata_dropped(self):
        big = Image.new("RGB", (4000, 3000), (200, 50, 50))
        exif = big.getexif()
        exif[0x0112] = 6  # "rotate 90°" as phones store it
        exif[0x010F] = "TestPhone"  # camera maker; all metadata (GPS included) must go
        out = io.BytesIO()
        big.save(out, format="JPEG", exif=exif)
        img = decode(images.to_data_url(out.getvalue()))
        self.assertEqual(img.size, (1200, 1600))  # turned upright, longest side 1600
        self.assertFalse(img.getexif())  # no metadata, so no location either

    def test_heic_photo(self):
        if not images.HEIC_SUPPORTED:
            self.skipTest("pillow-heif not installed")
        out = io.BytesIO()
        Image.new("RGB", (640, 480), (10, 200, 90)).save(out, format="HEIF")
        img = decode(images.to_data_url(out.getvalue()))
        self.assertEqual(img.size, (640, 480))

    def test_not_an_image(self):
        with self.assertRaises(images.ImageError):
            images.to_data_url(b"%PDF-1.4 not a picture")
        with self.assertRaises(images.ImageError):
            images.to_data_url(b"")

    def test_is_image(self):
        self.assertTrue(images.is_image("Screenshot 2026-12-05.PNG"))
        self.assertTrue(images.is_image("IMG_2041.HEIC"))
        self.assertFalse(images.is_image("statement.pdf"))


class ChatWithPictureTests(unittest.TestCase):
    def prepare(self, file, message=""):
        with mock.patch.object(main.tools, "user_language", return_value="en"), \
             mock.patch.object(main, "_knowledge_context", return_value=""):
            return asyncio.run(main._prepare_chat(message, None, None, file, None))

    def test_picture_goes_to_the_vision_model(self):
        upload = UploadFile(file=io.BytesIO(png_bytes(mode="RGB")), filename="gpay-payment.png")
        req = self.prepare(upload, "Did this payment go through?")
        self.assertEqual(req.model, llm.MODEL_VISION)
        system, user = req[0]["content"], req[-1]["content"]
        self.assertIn("payment screenshot", system)
        self.assertIn("UPI PIN", system)
        self.assertIsInstance(user, list)
        self.assertIn("Did this payment go through?", user[0]["text"])
        self.assertTrue(user[1]["image_url"]["url"].startswith("data:image/jpeg;base64,"))
        self.assertEqual(req.file_name, "gpay-payment.png")

    def test_picture_without_a_question(self):
        upload = UploadFile(file=io.BytesIO(png_bytes(mode="RGB")), filename="bill.jpg")
        req = self.prepare(upload)
        self.assertIn("look at this picture", req.message)

    def test_bad_picture_is_refused_clearly(self):
        from fastapi import HTTPException
        upload = UploadFile(file=io.BytesIO(b"definitely not a png"), filename="fake.png")
        with self.assertRaises(HTTPException) as caught:
            self.prepare(upload, "what is this")
        self.assertEqual(caught.exception.status_code, 422)

    def test_documents_still_use_text_models(self):
        upload = UploadFile(file=io.BytesIO(b"Date,Amount\n01/11/2026,450"), filename="spend.csv")
        req = self.prepare(upload, "summarise")
        self.assertIsInstance(req[-1]["content"], str)
        self.assertNotEqual(req.model, llm.MODEL_VISION) if llm.MODEL_VISION not in (llm.MODEL_FAST, llm.MODEL_DEEP) else None


if __name__ == "__main__":
    unittest.main()
