"""Data sources and the content-addressed snapshot cache."""

import functools
import ssl

import certifi

from saearth import __version__

USER_AGENT = f"SAndboxEarth/{__version__} (saearth engine)"
"""What every fetch stage tells a public service it is: the tool and its version, no
user, machine or project details (a generic client identifier)."""


@functools.cache
def tls_context() -> ssl.SSLContext:
    """The certificate check of every HTTPS request the engine makes: the computer's own
    trusted roots first, so a root that a company or a security program installed still
    counts, then the Mozilla root list that ships with the engine (``certifi``).

    Why both (docs/spikes/78-certificate-check.md): Python reads only the roots already
    stored on a Windows computer and never asks Windows to fetch a missing one, and
    browsers now carry their own lists, so browsing does not fill that store either. On
    a computer whose store lacks the current Let's Encrypt roots but still holds an
    expired older one, every source served with a Let's Encrypt certificate failed with
    "certificate has expired" (0.7.7). With the Mozilla list added, the check finds
    the current root and prefers it over the expired one."""
    context = _system_context()
    context.load_verify_locations(cafile=certifi.where())
    return context


def _system_context() -> ssl.SSLContext:
    """Python's default check with the computer's own roots (replaceable in tests)."""
    return ssl.create_default_context()


def is_certificate_error(text: str) -> bool:
    """True when an error text says a server's certificate could not be verified."""
    lower = text.lower()
    return "certificate verify failed" in lower or "certificate_verify_failed" in lower
