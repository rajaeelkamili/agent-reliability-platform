from aether_sdk.async_client import AsyncAetherClient
from aether_sdk.client import AetherClient, AetherError, SpanData, TraceData

__all__ = [
    "AetherClient",
    "AetherError",
    "AsyncAetherClient",
    "AetherSpanExporter",
    "SpanData",
    "TraceData",
]
__version__ = "0.1.0"


def __getattr__(name: str):
    if name == "AetherSpanExporter":
        from aether_sdk.otel import AetherSpanExporter

        return AetherSpanExporter
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
