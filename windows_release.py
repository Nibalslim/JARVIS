"""Build and verify a portable Windows archive from an explicit file list."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
MEMBERS = {"JARVIS.exe", ".env.example", "config.example.json"}


def check_templates(directory):
    for line in (directory / ".env.example").read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            key, sep, value = line.partition("=")
            if not key.isidentifier() or not sep or value.strip():
                raise ValueError("Expected empty assignments in .env.example")
    config = json.loads((directory / "config.example.json").read_text(encoding="utf-8-sig"))
    for section, key in (("ai_engine", "api_key"), ("ocr", "google_api_key"),
                         ("web_search", "serpapi_key"), ("telephony", "default_to")):
        if config[section][key] != "":
            raise ValueError(f"Clear {section}.{key} before packaging")
    if (config["autonomy"]["require_approval"] is not True
            or config["autonomy"]["kill_switch_enabled"] is not True
            or config["ocr"]["use_cloud"] is not False
            or config["execution"]["auto_elevate"] is not False):
        raise ValueError("Restore the public safety defaults")
    return config


def package(root=ROOT):
    check_templates(root)
    binary = root / "dist" / "JARVIS.exe"
    if not binary.is_file() or not binary.stat().st_size:
        raise ValueError("Build dist/JARVIS.exe first")
    output = root / "dist" / "JARVIS-Windows.zip"
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        for path in (binary, root / ".env.example", root / "config.example.json"):
            archive.write(path, path.name)
    with ZipFile(output) as archive:
        if sorted(archive.namelist()) != sorted(MEMBERS) or archive.testzip() is not None:
            raise ValueError("Package contents or CRC mismatch")
    return output


def smoke(bundle):
    with TemporaryDirectory(prefix="JARVIS release ") as tmp:
        app = Path(tmp) / "JARVIS test"
        with ZipFile(bundle) as archive:
            if sorted(archive.namelist()) != sorted(MEMBERS):
                raise ValueError("Unexpected release contents")
            archive.extractall(app)
        expected = check_templates(app)
        command = [str(app / "JARVIS.exe"), "--self-test"]
        subprocess.run(command, cwd=tmp, timeout=120, check=True)
        config = app / "config.json"
        if json.loads(config.read_text(encoding="utf-8")) != expected:
            raise RuntimeError("First run seeded incorrect settings")
        expected["app_prefs"]["check"] = "local"
        config.write_text(json.dumps(expected), encoding="utf-8")
        subprocess.run(command, cwd=tmp, timeout=120, check=True)
        if json.loads(config.read_text(encoding="utf-8")) != expected:
            raise RuntimeError("Existing settings were overwritten")
        if (Path(tmp) / "config.json").exists():
            raise RuntimeError("Wrote settings in the wrong directory")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke-only", type=Path, help="test an existing Windows package")
    args = parser.parse_args()
    bundle = args.smoke_only or package()
    smoke(bundle)
    print(f"Verified {bundle}")
