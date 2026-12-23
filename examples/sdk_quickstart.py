"""Send a small trace to a running AETHER instance.

Usage:
    python examples/sdk_quickstart.py [base_url] [api_key]

Requires the SDK: pip install -e ./sdk/python
"""

from __future__ import annotations

import os
import sys

from aether_sdk import AetherClient


def main() -> None:
    base_url = sys.argv[1] if len(sys.argv) > 1 else os.getenv("AETHER_URL", "http://localhost:8000")
    api_key = sys.argv[2] if len(sys.argv) > 2 else os.getenv("AETHER_API_KEY")

    with AetherClient(base_url, api_key=api_key) as client:
        with client.trace("sdk-quickstart", metadata={"source": "example"}):
            with client.span("retrieve", kind="retrieval") as span:
                span.set_input({"query": "refund policy"})
                span.set_output({"documents": 2})
            with client.span("call-model", kind="llm", model="gpt-4o-mini") as span:
                span.set_usage(tokens_input=120, tokens_output=40, cost_usd=0.0004)
                span.set_output({"text": "Refunds are available within 30 days."})
        response = client.flush()

    print(response)


if __name__ == "__main__":
    main()
