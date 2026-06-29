"""
scripts/test_full_pipeline.py
Chay pipeline truc tiep — khong can API server dang chay.
Dung de verify pipeline hoat dong truoc khi noi vao FastAPI (Ngay 4).

Chay: python scripts/test_full_pipeline.py
"""
import asyncio, time, sys
from pathlib import Path

# Them root vao sys.path de import duoc app/ va pipeline/
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.store import store
from pipeline.runner import run_pipeline

QUERIES = [
    "How does the pH scale work?",
    "Why do atoms form covalent bonds?",
    "What is the difference between ionic and covalent bonding?",
]

async def main():
    results = []

    for q in QUERIES:
        print(f"\n{'='*55}")
        print(f"Query: {q}")
        print('='*55)

        job = store.create(q)
        print(f"Job ID: {job.id}")

        t0 = time.time()
        await run_pipeline(job)
        elapsed = time.time() - t0

        if job.status.value == "completed":
            path = Path(job.artifact_path)
            size_kb = path.stat().st_size // 1000
            print(f"✅ DONE in {elapsed:.0f}s")
            print(f"   File : {job.artifact_path}")
            print(f"   Size : {size_kb} KB")
            results.append(True)
        else:
            print(f"❌ FAILED in {elapsed:.0f}s")
            print(f"   Error: {job.error}")
            results.append(False)

    # Tong ket
    print(f"\n{'='*55}")
    passed = sum(results)
    print(f"RESULT: {passed}/{len(QUERIES)} passed")

    if passed == len(QUERIES):
        print("✅ Pipeline OK — san sang noi vao API (Ngay 5)")
        print("\nXem video:")
        for q, ok in zip(QUERIES, results):
            if ok:
                jobs = store.list_all()
                for j in jobs:
                    if j.concept == q and j.status.value == "completed":
                        print(f"   {j.artifact_path}")
    else:
        print("❌ Co loi — xem log phia tren de debug")
        print("\nGoi y:")
        print("  - script_gen fail  → kiem tra API key trong .env")
        print("  - visual_gen fail  → kiem tra cairosvg + matplotlib da cai chua")
        print("  - audio_gen fail   → kiem tra ket noi internet (edge-tts can net)")
        print("  - rendering fail   → kiem tra ffmpeg: ffmpeg -version")
        sys.exit(1)

if __name__ == "__main__":
    asyncio.run(main())