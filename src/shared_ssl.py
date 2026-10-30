"""One default TLS context for the short synchronous probes on the chat turn path.

`httpx.get()` builds a fresh SSLContext on every call, and loading the CA bundle
costs about 0.38 s each time on the target machine (cProfile: `load_verify_locations`
is 0.377 s of 0.382 s). A chat turn makes three or four such probes before the
model is called, so the context is built once and passed as `verify=`. It is the
same trust store as httpx's default `verify=True`, so verification is unchanged.
"""

import functools

import httpx


@functools.lru_cache(maxsize=1)
def shared_ssl_context():
    return httpx.create_ssl_context()
