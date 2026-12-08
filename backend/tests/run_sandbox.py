"""Optional runner for environments where cross-thread asyncio wakeups stall.

Run from the repository root with PYTHONPATH=backend. No services are mocked by
this runner; the timer only lets event loops notice pending callbacks promptly.
"""
import asyncio
import sys

import pytest


def main():
    original = asyncio.events.new_event_loop

    def loop_with_tick():
        loop = original()

        def tick():
            loop.call_later(0.01, tick)

        loop.call_soon(tick)
        return loop

    asyncio.events.new_event_loop = loop_with_tick
    try:
        return pytest.main(sys.argv[1:] or ["backend/tests", "backend/app/copilot", "-q"])
    finally:
        asyncio.events.new_event_loop = original


if __name__ == "__main__":
    raise SystemExit(main())
