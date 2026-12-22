"""Start Streamlit with public documents and its native Google login routes.

No reverse proxy, alternate app, package-file edits, or user-agent detection.
Streamlit continues to own WebSockets, OAuth, cookies, components and downloads.
The small Server integration uses Streamlit's Tornado backend; compatibility is
checked at startup and by tests because _create_app is an internal API.
"""
import logging
import os
from pathlib import Path
import re
from urllib.parse import urlencode

import streamlit as st
from streamlit import config, file_util
from streamlit.web import bootstrap
from streamlit.web.server.oauth_authlib_routes import AuthCallbackHandler
from streamlit.web.server.server import Server
from tornado.web import RequestHandler

from google_oauth import auth_settings, write_auth_configuration
from seo import render_index, robots_txt, sitemap_xml
from ticker_purchase_routes import PurchaseStart, PurchaseLeave

_LOG = logging.getLogger(__name__)
_OAUTH_CALLBACK_HARDENED = False


def _request_https_origin(request):
    proto = (request.headers.get("X-Forwarded-Proto") or request.protocol or "").split(",")[0].strip().lower()
    host = (request.headers.get("X-Forwarded-Host") or request.host or "").split(",")[0].strip()
    if proto == "https" and host:
        return f"https://{host}"
    return (os.environ.get("PUBLIC_APP_URL") or "").strip()


def _harden_oauth_callback():
    """Ensure /oauth2callback syncs the incoming domain's redirect_uri and never crashes with a raw 500."""
    global _OAUTH_CALLBACK_HARDENED
    if _OAUTH_CALLBACK_HARDENED:
        return
    original_get = AuthCallbackHandler.get

    async def safe_get(self):
        try:
            origin = _request_https_origin(self.request)
            if origin.startswith("https://") and all(
                os.environ.get(k, "").strip()
                for k in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "SESSION_SECRET")
            ):
                settings = auth_settings(origin=origin)
                if write_auth_configuration(settings, Path(".streamlit/secrets.toml")):
                    st.secrets._reset()
        except Exception as cfg_exc:
            _LOG.warning("Google OAuth callback config sync skipped (%s)", type(cfg_exc).__name__)

        try:
            if not self.application.settings.get("cookie_secret") and os.environ.get("SESSION_SECRET"):
                self.application.settings["cookie_secret"] = os.environ["SESSION_SECRET"]
            await original_get(self)
        except Exception as exc:
            exc_name = re.sub(r"[^A-Za-z0-9_-]+", "", type(exc).__name__)[:32] or "Error"
            oauth_err = re.sub(r"[^a-z0-9_-]+", "_", str(getattr(exc, "error", "") or "").lower()).strip("_")[:32]
            safe_code = f"{exc_name}:{oauth_err}" if oauth_err else exc_name
            _LOG.warning("Google OAuth callback failed (%s)", safe_code)
            if not self._finished:
                try:
                    self.clear_auth_cookie()
                except Exception:
                    pass
                self.redirect("/?" + urlencode({"auth_error": safe_code}))

    AuthCallbackHandler.get = safe_get
    _OAUTH_CALLBACK_HARDENED = True


class PublicDocumentHandler(RequestHandler):
    def initialize(self, body: str, content_type: str, production: bool):
        self.body = body
        self.content_type = content_type
        self.production = production

    def get(self):
        if self.request.path == "/" and self.settings.get("xsrf_cookies"):
            # Streamlit requires this browser-readable token alongside its signed
            # identity cookie when opening the authenticated WebSocket.
            _ = self.xsrf_token
        self.set_header("Content-Type", self.content_type)
        self.set_header("Cache-Control", "no-cache")
        self.set_header("X-Content-Type-Options", "nosniff")
        if not self.production:
            self.set_header("X-Robots-Tag", "noindex, nofollow")
        self.finish(self.body)

    def head(self):
        self.get()


def install_public_routes(application, *, production: bool):
    """Prepend public documents without intercepting native OAuth routes."""
    template = Path(file_util.get_static_dir(), "index.html").read_text()
    recovery = Path(__file__).with_name("preview_recovery.js").read_text()
    template = template.replace("</head>", "<script>" + recovery + "</script></head>")
    routes = [
        (r"/api/full-access/start", PurchaseStart),
        (r"/api/full-access/leave", PurchaseLeave),
    ]
    for path, body, content_type in [
        (r"/", render_index(template, production=production), "text/html; charset=utf-8"),
        (r"/robots\.txt", robots_txt(production=production), "text/plain; charset=utf-8"),
        (r"/sitemap\.xml", sitemap_xml(), "application/xml; charset=utf-8"),
    ]:
        routes.append((path, PublicDocumentHandler, {
            "body": body, "content_type": content_type, "production": production,
        }))
    application.add_handlers(r".*$", routes)
    return application


class SearchableServer(Server):
    def _create_app(self):
        if config.get_option("server.baseUrlPath"):
            raise RuntimeError("SOXL public routes require an empty server.baseUrlPath.")
        application = super()._create_app()
        # The cookie key must match runtime auth settings even on first login,
        # before the first page render has initialized those private settings.
        if os.environ.get("SESSION_SECRET"):
            application.settings["cookie_secret"] = os.environ["SESSION_SECRET"]
        _harden_oauth_callback()
        return install_public_routes(
            application,
            production=os.environ.get("APP_ENV", "").strip().lower() == "production",
        )


def main():
    main_script = str(Path(__file__).with_name("main.py").resolve())
    config._main_script_path = main_script
    flags = {"server.port": 8501, "server.address": "127.0.0.1", "server.headless": True, "server.useStarlette": False}
    bootstrap.load_config_options(flag_options=flags)
    # Select our subclass before bootstrap starts listening. Unlike app.py,
    # this executes on cold start without waiting for a WebSocket session.
    bootstrap.Server = SearchableServer
    bootstrap.run(main_script, False, [], flags)


if __name__ == "__main__":
    main()