import shutil
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont
from modules.vision_engine import VisionEngine


class Vision(unittest.TestCase):
    def test_pixel_diff_includes_all_channels(self):
        black = Image.new("RGB", (9, 4))
        green = Image.new("RGB", black.size, (0, 255, 0))
        self.assertAlmostEqual(VisionEngine.compute_pixel_diff(black, green), 1/3)

    def test_ocr_fractional_confidence(self):
        engine = VisionEngine({})
        rows = [{"text": "Index", "conf": "93.4", "left": 1, "top": 2, "width": 4, "height": 5}]
        with patch.object(engine.api_client, "words", return_value=rows):
            result = engine.extract_all_text(Image.new("RGB", (100, 100)), region=(20, 30, 10, 12))
        self.assertEqual((result["elements"][0]["x"], result["elements"][0]["y"]), (21, 32))
        self.assertEqual(result["full_text"], "Index")
        self.assertEqual(result["screen_size"], (100, 100))

    def test_ocr_partial_rows_keep_valid_text(self):
        image = Image.new("RGB", (200, 100))
        engine = VisionEngine({})
        normal = {"text": "Notes", "left": 20, "top": 15, "width": 40, "height": 14, "conf": 95}
        rows = [dict(normal, conf="nan"), normal, dict(normal, left="?"), dict(normal, width=0),
                dict(normal, text="Books"), {}]
        with patch.object(engine.api_client, "words", return_value=rows):
            result = engine.extract_all_text(image)
        self.assertEqual(result["full_text"], "Notes Books")

    def test_blank_text_does_not_match_first_element(self):
        engine = VisionEngine({})
        with patch.object(engine, "extract_all_text") as extract:
            self.assertIsNone(engine.find_element_by_text("  "))
            self.assertEqual(engine.find_all_elements(""), [])
            extract.assert_not_called()

    def test_phrase_covers_neighboring_words_and_respects_line_breaks(self):
        engine = VisionEngine({})
        canvas = Image.new("RGB", (380, 120))
        def row(text, x, line=1, y=10):
            return dict(text=text, left=x, top=y, width=40, height=20, conf=95,
                        page_num=1, block_num=1, par_num=1, line_num=line)
        rows = [row("Library", 10), row("Notes", 60), row("Room", 110, 2),
                row("214", 295, 2), row("Cafe\u0301", 10, 3, 50), row("Notes", 60, 3, 50)]
        with patch.object(engine, "capture_screenshot", return_value=canvas), \
             patch.object(engine.api_client, "words", return_value=rows):
            hit = engine.find_element_by_text("  library  NOTES ")
            self.assertIsNotNone(hit)
            self.assertEqual((hit["text"], hit["x"], hit["y"]), ("Library Notes", 55, 20))
            self.assertIsNone(engine.find_element_by_text("Notes Room"))
            self.assertIsNone(engine.find_element_by_text("Room 214"))
            self.assertIsNotNone(engine.find_element_by_text("Café Notes"))
            self.assertEqual(len(engine.find_all_elements("Notes")), 2)

    def test_phrases_cannot_bridge_a_filtered_word(self):
        engine = VisionEngine({})
        canvas = Image.new("RGB", (330, 70))
        rows = [dict(text=word, left=10+i*46, top=10, width=42, height=25,
                     conf=20 if i==1 else 96, word_num=i+1)
                for i, word in enumerate(["Open", "an", "existing", "note"])]
        with patch.object(engine, "capture_screenshot", return_value=canvas), \
             patch.object(engine.api_client, "words", return_value=rows):
            self.assertIsNone(engine.find_element_by_text("Open existing"))
            self.assertIsNotNone(engine.find_element_by_text("existing note"))

    def test_ocr_clips_region_to_screen(self):
        engine = VisionEngine({})
        image = Image.new("RGB", (100, 50))
        row = {"text": "OK", "left": 2, "top": 3, "width": 9, "height": 7, "conf": 94}
        with patch.object(engine.api_client, "words", return_value=[row]) as words:
            result = engine.extract_all_text(image, region=(-10, 30, 40, 30))
            self.assertEqual(words.call_args.args[0].size, (30, 20))
            self.assertEqual(result["elements"][0]["x"], 2)
            self.assertEqual(result["elements"][0]["y"], 33)
            self.assertEqual(engine.extract_all_text(image, region=(200, 0, 10, 8))["elements"], [])
            self.assertEqual(words.call_count, 1)

    @unittest.skipUnless(shutil.which("tesseract"), "Tesseract executable required")
    def test_real_ocr_on_image(self):
        canvas = Image.new("RGB", (680, 140), "white")
        try:
            font = ImageFont.truetype("DejaVuSans.ttf", 54)
        except OSError:
            try:
                font = ImageFont.truetype("arial.ttf", 54)
            except OSError:
                self.skipTest("test font is unavailable")
        ImageDraw.Draw(canvas).text((25, 30), "Library Notes", font=font, fill="black")
        engine = VisionEngine({})
        self.assertEqual(engine.api_client.read_text(canvas), "Library Notes")
        self.assertEqual(engine.extract_all_text(canvas)["full_text"], "Library Notes")
        with patch.object(engine, "capture_screenshot", return_value=canvas):
            self.assertIsNotNone(engine.find_element_by_text("Library Notes"))
