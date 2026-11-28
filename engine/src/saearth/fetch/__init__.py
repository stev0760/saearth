"""Data sources and the content-addressed snapshot cache."""

from saearth import __version__

USER_AGENT = f"SAndboxEarth/{__version__} (saearth engine)"
"""What every fetch stage tells a public service it is: the tool and its version, no
user, machine or project details (a generic client identifier)."""
