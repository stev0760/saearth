"""Moved into the engine: ``saearth.build.glue.groundcover``. This name stays so the spike
scripts and shot helpers keep importing it as before."""

import sys

from saearth.build.glue import groundcover as _moved

sys.modules[__name__] = _moved
