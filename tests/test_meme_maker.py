import base64
import io
import json
from pathlib import Path

from PIL import Image

import meme_maker

ROOT = Path(__file__).resolve().parents[1] / "components" / "meme_maker"


def test_library_has_both_sets_with_free_licences():
    items = json.loads((ROOT / "library.json").read_text())
    assert (ROOT / "library.js").read_text() == f"window.MEME_LIBRARY = {json.dumps(items)};\n"
    for kind in ("people", "backgrounds"):
        assert len([x for x in items if x["kind"] == kind]) >= 20
    for item in items:
        assert item["license"].lower().startswith(("public domain", "cc0"))
        with Image.open(ROOT / item["file"]) as image:
            if item["kind"] == "people":
                assert image.convert("RGBA").getchannel("A").getextrema()[0] == 0


def test_upload_is_cut_out_and_bad_input_is_reported():
    photo = Image.new("RGB", (400, 500), (60, 130, 70))
    person = Image.open(ROOT / "people" / "rand-paul.webp").convert("RGBA")
    person.thumbnail((360, 450))
    photo.paste(person, (20, 500 - person.height), person)
    buffer = io.BytesIO()
    photo.save(buffer, "PNG")
    reply = meme_maker.remove_background(
        {"id": "1", "image": "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()})
    cut = Image.open(io.BytesIO(base64.b64decode(reply["image"].split(",")[1])))
    assert cut.mode == "RGBA" and cut.getchannel("A").getextrema() == (0, 255)
    assert "error" in meme_maker.remove_background({"id": "2", "image": "data:text/plain;base64,AA"})
