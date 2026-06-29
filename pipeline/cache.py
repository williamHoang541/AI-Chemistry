from datetime import datetime, timedelta, timezone
from pathlib import Path
from app.config import settings
import logging

logger = logging.getLogger(__name__)

class ConceptCache:
    def __init__(self):
        self._store: dict = {}

    def _key(self, concept): return concept.strip().lower()

    def get(self, concept) -> str | None:
        entry = self._store.get(self._key(concept))
        if not entry: return None
        if datetime.now(timezone.utc) - entry["created_at"] > timedelta(hours=settings.cache_ttl_hours):
            del self._store[self._key(concept)]; return None
        if not Path(entry["path"]).exists():
            del self._store[self._key(concept)]; return None
        logger.info(f"Cache HIT: {concept!r}")
        return entry["path"]

    def set(self, concept, path):
        self._store[self._key(concept)] = {"path": path, "created_at": datetime.now(timezone.utc)}

    def stats(self): return {"entries": len(self._store), "ttl_hours": settings.cache_ttl_hours}

concept_cache = ConceptCache()