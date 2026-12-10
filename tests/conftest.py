import os
import sys
import types

# Allow running tests without installing the package.
SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
if "wildfire" not in sys.modules:
    pkg = types.ModuleType("wildfire")
    pkg.__path__ = [SRC]  # type: ignore[attr-defined]
    sys.modules["wildfire"] = pkg
    pipe = types.ModuleType("wildfire.pipeline")
    pipe.__path__ = [os.path.join(SRC, "pipeline")]  # type: ignore[attr-defined]
    sys.modules["wildfire.pipeline"] = pipe
elif str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
