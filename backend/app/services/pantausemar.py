from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import html as html_lib
import re
import threading
import time
from urllib.parse import urlencode
import urllib.request

PANTAUSEMAR_DASHBOARD_URL = "https://pantausemar.semarangkota.go.id/dashboard"

PANTAUSEMAR_CATEGORIES: dict[str, tuple[str, str]] = {
    "lalin": ("fc3ed271-787c-4191-a7dd-fc84314a9f71", "Pantau Lalu Lintas (ATCS)"),
    "genangan": ("df69dbea-87c9-4d79-9ddc-f388c33f2dc9", "Rawan Genangan Air"),
    "sungai": ("194fd5d9-098f-4dbe-93da-8288c6761bf0", "Sungai"),
    "pompa": ("5b5b7e51-3a2e-446f-8fae-50d8e9e7196d", "Pantau Pompa Air"),
    "pariwisata": ("815111a4-2beb-4191-a7dd-fc84314a9f71", "Pariwisata"),
    "pemerintahan": ("ee2827a7-f7a2-4599-bd22-5bbf4844fa2d", "Kantor Pemerintahan"),
}
# Exact UUID verified from public PANTAUSEMAR form for Pariwisata:
PANTAUSEMAR_CATEGORIES["pariwisata"] = ("815111a4-2beb-41f0-a44a-d6d11dfc31ca", "Pariwisata")

_ARTICLE_RE = re.compile(r'<article\s+class=["\']stream-card["\']\s*>(.*?)</article>', re.I | re.S)
_SOURCE_RE = re.compile(r'https://livepantau\.semarangkota\.go\.id/[^\s"\'<>]+\.m3u8', re.I)
_TITLE_RE = re.compile(r'<h3\s+class=["\']stream-title["\']\s*>(.*?)</h3>', re.I | re.S)
_CHIP_RE = re.compile(r'<span\s+class=["\']stream-chip["\']\s*>(.*?)</span>', re.I | re.S)
_TOTAL_STREAMS_RE = re.compile(r'(\d+)\s+stream\b', re.I)
_PAGE_NUM_RE = re.compile(r'(?:\?|&amp;|&)page=(\d+)')
_TAG_STRIP_RE = re.compile(r'<[^>]+>')


@dataclass(slots=True, frozen=True)
class PantauSemarCamera:
    id: str
    title: str
    category_key: str
    category_label: str
    status: str
    stream_url: str


@dataclass(slots=True, frozen=True)
class PantauSemarPageResult:
    category_key: str
    category_label: str
    page: int
    total_pages: int
    total_streams: int
    cameras: list[PantauSemarCamera]


def _clean_html_text(fragment: str) -> str:
    no_tags = _TAG_STRIP_RE.sub(" ", fragment)
    unescaped = html_lib.unescape(no_tags)
    return re.sub(r"\s+", " ", unescaped).strip()


def parse_pantausemar_html(
    raw_html: str,
    category_key: str = "lalin",
    page: int = 1,
) -> PantauSemarPageResult:
    _, category_label = PANTAUSEMAR_CATEGORIES.get(
        category_key, ("", "PANTAUSEMAR Kota Semarang")
    )

    cameras: list[PantauSemarCamera] = []
    seen_urls: set[str] = set()

    for block in _ARTICLE_RE.findall(raw_html):
        url_m = _SOURCE_RE.search(block)
        if not url_m:
            continue
        stream_url = url_m.group(0).strip()
        if stream_url in seen_urls:
            continue
        seen_urls.add(stream_url)

        title_m = _TITLE_RE.search(block)
        title = _clean_html_text(title_m.group(1)) if title_m else "CCTV Semarang"

        chips = [_clean_html_text(c) for c in _CHIP_RE.findall(block)]
        status = next((c for c in chips if c.lower() in ("aktif", "offline", "nonaktif")), "Aktif")

        parts = stream_url.split("/")
        cam_uuid = parts[-2] if len(parts) >= 2 else str(len(cameras) + 1)
        cameras.append(
            PantauSemarCamera(
                id=cam_uuid,
                title=title,
                category_key=category_key,
                category_label=category_label,
                status=status,
                stream_url=stream_url,
            )
        )

    total_m = _TOTAL_STREAMS_RE.search(raw_html)
    total_streams = int(total_m.group(1)) if total_m else len(cameras)

    page_nums = [int(n) for n in _PAGE_NUM_RE.findall(raw_html)]
    total_pages = max([page, *page_nums]) if page_nums else 1

    return PantauSemarPageResult(
        category_key=category_key,
        category_label=category_label,
        page=page,
        total_pages=total_pages,
        total_streams=total_streams,
        cameras=cameras,
    )


class PantauSemarCatalogService:
    """Fetches and caches public HLS camera listings from pantausemar.semarangkota.go.id."""

    def __init__(self, cache_ttl_sec: float = 300.0, timeout_sec: float = 10.0) -> None:
        self._cache_ttl_sec = cache_ttl_sec
        self._timeout_sec = timeout_sec
        self._lock = threading.Lock()
        self._page_cache: dict[tuple[str, int], tuple[float, PantauSemarPageResult]] = {}

    def _fetch_page(self, category_key: str, page: int) -> PantauSemarPageResult:
        now = time.monotonic()
        cache_key = (category_key, page)
        with self._lock:
            cached = self._page_cache.get(cache_key)
            if cached is not None and (now - cached[0]) < self._cache_ttl_sec:
                return cached[1]

        uuid_val, _ = PANTAUSEMAR_CATEGORIES.get(
            category_key, PANTAUSEMAR_CATEGORIES["lalin"]
        )
        params: dict[str, str | int] = {"uuid": uuid_val}
        if page > 1:
            params["page"] = page

        url = f"{PANTAUSEMAR_DASHBOARD_URL}?{urlencode(params)}"
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; TrafficMonitorCapstone/1.0)",
                "Accept": "text/html,application/xhtml+xml",
            },
        )
        with urllib.request.urlopen(req, timeout=self._timeout_sec) as resp:
            raw_html = resp.read().decode("utf-8", errors="ignore")

        parsed = parse_pantausemar_html(raw_html, category_key=category_key, page=page)
        with self._lock:
            self._page_cache[cache_key] = (time.monotonic(), parsed)
        return parsed

    def list_cameras(
        self,
        category_key: str = "lalin",
        page: int = 1,
        search_query: str | None = None,
    ) -> PantauSemarPageResult:
        cat = category_key if category_key in PANTAUSEMAR_CATEGORIES else "lalin"
        safe_page = max(1, int(page))
        query = (search_query or "").strip().lower()

        first = self._fetch_page(cat, safe_page if not query else 1)
        if not query:
            return first

        # When searching by street/location name, scan up to the first 8 pages concurrently
        # (cached for 5 minutes) so users can find intersections across Kota Semarang quickly.
        max_scan_pages = min(first.total_pages, 8)
        pages_to_scan = list(range(2, max_scan_pages + 1))
        results = [first]
        if pages_to_scan:
            with ThreadPoolExecutor(max_workers=4) as pool:
                futures = [pool.submit(self._fetch_page, cat, p) for p in pages_to_scan]
                for fut in futures:
                    try:
                        results.append(fut.result())
                    except Exception:
                        continue

        matched: list[PantauSemarCamera] = []
        seen_ids: set[str] = set()
        for res in results:
            for cam in res.cameras:
                if cam.id not in seen_ids and query in cam.title.lower():
                    seen_ids.add(cam.id)
                    matched.append(cam)

        return PantauSemarPageResult(
            category_key=cat,
            category_label=first.category_label,
            page=1,
            total_pages=1,
            total_streams=len(matched),
            cameras=matched,
        )
