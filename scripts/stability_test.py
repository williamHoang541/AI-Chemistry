import asyncio, time
from app.models import VideoJob
from app.store import store
from pipeline.runner import run_pipeline

QUERIES = [
    "How does the pH scale work?",
    "Why do atoms form covalent bonds?",
    "What is the difference between ionic and covalent bonding?",
]

async def main():
    results, run = [], 0
    for round_num in range(1,4):
        print(f"\n=== ROUND {round_num}/3 ===")
        for q in QUERIES:
            run += 1
            print(f"\n[{run}/9] {q[:50]}")
            job = store.create(q)
            t0 = time.time()
            await run_pipeline(job)
            elapsed = time.time()-t0
            ok = job.status.value == "completed"
            results.append(ok)
            print(f"  {'✅' if ok else '❌'} {job.status.value} in {elapsed:.0f}s"
                  + (f" | {job.error}" if job.error else ""))
        await asyncio.sleep(5)
    passed = sum(results)
    print(f"\nRESULT: {passed}/9 passed")
    if passed==9: print("✅ Pipeline stable")
    else: print(f"❌ {9-passed} failures — check logs")

asyncio.run(main())