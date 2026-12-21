"""Entry point that exposes the FastAPI `app` (for hosts that import it, e.g. `uvicorn app:app`).

Run the full server on a laptop with:  python server/app.py   (add --sim without an Arduino)
"""
import importlib.util
import sys
from pathlib import Path

_spec = importlib.util.spec_from_file_location("agrisense_server", Path(__file__).parent / "server" / "app.py")
_server = importlib.util.module_from_spec(_spec)
sys.modules["agrisense_server"] = _server
_spec.loader.exec_module(_server)
app = _server.app
