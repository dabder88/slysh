from __future__ import annotations

import functools
import ssl


@functools.lru_cache(maxsize=1)
def default_ssl_context() -> ssl.SSLContext:
    """Return an SSLContext backed by the OS trust store plus certifi roots.

    On Windows, standalone CPython builds may miss newer root CAs (such as
    Sectigo E46 used by GitHub) if the local Windows certificate store has not
    auto-fetched them. Loading certifi on top of the default context preserves
    enterprise/custom Windows roots while ensuring public HTTPS endpoints work.
    """
    ctx = ssl.create_default_context()
    try:
        import certifi

        cafile = certifi.where()
        if cafile:
            ctx.load_verify_locations(cafile=cafile)
    except Exception:
        pass
    return ctx
