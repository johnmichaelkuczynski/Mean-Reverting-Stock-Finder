"""Background removal for Meme Maker: the open-source U2-Net "silueta" model, run locally.

A segmentation mask only; no image generation. Same pre/post-processing as rembg.
"""
import io
import threading
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageOps

MODEL = Path(__file__).with_name("meme_models") / "silueta.onnx"
MAX_SIDE = 1400
_lock = threading.Lock()  # one removal at a time keeps memory bounded


@lru_cache(maxsize=1)
def _session():
    import onnxruntime
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 2
    options.enable_cpu_mem_arena = False
    return onnxruntime.InferenceSession(str(MODEL), options, providers=["CPUExecutionProvider"])


def cut_out(data):
    """Return the photo as an RGBA image with its background removed, trimmed to the subject."""
    image = Image.open(io.BytesIO(data))
    if image.width * image.height > 40_000_000:
        raise ValueError("That photo is too large.")
    image = ImageOps.exif_transpose(image).convert("RGBA")
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    pixels = np.asarray(image.convert("RGB").resize((320, 320), Image.LANCZOS), dtype=np.float32)
    pixels /= max(float(pixels.max()), 1e-6)
    pixels = (pixels - (0.485, 0.456, 0.406)) / (0.229, 0.224, 0.225)
    tensor = pixels.transpose(2, 0, 1)[None].astype(np.float32)
    with _lock:
        session = _session()
        output = session.run(None, {session.get_inputs()[0].name: tensor})[0][0, 0]
    low, high = float(output.min()), float(output.max())
    mask = (output - low) / max(high - low, 1e-6)
    mask = Image.fromarray((mask * 255).astype(np.uint8)).resize(image.size, Image.LANCZOS)
    mask = mask.point(lambda v: 0 if v < 12 else v)
    image.putalpha(ImageChops.multiply(image.getchannel("A"), mask))
    box = image.getchannel("A").getbbox()
    if not box:
        raise ValueError("No person could be found in that photo.")
    return image.crop(box)
