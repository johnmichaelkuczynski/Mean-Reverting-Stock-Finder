"""Meme Maker page. The editor and PNG export run on one canvas in the browser;
the server only removes the background from uploaded person photos."""
import base64
import io
import logging
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from meme_cutout import cut_out

_component = components.declare_component(
    "meme_maker", path=str(Path(__file__).with_name("components") / "meme_maker"))
_KEY, _RESULT = "meme_maker_upload", "meme_maker_result"
_MAX_CHARACTERS = 30_000_000


def remove_background(request):
    """Turn one upload request from the editor into its cut-out reply."""
    reply = {"id": str(request.get("id", ""))[:80]}
    try:
        header, _, encoded = str(request.get("image", "")).partition(",")
        if not header.startswith("data:image/") or len(encoded) > _MAX_CHARACTERS:
            raise ValueError("Upload a PNG, JPEG or WebP photo.")
        buffer = io.BytesIO()
        cut_out(base64.b64decode(encoded)).save(buffer, "PNG")
        reply["image"] = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
    except ValueError as error:
        reply["error"] = str(error)
    except Exception as error:
        logging.getLogger(__name__).warning("Background removal failed (%s)", type(error).__name__)
        reply["error"] = "The background could not be removed from that photo."
    return reply


def _on_upload():
    request = st.session_state.get(_KEY)
    if isinstance(request, dict):
        st.session_state[_RESULT] = remove_background(request)


def render_meme_maker():
    st.title("Meme Maker")
    _component(result=st.session_state.get(_RESULT), key=_KEY, default=None, on_change=_on_upload)
