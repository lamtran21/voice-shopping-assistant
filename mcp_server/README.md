# MCP server

One server, two tools. The agent in the notebook calls both through MCP.

| Tool | What it does |
|---|---|
| `rag.search` | Searches the private catalog (vector + BM25, with price/category/brand filters). Same code as the notebook, so results match. |
| `web.search` | Live web search (Serper) for current price and availability. |

There's also a resource, `catalog://product/{doc_id}`, that returns the full catalog record for a cited product.

## Run

```bash
pip install -r requirements.txt     # from the repo root
python mcp_server/server.py                      # stdio (the notebook starts it this way)
python mcp_server/server.py --http --port 8000   # HTTP at http://localhost:8000/mcp
```

The first start builds `chroma_db/` if it's missing (a few minutes on CPU).

Keys go in `.env` locally or Colab Secrets. The only key is `SERPER_API_KEY`. Without it, `web.search` returns nothing and the agent just uses the catalog.

To see the tools and try them by hand:

```bash
npx @modelcontextprotocol/inspector python mcp_server/server.py
```

## In the notebook

The tools cell starts the server and swaps `rag_search` / `web_search` for MCP calls. Nothing else in the graph changes. It prints the discovered tools when it starts.

In Colab, clone the repo first so the notebook can find `mcp_server/server.py`, and add `SERPER_API_KEY` to Secrets. Set `USE_MCP=0` to skip MCP and use the local tools.

## Schemas

**`rag.search`**

Input: `query` (str), `k` (int, 1-20, default 5), `max_price`, `min_price` (USD), `category`, `brand`

Output:
```json
{"count": 1, "results": [{"doc_id": "27dafe72...", "title": "...", "price": 13.37, "category": "Toys & Games",
  "sub_category": "Learning & Education", "brand": "", "image_url": "...", "distance": 0.41,
  "rrf": 0.0325, "source": "both", "snippet": "..."}]}
```

The brief's example has `sku` and `rating`. This dataset has neither, so `doc_id` is the id.

**`web.search`**

Input: `query` (str), `k` (int, 1-10, default 3), `mode` (`shopping` or `general`, default `shopping`)

Output:
```json
{"provider": "serper", "cached": false, "error": null,
 "results": [{"title": "...", "url": "https://...", "snippet": "Target | $15.49 | Free delivery",
   "price": 15.49, "availability": "listed for sale", "rating": 4.7, "rating_count": 1200,
   "seller": "Target", "retrieved_at": "2026-11-28T03:10:00+00:00"}]}
```

`shopping` mode gives store listings with prices and ratings. `general` mode gives web pages; price and availability are pulled from the snippet when they're there. If `shopping` returns fewer than `k` usable hits (many hits have no link, and older products are listed mostly on blocked resale sites), the tool tops up the list with `general` hits. That costs one more Serper search.

## Caching, limits, logging

- **Cache:** same query within 5 min (`WEB_CACHE_TTL`) comes from cache, `cached: true`. Saved to `logs/web_cache.json`, so it survives restarts.
- **Rate limit:** at least 1 s between real searches, max 30/min, max 300 per run (`WEB_MAX_CALLS`). Over the limit you get an empty result with an `error`.
- **Log:** every call goes to `logs/mcp_tool_log.jsonl`: time, tool, args, latency, provider, cache hit, result ids/URLs, errors. Keys are never logged.
- **Server output:** when the notebook starts the server, its stderr goes to `logs/server_stderr.log`.

## Safety

- Web text is untrusted: HTML is stripped and snippets are cut to 300 chars before the agent sees them.
- Used/resale sites (Poshmark, eBay, Mercari, ...) are blocked by default, since their prices aren't store prices. So are social media and wiki sites (Pinterest, Facebook, Fandom, ...), which turn up in general search but aren't listings. `WEB_BLOCKED_DOMAINS` replaces that list; `WEB_ALLOWED_DOMAINS` keeps only the sites you list. Both also match the seller name, since shopping links all point to google.com.
- Only the server reads the Serper key. Error messages have it masked.

## Test modes

Set `WEB_MODE` to fake bad web results (for ProofAgent and edge-case demos):

| `WEB_MODE` | `web.search` returns |
|---|---|
| `live` | real results (default) |
| `conflict` | a live price about 2x the real one, so the agent has to flag the conflict |
| `empty` | nothing, like a discontinued product |
| `error` | a failure, so the agent has to fall back to the catalog |
