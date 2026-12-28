"""Each role already receives the current project and any visible revision."""
from dataclasses import replace

from tools.records import commission as _read

commission = replace(_read, once_per_version=_read.inputs + _read.history)
