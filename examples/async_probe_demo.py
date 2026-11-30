import asyncio
from time import perf_counter

from app.services.probe import simulate_device_probe


SAMPLE_DEVICE_IDS = ("device-001", "device-002", "device-003")


async def main() -> None:
    started_at = perf_counter()
    sequential_results = []
    for device_id in SAMPLE_DEVICE_IDS:
        sequential_results.append(await simulate_device_probe(device_id))
    sequential_elapsed = perf_counter() - started_at

    started_at = perf_counter()
    concurrent_results = await asyncio.gather(
        *(simulate_device_probe(device_id) for device_id in SAMPLE_DEVICE_IDS)
    )
    concurrent_elapsed = perf_counter() - started_at

    print("Sequential results:", sequential_results)
    print(f"Sequential elapsed: {sequential_elapsed:.3f} seconds")
    print("Concurrent results:", concurrent_results)
    print(f"Concurrent elapsed: {concurrent_elapsed:.3f} seconds")


if __name__ == "__main__":
    asyncio.run(main())