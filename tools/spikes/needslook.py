"""Moved into the engine: ``saearth.build.glue.needslook``. This name stays so the spike
scripts and shot helpers keep importing it as before."""

import sys

from saearth.build.glue import needslook as _moved

sys.modules[__name__] = _moved
