"""Read text and word positions locally using the installed Tesseract engine."""
import csv
import io
import os
from pathlib import Path
import shutil
import subprocess


class ImageTextClient:
    def __init__(self):
        self.binary = shutil.which("tesseract")
        if self.binary is None and os.name == "nt":
            candidate = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tesseract-OCR" / "tesseract.exe"
            if candidate.is_file():
                self.binary = str(candidate)

    def _recognize(self, image, *formats):
        if self.binary is None:
            raise RuntimeError("Install Tesseract to use local text recognition")
        data = io.BytesIO()
        image.save(data, format="PNG")
        result = subprocess.run([self.binary, "stdin", "stdout", *formats], input=data.getvalue(),
                                capture_output=True, timeout=30, check=True)
        return result.stdout.decode("utf-8")

    def read_text(self, image):
        return self._recognize(image).strip()

    def words(self, image):
        data = self._recognize(image, "tsv")
        return csv.DictReader(io.StringIO(data), delimiter="\t", quoting=csv.QUOTE_NONE)


def create_api_client(config=None):
    return ImageTextClient()
