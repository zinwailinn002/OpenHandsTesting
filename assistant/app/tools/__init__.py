# Importing the modules registers their tools.
from . import finance, google, notes, web  # noqa: F401
from .registry import TOOLS, available_schemas, run_tool  # noqa: F401
