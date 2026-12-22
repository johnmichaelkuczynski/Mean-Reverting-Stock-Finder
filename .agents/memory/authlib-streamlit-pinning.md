---
name: Streamlit Authlib pinning and apex redirect
description: Pin Authlib==1.7.2 with streamlit[auth]==1.55.0 and keep www.meanreversion.xyz redirected to apex to prevent OAuth MismatchingStateError.
---

Keep `Authlib==1.7.2` explicitly pinned alongside `streamlit[auth]==1.55.0` in `requirements.txt`, and keep `www.meanreversion.xyz` permanently redirected (301) to `https://meanreversion.xyz`.

**Why:** `streamlit[auth]==1.55.0` leaves Authlib unpinned. Fresh container builds pulled Authlib 1.10.0 from PyPI, which broke Streamlit's Tornado OAuth state lookup and caused `MismatchingStateError: mismatching_state` on return from Google. Keeping `www.meanreversion.xyz` redirected to the apex domain also ensures the OAuth state cookie and redirect URI stay on one origin (`https://meanreversion.xyz`).

**How to apply:** Never unpin Authlib or upgrade it independently of testing Streamlit's full OAuth state round-trip (`authorize_redirect` -> `authorize_access_token`). Preserve the 301 `www.meanreversion.xyz` redirect in `fast_gateway.py`.
