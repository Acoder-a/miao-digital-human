"""Check existing HTTP operations, OpenAPI models and WebSocket paths."""
import hashlib
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from starlette.routing import WebSocketRoute


def digest(value):
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def main():
    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "backend"))
    baseline = json.loads((root / "docs/architecture/harness-phase0-contract.json").read_text(encoding="utf-8"))
    with TemporaryDirectory(prefix="miaoban-contract-") as tmp:
        os.environ["MIAOBAN_DATA_DIR"] = tmp
        from uvicorn.importer import import_from_string
        from miaoban.api import create_app

        app = import_from_string("miaoban.api:app")
        schema = app.openapi()
        if schema != create_app().openapi():
            sys.exit("The app export and the factory produce different contracts.")
        http = {f"{method.upper()} {path}": digest(op)
                for path, methods in schema["paths"].items() for method, op in methods.items()}
        models = {name: digest(value) for name, value in schema["components"]["schemas"].items()}
        websockets = sorted(route.path for route in app.routes if isinstance(route, WebSocketRoute))
        changes = [name for group, values in (("operations", http), ("schemas", models))
                   for name, expected in baseline[group].items() if values.get(name) != expected]
        if changes:
            sys.exit("Changed contracts: " + ", ".join(changes))
        if websockets != baseline["websockets"]:
            sys.exit("WebSocket paths differ from the baseline.")
        print(f"{len(baseline['operations'])} existing operations, {len(baseline['schemas'])} "
              f"models and {len(websockets)} WebSocket paths match.")


if __name__ == "__main__":
    main()
