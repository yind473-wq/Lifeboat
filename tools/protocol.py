"""Machine-readable structural contracts shipped inside the wheel."""

import json
from importlib.resources import files

SCHEMAS = ("compact", "contract", "drill", "inventory", "recovery", "reserve", "triage")


def protocol_schema(name: str) -> dict:
    """Return a fresh JSON Schema Draft 2020-12 document. No network resolution."""
    if not __package__ or name not in SCHEMAS:
        raise ValueError("unknown schema")
    resource = files(__package__).joinpath("schemas").joinpath(f"{name}.v1.json")
    return json.loads(resource.read_bytes())
