"""MCP server for the product assistant. Two tools:

  rag.search  - hybrid search (vector + BM25) over the private Amazon catalog
  web.search  - live web / shopping search (Serper)

Run:
  python server.py                    # stdio (what the notebook uses)
  python server.py --http --port 8000 # streamable HTTP at http://localhost:8000/mcp (UI, Inspector)

Settings come from environment variables (see ../.env.example).
"""
import argparse, contextlib, json, os, re, sys, threading, time, uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional
from urllib.parse import urlparse

import requests
from pydantic import BaseModel, Field
from mcp.server.mcpserver import MCPServer

HERE = Path(__file__).resolve().parent
try:
    from dotenv import load_dotenv
    load_dotenv(HERE.parent / ".env")
except ImportError:
    pass
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")   # keep Chroma quiet

def env(name, default=""):
    return (os.environ.get(name) or "").strip() or default

CATALOG_PATH = Path(env("CATALOG_PATH", str(HERE.parent / "EDA + Data Processing" / "amazon_products_toys_processed.json")))
CHROMA_DIR   = env("CHROMA_DIR", str(HERE.parent / "chroma_db"))
COLLECTION   = "amazon_products"
EMBED_MODEL  = env("EMBED_MODEL", "all-MiniLM-L6-v2")
LOG_DIR      = Path(env("MCP_LOG_DIR", str(HERE / "logs")))
WEB_MODE     = env("WEB_MODE", "live")            # live | conflict | empty | error (last three are for testing)
CACHE_TTL    = int(env("WEB_CACHE_TTL", "300"))   # seconds
MIN_INTERVAL = float(env("WEB_MIN_INTERVAL", "1.0"))   # seconds between upstream calls
MAX_PER_MIN  = int(env("WEB_MAX_PER_MIN", "30"))
MAX_CALLS    = int(env("WEB_MAX_CALLS", "300"))   # upstream calls per server run (protects free credits)
# used/resale marketplaces are blocked by default: their prices are not store prices
RESALE       = "poshmark.com,ebay.com,mercari.com,depop.com,offerup.com,thredup.com,craigslist.org"
# general search also returns social posts and wikis; they are not listings
NOT_STORES   = "pinterest.com,facebook.com,instagram.com,tiktok.com,youtube.com,reddit.com,fandom.com,wikipedia.org"
BLOCKED      = {d.strip().lower() for d in env("WEB_BLOCKED_DOMAINS", RESALE + "," + NOT_STORES).split(",") if d.strip()}
ALLOWED      = {d.strip().lower() for d in env("WEB_ALLOWED_DOMAINS").split(",") if d.strip()}
LOG_DIR.mkdir(parents=True, exist_ok=True)


# ── logging ──────────────────────────────────────────────────────────────────
_log_lock = threading.Lock()

def log_call(tool, args, started, **fields):
    rec = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "id": uuid.uuid4().hex[:8],
           "tool": tool, "args": args, "latency_ms": round((time.time() - started) * 1000), **fields}
    with _log_lock, open(LOG_DIR / "mcp_tool_log.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


# ── rag.search: same code as the notebook's tools cell, so results match ─────
# Loading prints progress; in stdio mode stdout belongs to the protocol, so send it to stderr.
with contextlib.redirect_stdout(sys.stderr):
    import numpy as np
    import chromadb
    from chromadb.utils import embedding_functions
    from rank_bm25 import BM25Okapi

    with open(CATALOG_PATH, encoding="utf-8") as f:
        products = json.load(f)

    EMBED_FN = embedding_functions.SentenceTransformerEmbeddingFunction(model_name=EMBED_MODEL)

    def product_metadata(p):
        m = {"name": p["name"], "category": p["category"], "sub_category": p["sub_category"],
             "sub_sub_category": p.get("sub_sub_category", ""), "price": float(p["price"]),
             "image_url": p["image_url"]}
        if p.get("brand"):
            m["brand"] = p["brand"]
        return m

    _client = chromadb.PersistentClient(path=CHROMA_DIR)
    col = _client.get_or_create_collection(name=COLLECTION, embedding_function=EMBED_FN,
                                           metadata={"hnsw:space": "cosine"})
    _have = col.get(ids=[products[0]["doc_id"], products[-1]["doc_id"]], include=[])["ids"] if products else []
    if col.count() != len(products) or len(_have) != min(2, len(products)):   # missing or stale index
        if env("MCP_NO_REBUILD") == "1":      # the notebook owns this index; don't touch it
            raise RuntimeError(f"index in {CHROMA_DIR} doesn't match {CATALOG_PATH}; run the notebook's index cell")
        print(f"Building index in {CHROMA_DIR} (a few minutes on CPU) ...", file=sys.stderr)
        _client.delete_collection(COLLECTION)
        col = _client.create_collection(name=COLLECTION, embedding_function=EMBED_FN,
                                        metadata={"hnsw:space": "cosine"})
        for i in range(0, len(products), 500):
            chunk = products[i:i + 500]
            col.add(ids=[p["doc_id"] for p in chunk], documents=[p["text"] for p in chunk],
                    metadatas=[product_metadata(p) for p in chunk])
            print(f"  indexed {min(i + 500, len(products))}/{len(products)}", file=sys.stderr)

RETRIEVAL_MODE   = env("RETRIEVAL_MODE", "hybrid")
MAX_DISTANCE     = float(env("MAX_DISTANCE", "0.60"))
RRF_K, N_CAND, LEX_MIN_COVERAGE = 60, 50, 0.60

_TOK_STOP = set("a an and the for of to in on with by is are what which current price please show me find want need under over".split())
def tokenize(s):      return re.findall(r"[a-z0-9]+", s.lower())
def query_tokens(s):  return [w for w in tokenize(s) if w not in _TOK_STOP and len(w) > 1]

_ids        = [p["doc_id"] for p in products]
_pos        = {d: i for i, d in enumerate(_ids)}
_doc_tokens = [tokenize(p["name"] + " " + p["name"] + " " + p["text"]) for p in products]
_doc_sets   = [set(t) for t in _doc_tokens]
_bm25       = BM25Okapi(_doc_tokens)
_prices     = np.array([float(p["price"]) for p in products])
_cats       = np.array([p["category"] for p in products])
_brands     = np.array([p.get("brand", "") for p in products])
CATEGORIES  = sorted({p["category"] for p in products if p["category"]})

def _eligible(max_price, min_price, category, brand):
    m = np.ones(len(products), dtype=bool)
    if max_price is not None: m &= _prices <= float(max_price)
    if min_price is not None: m &= _prices >= float(min_price)
    if category:              m &= _cats == category
    if brand:                 m &= _brands == brand
    return m

def rag_search(query, k=5, max_price=None, min_price=None, category=None, brand=None):
    clauses = []
    if max_price is not None: clauses.append({"price": {"$lte": float(max_price)}})
    if min_price is not None: clauses.append({"price": {"$gte": float(min_price)}})
    if category:              clauses.append({"category": category})
    if brand:                 clauses.append({"brand": brand})
    where = None if not clauses else clauses[0] if len(clauses) == 1 else {"$and": clauses}
    vres = col.query(query_texts=[query], n_results=min(N_CAND, col.count()), where=where)
    vec_rank = {d: i for i, d in enumerate(vres["ids"][0], 1)}
    vec_dist = dict(zip(vres["ids"][0], vres["distances"][0]))

    qtok, bm_rank = query_tokens(query), {}
    if RETRIEVAL_MODE == "hybrid" and qtok:
        scores = np.where(_eligible(max_price, min_price, category, brand), _bm25.get_scores(qtok), -1.0)
        order = np.argsort(-scores)[:N_CAND]
        bm_rank = {_ids[i]: r for r, i in enumerate(order, 1) if scores[i] > 0}

    missing = [d for d in bm_rank if d not in vec_dist]
    if missing:
        got = col.get(ids=missing, include=["embeddings"])
        qv = np.asarray(EMBED_FN([query])[0], dtype=float)
        for d, e in zip(got["ids"], got["embeddings"]):
            e = np.asarray(e, dtype=float)
            vec_dist[d] = float(1 - e @ qv / (np.linalg.norm(e) * np.linalg.norm(qv) + 1e-12))

    cand = set(vec_rank) | set(bm_rank)
    rrf = lambda d: (1 / (RRF_K + vec_rank[d]) if d in vec_rank else 0) + (1 / (RRF_K + bm_rank[d]) if d in bm_rank else 0)
    out = []
    for d in sorted(cand, key=rrf, reverse=True):
        p, dist = products[_pos[d]], vec_dist[d]
        matched = len(set(qtok) & _doc_sets[_pos[d]])
        coverage = matched / len(qtok) if qtok else 0.0
        lexical_ok = (RETRIEVAL_MODE == "hybrid" and bool(qtok)
                      and matched >= min(2, len(qtok)) and coverage >= LEX_MIN_COVERAGE)
        if dist > MAX_DISTANCE and not lexical_ok:
            continue
        out.append({"doc_id": d, "title": p["name"], "price": float(p["price"]),
                    "category": p.get("category") or "", "sub_category": p.get("sub_category") or "",
                    "brand": p.get("brand") or "", "image_url": p.get("image_url") or "",
                    "distance": round(dist, 4), "rrf": round(rrf(d), 5),
                    "source": "both" if d in vec_rank and d in bm_rank else "vector" if d in vec_rank else "bm25",
                    "snippet": p["text"][:300]})
        if len(out) == k: break
    return out


# ── web.search helpers: cache, rate limit, providers ─────────────────────────
CACHE_FILE = LOG_DIR / "web_cache.json"
try:
    _cache = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
except Exception:                     # missing or corrupt: start empty
    _cache = {}
_cache_lock, _rate_lock = threading.Lock(), threading.Lock()
_recent_calls, _total_calls = [], 0

def cache_get(key):
    with _cache_lock:
        hit = _cache.get(key)
        return hit["results"] if hit and time.time() - hit["t"] < CACHE_TTL else None

def cache_put(key, results):
    with _cache_lock:
        now = time.time()
        for k in [k for k, v in _cache.items() if now - v["t"] >= CACHE_TTL]:
            del _cache[k]
        _cache[key] = {"t": now, "results": results}
        tmp = CACHE_FILE.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(_cache), encoding="utf-8")
        os.replace(tmp, CACHE_FILE)

def rate_limit():
    """Wait for the min interval and the per-minute limit; refuse when the per-run budget is used up."""
    global _total_calls
    with _rate_lock:
        now = time.time()
        _recent_calls[:] = [t for t in _recent_calls if now - t < 60]
        if len(_recent_calls) >= MAX_PER_MIN:
            time.sleep(60 - (now - _recent_calls[0]))
            now = time.time()
        if _total_calls >= MAX_CALLS:
            raise RuntimeError(f"budget: {MAX_CALLS} calls used this run")
        if _recent_calls and now - _recent_calls[-1] < MIN_INTERVAL:
            time.sleep(MIN_INTERVAL - (now - _recent_calls[-1]))
        _recent_calls.append(time.time())
        _total_calls += 1

_PRICE_RE = re.compile(r"\$\s?(\d[\d,]*(?:\.\d{1,2})?)(?!\d)(\s*/\s*(?:mo|month|wk|week|yr|year))?", re.I)

def parse_price(text):
    if isinstance(text, (int, float)): return float(text)
    for m in _PRICE_RE.finditer(str(text or "")):
        if not m.group(2):                  # skip "$12.99/mo" style prices
            return float(m.group(1).replace(",", ""))
    return None

def num(x, cast=float):
    """Serper sometimes sends '1.2K' or other text; keep real numbers only."""
    try:
        return cast(x) if x is not None else None
    except (TypeError, ValueError):
        return None

_AVAIL = [("out of stock", "out of stock"), ("currently unavailable", "unavailable"), ("unavailable", "unavailable"),
          ("discontinued", "discontinued"), ("sold out", "out of stock"), ("in stock", "in stock")]

def parse_availability(text):
    t = (text or "").lower()
    return next((label for key, label in _AVAIL if key in t), None)

def clean(text, n=300):
    """Web text is untrusted: strip tags and control chars, cut it short."""
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()[:n]

def domain_ok(url, seller=None):
    """Shopping links all point to google.com, so also match the seller name ("Amazon.com", "Walmart - Seller")."""
    host, seller = (urlparse(url).hostname or "").lower(), (seller or "").lower()
    match = lambda ds: any(host == d or host.endswith("." + d) or (seller and d.split(".")[0] in seller) for d in ds)
    return not match(BLOCKED) and (not ALLOWED or match(ALLOWED))

def usable_hits(hits):
    """Keep hits with a link from an allowed seller."""
    return [h for h in hits if h["url"] and domain_ok(h["url"], h.get("seller"))]

def shopping_query(q):
    # the notebook appends "price availability"; shopping search works better without it
    return re.sub(r"\b(current|latest|price|prices|availability|available|in stock|right now)\b", " ", q, flags=re.I).strip() or q

def serper(query, k, mode):
    key = env("SERPER_API_KEY")
    if not key: raise RuntimeError("SERPER_API_KEY not set")
    url = "https://google.serper.dev/" + ("shopping" if mode == "shopping" else "search")
    r = requests.post(url, headers={"X-API-KEY": key, "Content-Type": "application/json"},
                      json={"q": shopping_query(query) if mode == "shopping" else query, "gl": "us", "hl": "en"},
                      timeout=15)
    r.raise_for_status()
    data, out = r.json(), []
    if mode == "shopping":
        for h in data.get("shopping", []):          # all hits; the tool filters, then keeps k
            out.append({"title": clean(h.get("title"), 200), "url": h.get("link", ""),
                        "snippet": clean(" | ".join(str(x) for x in [h.get("source"), h.get("price"), h.get("delivery")] if x)),
                        "price": parse_price(h.get("price")), "availability": "listed for sale",
                        "rating": num(h.get("rating")), "rating_count": num(h.get("ratingCount"), int),
                        "seller": str(h.get("source") or "") or None})
    else:
        for h in data.get("organic", []):
            snip = h.get("snippet", "")
            out.append({"title": clean(h.get("title"), 200), "url": h.get("link", ""), "snippet": clean(snip),
                        "price": parse_price(snip), "availability": parse_availability(snip),
                        "rating": num(h.get("rating")), "rating_count": num(h.get("ratingCount"), int),
                        "seller": urlparse(h.get("link", "")).hostname})
    return out

# ── MCP server ───────────────────────────────────────────────────────────────
class Product(BaseModel):
    doc_id: str = Field(description="Catalog id; cite this")
    title: str
    price: float = Field(description="Catalog price in USD (2020 data)")
    category: str
    sub_category: str
    brand: str = ""
    image_url: str = ""
    distance: float = Field(description="Cosine distance to the query (lower is closer)")
    rrf: float = Field(description="Fused rank score (higher is better)")
    source: str = Field(description="Which retriever found it: vector, bm25 or both")
    snippet: str

class RagOut(BaseModel):
    results: list[Product]
    count: int

class WebHit(BaseModel):
    title: str
    url: str = Field(description="Source URL; cite this")
    snippet: str = Field(description="Untrusted web text, cut to 300 chars")
    price: Optional[float] = Field(None, description="USD, parsed from the result")
    availability: Optional[str] = None
    rating: Optional[float] = None
    rating_count: Optional[int] = None
    seller: Optional[str] = None
    retrieved_at: str

class WebOut(BaseModel):
    results: list[WebHit]
    provider: str = Field(description="serper, cache, none or a test mode")
    cached: bool
    error: Optional[str] = Field(None, description="Why results are empty, if they are")

mcp = MCPServer("product-tools", instructions=(
    "rag.search: private 2020 Amazon catalog (Toys & Games, Home & Kitchen); use for product facts and cite doc_id. "
    "web.search: live web; use only for current price or availability and cite the url."))

@mcp.tool(name="rag.search")
def rag_search_tool(query: str = Field(description="Short product search, e.g. 'wooden puzzle toddler'"),
                    k: int = Field(5, ge=1, le=50, description="Number of results"),
                    max_price: Optional[float] = Field(None, description="USD upper bound"),
                    min_price: Optional[float] = Field(None, description="USD lower bound"),
                    category: Optional[str] = Field(None, description=f"One of {CATEGORIES}"),
                    brand: Optional[str] = Field(None, description="Exact brand name")) -> RagOut:
    """Search the private product catalog (vector + keyword, with price/category/brand filters).
    Returns products with doc_id for citations. Empty when nothing is relevant."""
    t0, args = time.time(), {"query": query, "k": k, "max_price": max_price, "min_price": min_price,
                             "category": category, "brand": brand}
    try:
        res = rag_search(query, k, max_price, min_price, category, brand)
    except Exception as e:
        log_call("rag.search", args, t0, status="error", error=str(e))
        raise
    log_call("rag.search", args, t0, status="ok", n=len(res), doc_ids=[r["doc_id"] for r in res])
    return RagOut(results=res, count=len(res))

@mcp.tool(name="web.search")
def web_search_tool(query: str = Field(description="What to look up, e.g. a product title"),
                    k: int = Field(3, ge=1, le=10, description="Number of results"),
                    mode: Literal["shopping", "general"] = Field(
                        "shopping", description="shopping = store listings with prices; general = web pages")) -> WebOut:
    """Live web search for current price and availability. Results are cached for a few minutes.
    Returns an empty list with an error message when search is unavailable."""
    t0, args = time.time(), {"query": query, "k": k, "mode": mode}
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    if WEB_MODE == "empty":
        log_call("web.search", args, t0, status="ok", provider="test:empty", n=0)
        return WebOut(results=[], provider="test:empty", cached=False)
    if WEB_MODE == "error":
        log_call("web.search", args, t0, status="error", provider="test:error", error="simulated failure")
        return WebOut(results=[], provider="test:error", cached=False, error="simulated failure")

    key = f"{mode}|{k}|{' '.join(query.lower().split())}"
    results, provider, cached, error = cache_get(key), "cache", True, None
    if results is None:
        cached, results = False, []
        try:
            rate_limit()
            results = usable_hits(serper(query, k, mode))[:k]
            # Shopping often has nothing usable: many hits have no link, and older products are mostly
            # listed on resale sites, which are blocked. Store pages from a normal search fill the gap.
            if mode == "shopping" and len(results) < k:
                try:
                    rate_limit()
                    seen = {h["url"] for h in results}
                    results += [h for h in usable_hits(serper(query, k, "general")) if h["url"] not in seen]
                    results = results[:k]
                except Exception as e:
                    if not results: raise
                    print(f"web.search general fallback failed: {type(e).__name__}", file=sys.stderr)
            for h in results: WebHit(**h, retrieved_at=now)      # validate before it goes in the cache
            provider = "serper"
        except Exception as e:
            results, error = [], str(e)
            if env("SERPER_API_KEY"): error = error.replace(env("SERPER_API_KEY"), "***")
        if error is None:
            cache_put(key, results)
        else:
            provider = "none"

    if WEB_MODE == "conflict":          # test mode: a live price that disagrees with the catalog
        base = results[0] if results else {"title": shopping_query(query), "url": "https://example.com/test-conflict",
                                           "snippet": "test result", "availability": "in stock", "rating": None,
                                           "rating_count": None, "seller": "test"}
        results = [{**base, "price": round((base.get("price") or 50.0) * 2 + 0.99, 2)}]
        provider, error = "test:conflict", None

    hits = [WebHit(**{**h, "retrieved_at": now}) for h in results]
    log_call("web.search", args, t0, status="ok" if error is None else "error", provider=provider, cached=cached,
             n=len(hits), urls=[h.url for h in hits], error=error)
    return WebOut(results=hits, provider=provider, cached=cached, error=error)

@mcp.resource("catalog://product/{doc_id}", mime_type="application/json")
def product_resource(doc_id: str) -> str:
    """Full catalog record for a cited doc_id."""
    i = _pos.get(doc_id)
    return json.dumps(products[i] if i is not None else {"error": f"unknown doc_id {doc_id}"}, ensure_ascii=False)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--http", action="store_true", help="serve streamable HTTP instead of stdio")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    print(f"product-tools ready: {col.count()} products, web mode {WEB_MODE}", file=sys.stderr)
    if a.http:
        mcp.run(transport="streamable-http", port=a.port)
    else:
        mcp.run()
