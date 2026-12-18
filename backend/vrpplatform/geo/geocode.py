"""
Address geocoding for Sevilla.

* Offline (default): ~290k address points from Overture Maps' addresses theme for the Sevilla
  bbox (data/sevilla/addresses.parquet), matched by street words + house number.
* Nominatim (optional): set VRP_NOMINATIM_URL (e.g. https://nominatim.openstreetmap.org) to fall
  back to OpenStreetMap's geocoder for queries the local index cannot answer. Respect its usage
  policy (max 1 request/s, identify the application via VRP_NOMINATIM_UA).
"""

from __future__ import annotations

import os
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

import numpy as np

DATA = Path(os.environ.get("VRP_DATA_DIR", Path(__file__).resolve().parents[3] / "data" / "sevilla"))
STOP = {"calle", "c", "cl", "avenida", "avda", "av", "plaza", "pl", "pza", "paseo", "po", "ronda",
        "rda", "carretera", "ctra", "glorieta", "camino", "de", "del", "la", "las", "el", "los", "y",
        "sevilla", "seville", "espana", "spain", "s", "n", "no", "num", "numero"}


_SMALL = {"de", "del", "la", "las", "el", "los", "y", "e"}


def pretty(street: str) -> str:
    """'CALLE SIERPES' -> 'Calle Sierpes' (Overture stores Spanish streets in capitals)."""
    if not street.isupper():
        return street
    words = street.lower().split()
    return " ".join(w if (i and w in _SMALL) else w.capitalize() for i, w in enumerate(words))


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]+", " ", t)


def _tokens(text: str) -> list[str]:
    return [w for w in normalize(text).split() if w not in STOP]


def _load_table(path: Path) -> dict:
    """Read the address table from Parquet, or from the same data as a compressed .npz when
    pyarrow is not installed (slim serverless deployments, see vercel.json)."""
    try:
        import pyarrow.parquet as pq
    except ImportError:
        pq = None
    if pq is not None and path.exists():
        return pq.read_table(path).to_pydict()
    z = np.load(path.with_suffix(".npz"))
    return {k: (z[k] if k in ("lon", "lat") else z[k].tolist()) for k in z.files}


class AddressIndex:
    def __init__(self, path: Path = DATA / "addresses.parquet"):
        from scipy.spatial import cKDTree

        t = _load_table(path)
        self.street, self.number = t["street"], t["number"]
        self.postcode, self.locality = t["postcode"], t["locality"]
        self.lon, self.lat = np.asarray(t["lon"]), np.asarray(t["lat"])
        self._by_street: dict[str, list[int]] = {}
        for i, s in enumerate(self.street):
            self._by_street.setdefault(s, []).append(i)
        self._street_tokens = {s: set(_tokens(s)) for s in self._by_street}
        k = np.cos(np.radians(37.39))
        self._k = k
        self._tree = cKDTree(np.c_[self.lon * k, self.lat])

    def _label(self, i: int) -> str:
        parts = [f"{pretty(self.street[i])} {self.number[i]}".strip()]
        if self.postcode[i]:
            parts.append(self.postcode[i])
        if self.locality[i]:
            parts.append(self.locality[i])
        return ", ".join(parts)

    def _hit(self, i: int, score: float) -> dict:
        return {"label": self._label(i), "street": pretty(self.street[i]), "number": self.number[i],
                "postcode": self.postcode[i], "locality": self.locality[i],
                "latitude": float(self.lat[i]), "longitude": float(self.lon[i]),
                "score": round(score, 3), "source": "overture-addresses"}

    def search(self, query: str, limit: int = 5) -> list[dict]:
        nums = re.findall(r"\b(\d+)\s*[a-zA-Z]?\b", query)
        number = nums[0] if nums else None
        q = [w for w in _tokens(query) if not w.isdigit() and not re.fullmatch(r"\d+[a-z]", w)]
        if not q:
            return []
        qs = set(q)
        cands = []
        for s, toks in self._street_tokens.items():
            common = qs & toks
            if not common:
                continue
            score = len(common) / len(qs) - 0.05 * len(toks - qs)
            if score >= 0.5:
                cands.append((score, s))
        cands.sort(reverse=True)
        hits = []
        for score, s in cands[: limit * 3]:
            rows = self._by_street[s]
            if number:
                exact = [i for i in rows if re.match(rf"^{number}\b", self.number[i] or "")]
                if exact:
                    hits.append(self._hit(exact[0], score + 0.5))
                    continue
                # nearest house number on the same street
                def numval(i):
                    m = re.match(r"\d+", self.number[i] or "")
                    return abs(int(m.group()) - int(number)) if m else 10 ** 6
                best = min(rows, key=numval)
                hits.append(self._hit(best, score + 0.2 - min(numval(best), 50) / 250))
            else:
                mid = rows[len(rows) // 2]
                hits.append(self._hit(mid, score))
        hits.sort(key=lambda h: -h["score"])
        return hits[:limit]

    def reverse(self, lat: float, lon: float) -> dict | None:
        d, i = self._tree.query([lon * self._k, lat])
        if not np.isfinite(d):
            return None
        hit = self._hit(int(i), 1.0)
        hit["distance_m"] = round(float(d) * 111_320, 1)
        return hit

    def sample(self, n: int, rng: np.random.Generator, bbox=None) -> list[int]:
        idx = np.arange(len(self.street))
        if bbox:
            w, s, e, nn = bbox
            idx = idx[(self.lon >= w) & (self.lon <= e) & (self.lat >= s) & (self.lat <= nn)]
        return rng.choice(idx, size=n, replace=False).tolist()


@lru_cache(maxsize=1)
def get_index() -> AddressIndex:
    return AddressIndex()


def geocode(query: str, limit: int = 5) -> list[dict]:
    hits = get_index().search(query, limit)
    url = os.environ.get("VRP_NOMINATIM_URL")
    if (not hits or hits[0]["score"] < 1.0) and url:
        hits = hits + _nominatim(url, query, limit)
    return hits[:limit]


def _nominatim(url: str, query: str, limit: int) -> list[dict]:
    import httpx
    ua = os.environ.get("VRP_NOMINATIM_UA", "sevilla-vrp-platform/1.0")
    try:
        r = httpx.get(f"{url.rstrip('/')}/search", timeout=10, headers={"User-Agent": ua},
                      params={"q": query, "format": "jsonv2", "limit": limit, "countrycodes": "es",
                              "viewbox": "-6.12,37.50,-5.82,37.24", "bounded": 1})
        r.raise_for_status()
    except Exception:
        return []
    return [{"label": x["display_name"], "latitude": float(x["lat"]), "longitude": float(x["lon"]),
             "score": 0.9, "source": "nominatim"} for x in r.json()]
