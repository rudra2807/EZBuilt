import asyncio
import queue
from typing import AsyncGenerator, Callable, Dict, Any, Generator

from src.services import terraform_executor


async def stream_sync_generator_async(
    generator_factory: Callable[[], Generator[Dict[str, Any], None, None]],
) -> AsyncGenerator[Dict[str, Any], None]:
    """Run a synchronous event generator in the shared executor and yield its events asynchronously."""
    event_queue = queue.Queue()
    exception_holder: list[Exception] = []

    def run_in_thread() -> None:
        try:
            for event in generator_factory():
                event_queue.put(event)
        except Exception as exc:
            exception_holder.append(exc)
            event_queue.put({"type": "error", "message": str(exc)})
        finally:
            event_queue.put(None)

    executor = terraform_executor.get_global_executor()
    executor.submit(run_in_thread)

    while True:
        loop = asyncio.get_event_loop()
        event = await loop.run_in_executor(executor, event_queue.get)

        if event is None:
            break

        yield event

        if exception_holder:
            break
