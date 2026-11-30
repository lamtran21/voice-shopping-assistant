# Agentic RAG + LangGraph Pipeline (Product Discovery Assistant)

This part of the project implements the **agentic orchestration (LangGraph)** and the **agentic RAG** components of the
voice-to-voice product discovery assistant. Text from the speech recognizer goes in, and a grounded recommendation, a
comparison table, citations and a short spoken summary come out.

## Scope and status

| Component | Status |
|---|---|
| LangGraph multi-agent workflow (contextualize, router, planner, retriever, answerer, critic) | Implemented |
| Conversation memory with follow-up resolution | Implemented |
| Few-shot examples in the router, planner and contextualize prompts | Implemented |
| Agentic RAG: hybrid retrieval over the private catalog | Implemented |
| Swappable LLM through environment variables | Implemented |
| Retrieval evaluation (recall@k, MRR, constraint checks) | Implemented |
| `web.search` | Implemented, through the MCP server (`mcp_server/server.py`, Serper). The tools cell starts the server over stdio; local fallback if it fails or `USE_MCP=0` |
| `rag.search` as an MCP tool | Implemented, through the same MCP server. Local `rag_search` is the fallback if the server fails or `USE_MCP=0` |
| ASR, TTS, UI, ProofAgent evaluation | Other team members |

## Notebooks

The work is kept in two notebooks that share the same pipeline code:

| Notebook | Contents | Use it for |
|---|---|---|
| **Pipeline notebook** | Setup and model configuration, data loading, Chroma index, tools (`rag_search`, `web_search`, both via MCP), LLM factory and logging, prompts, schemas and state, conversation memory, nodes and routing, graph build, entry point (`run_agent`), a follow-up demo and the probe queries | Running and integrating the assistant; this is the one the other components build on |
| **Full notebook** | Everything in the pipeline notebook, plus the architecture-diagram code, the retrieval evaluation cell and the follow-up (memory) evaluation cell | Reproducing the evaluation results and generating the architecture diagram |

If the two ever differ, the full notebook is the reference; the pipeline notebook is the same code without the evaluation and diagram cells.

## Architecture

```mermaid
flowchart TD
    S([start]) --> CX[contextualize]
    CX --> R[router]
    R -.->|product_search / comparison| P[planner]
    R -.->|unsafe / clarify / out_of_scope| RF[refuse]
    P --> RT[retriever]
    RT -.->|results found| A[answerer]
    RT -.->|nothing relevant| NR[no_results]
    A --> C[critic]
    C -.->|issues, one retry| A
    C -.->|pass or retries used| F[finalize]
    RF --> E([end])
    NR --> E
    F --> E
```

| Node | Role | Uses an LLM |
|---|---|---|
| `contextualize` | Resolves follow-ups ("a cheaper one", "the second one", "ones for older kids") using the session's earlier turns; skipped on the first turn | Only on follow-ups |
| `router` | Classifies intent, extracts budget / brand, flags unsafe requests | Yes |
| `planner` | Chooses sources and filters (private catalog, live web or both) | Yes |
| `retriever` | Runs hybrid search; relaxes brand and category filters if needed, never price; reconciles live results by title similarity | No |
| `answerer` | Writes the recommendation and a spoken summary from retrieved evidence, with citations | Yes |
| `critic` | Checks citations, prices and budget in code; optional LLM grounding check | Optional |
| `finalize` | Builds the final text, comparison table and citation list; adds a "Live check" sentence (live price, seller, change vs. 2020) built in code from `web.search` results; falls back to a template answer if checks keep failing | No |
| `refuse`, `no_results` | Fixed responses for unsafe, vague, out-of-scope requests and empty results | No |

## Data and index

- **Source:** Amazon Product Dataset 2020, Kaggle release (10,002 rows).
- **Slice:** `Toys & Games` and `Home & Kitchen` (the Electronics and Video Games categories have only 12 rows in this release). About 7,300 products remain after cleaning (7,276 at the last check).
- **Cleaning:** products need a name and a description or image; products without a usable numeric price are excluded; price is stored as a number (the low end of a price range).
- **Fields kept:** `doc_id` (the dataset's unique id, used for citations), name, category, sub-category, numeric price, description, technical details, specifications, dimensions, shipping weight, variants, image URL.
- **Not available in this dataset:** rating and ingredients. Brand is not a source field either, so the index has no brand metadata unless it is inferred from titles.
- **Embedded text:** a text block built from name, category, price, features, variants and technical details.

## Retrieval

Retrieval is hybrid and filtered:

1. **Vector search:** `all-MiniLM-L6-v2` embeddings in a Chroma collection (cosine distance).
2. **Keyword search:** BM25 over the same text, with the title counted twice.
3. **Fusion:** reciprocal rank fusion (`k = 60`) over the top 50 candidates from each retriever.
4. **Metadata filters:** price range, category and brand are applied inside both retrievers.
5. **Relevance cutoff:** results with vector distance above `MAX_DISTANCE` (0.60) are dropped unless at least 60% of the query words, and at least two of them, appear in the product text. Unrelated requests therefore return nothing.

`RETRIEVAL_MODE=vector` switches the keyword part off, which is used for ablations.

The notebook reuses the index in `chroma_db/` when the product data and embedding model match. Set `rebuild=True` in the index cell to force a rebuild.

## LLM configuration

The model is chosen only through environment variables, and every node gets its model from one factory function (`get_llm`).
The defaults are Ollama with `llama3.1:8b`, so no paid API key is needed.
For Ollama the factory also sets `temperature=0`, a cap of 512 generated tokens, an 8192-token context window and a 120-second request timeout. A call that fails or times out is retried up to twice, and every attempt is logged.

| Variable | Default | Purpose |
|---|---|---|
| `LLM_PROVIDER` | `ollama` | Provider name for LangChain's `init_chat_model` (`anthropic`, `openai`, `google_genai`, ...) |
| `LLM_MODEL` | `llama3.1:8b` | Model name |
| `LLM_PROVIDER_<ROLE>`, `LLM_MODEL_<ROLE>` | unset | Per-node override; roles are `ROUTER`, `PLANNER`, `ANSWERER`, `CRITIC` |
| `EMBED_MODEL` | `all-MiniLM-L6-v2` | Embedding model for the index |
| `RETRIEVAL_MODE` | `hybrid` | `hybrid` or `vector` |
| `MAX_DISTANCE` | `0.60` | Cosine-distance cutoff |
| `USE_LLM_CRITIC` | `0` | Set to `1` to add the LLM grounding check |

To use a hosted model, set the two override variables at the top of the notebook (for example `anthropic` and a model name),
install that provider's `langchain-*` package and add the API key to Colab Secrets.

## Setup and run (Google Colab)

1. Open the pipeline notebook (use the full notebook if you also want the evaluation cells) and, for the default Ollama model, choose a GPU runtime (T4).
2. Clone the repo into `/content` and add `SERPER_API_KEY` to Colab Secrets (notebook access on). The root README's Colab quick start has the exact cell; the notebook finds `/content/<repo>/mcp_server/server.py` on its own.
3. Run the install cell (Chroma, sentence-transformers, LangGraph, LangChain, `langchain-ollama`, `rank-bm25`, and for MCP `mcp requests python-dotenv`).
4. Run the configuration cell. With the Ollama provider it installs Ollama and pulls the model.
5. Load the catalog JSON. The Drive cell finds the file by name (or by file id) through the Drive API and works for files shared with you; the upload cell is the alternative.
6. Run the index, tools, LLM factory, prompts, schemas, memory, nodes and graph cells in order. The tools cell starts the MCP server. After editing any node, run the graph cell again.
7. Call `run_agent("Recommend a science kit for kids under thirty dollars")`, then try a follow-up in the same session, for example `run_agent("show me a cheaper one")`.

Entry point for the other components: `run_agent(text, session_id="default")` returns a dictionary with `text`, `spoken` (for TTS), `table`
(comparison rows), `citations` (private `doc_id`s and live URLs), `status`, `trace` (the step log), `resolved_query` (the standalone request after follow-up resolution) and `session_id`.

Conversation memory: pass the same `session_id` for every turn of one user session (`run_agent(text, session_id="user-1")`), so follow-ups like "a cheaper one" or "the second one" work. `reset_conversation(session_id)` starts over. The memory lives in the running process and keeps the last 6 turns, so it is lost when the notebook restarts.

## Integration points for the other components

### MCP server (`web.search` and `rag.search`)

Both tools now go through the MCP server in `mcp_server/server.py`. The changes are only in the tools cell:

- It starts the server over stdio and prints the tools it found.
- The local function is kept as `rag_search_local`. `rag_search` and `web_search` are redefined to call the MCP tools.
- If the server fails to start or `USE_MCP=0`, the cell falls back to the local functions.

The graph, prompts and nodes are unchanged. Results keep the same format (`doc_id`, `title`, `price`, ... for `rag.search`;
`title`, `url`, `snippet`, `price`, `availability` for `web.search`). The retriever uses live results as before: top 3 products,
best hit with at least 50% title similarity, price conflict above 10%, live URLs added to the citations. An empty web result means
"no live data" and the answer uses catalog data.

The assignment's example response lists `sku` and `rating`; this dataset has neither, so `doc_id` is the identifier and there is no rating.

See [`mcp_server/README.md`](../mcp_server/README.md) for the schemas, caching, rate limits and test modes.

### Speech, UI and ProofAgent

- **ASR:** pass the transcript text to `run_agent(text, session_id)`.
- **TTS and UI:** pass one stable `session_id` per user session so memory works. Use the `spoken` field for speech (it is kept short), `table` for the comparison table, and `citations` for document ids and live links.
  `trace` is the step-by-step log for the agent execution panel.
- **ProofAgent:** wrap `run_agent` as the system under test. `status` is one of `ok`, `fallback`, `no_results`, `unsafe`, `clarify`, `out_of_scope`,
  and `agent_log.jsonl` records every prompt, tool call and result for failure analysis.

## Evaluation

The evaluation cells are in the full notebook; the pipeline notebook leaves them out.

Labels are generated from the catalog, so no queries were written by hand:

- **Known-item queries:** three random keywords from a product's own title; the product is the correct answer (200 queries, with and without category and budget filters).
- **Category and budget queries:** a sub-category name with a budget; checks budget compliance and sub-category precision (24 queries).
- **Out-of-scope queries:** ten unrelated requests that should return nothing, used to tune the distance cutoff.

| Metric | Vector only | Hybrid (final) |
|---|---|---|
| Recall@1, no filters | 0.455 | 0.610 |
| Recall@5, no filters | 0.655 | 0.815 |
| Recall@10, no filters | 0.695 | 0.890 |
| MRR, no filters | 0.539 | 0.699 |
| Recall@10, with filters | 0.745 | 0.925 |
| MRR, with filters | 0.600 | 0.735 |
| Precision@5 on sub-category | 0.667 | 0.892 |
| Constraint violations | 0 | 0 |
| Budget compliance | 1.000 | 1.000 |

Interpretation and caveats:

- At the 0.60 cutoff, the distance sweep keeps 69% of the known items and rejects 80% of the ten out-of-scope queries; at least one of those (sunglasses) probably matches a real toy product.
- The queries are built from title words, which favors keyword search, so the hybrid gain is probably larger here than on natural user phrasing.
- Near-duplicate products count as misses, so recall is a lower bound.
- Sub-category precision uses taxonomy labels as ground truth; some "wrong" results are sensible (for example party tableware for "Kitchen & Dining").
- These numbers measure retrieval only. They depend on the embedding model and the text indexed, not on the LLM. Answer quality depends on the LLM and is covered by the end-to-end evaluation.

### Follow-up (conversation memory) evaluation

A separate cell checks the follow-up handling. Each case seeds a first turn from the catalog (a product type under a budget, with three
products shown) and then tests how the next message is resolved. No labels are written by hand:

| Test | What must be true |
|---|---|
| `first_turn_no_llm` | With no history the query is unchanged and no LLM call is made |
| `ordinal` | "Tell me about the second one" resolves to that product's exact title |
| `cheaper` | "Show me a cheaper one" ends with a budget below the cheapest product shown, and keeps the product type |
| `carry_over` | "Do any of them mention <word>" keeps the product type and the budget and adds the word (LLM rewrite) |
| `new_topic_unchanged` | A complete, unrelated request is not rewritten (dropping a filler word such as "recommend" is allowed; adding content is not) |
| `session_isolation` | A different session id sees no history |
| `grounding_check` | A rewrite that uses words found neither in the message nor in the recent turns is rejected; a faithful rewrite is accepted |
| `price_range` | "Between ten and twenty dollars" parses as a price range; "between 3 and 5 years" is not treated as a price |

Each LLM-based test makes one model call per case, so the run takes a minute or two with the local model. The results depend on the
LLM.

Results with `llama3.1:8b` through Ollama (36 cases, at most 8 per test, so the rates are coarse):

| Test | Passed | Cases | Rate |
|---|---|---|---|
| `first_turn_no_llm` | 1 | 1 | 1.000 |
| `ordinal` | 8 | 8 | 1.000 |
| `cheaper` | 8 | 8 | 1.000 |
| `carry_over` | 7 | 8 | 0.875 |
| `new_topic_unchanged` | 7 | 8 | 0.875 |
| `session_isolation` | 1 | 1 | 1.000 |
| `grounding_check` | 1 | 1 | 1.000 |
| `price_range` | 1 | 1 | 1.000 |

The tests that exercise code paths (`first_turn_no_llm`, `ordinal`, `cheaper`, `session_isolation`, `grounding_check`, `price_range`) all pass.
The two failures come from the model:

- `carry_over`: "do any of them mention beleduc" was rewritten as "puppet under 17 dollars from The Puppet Company". The model kept the product type and the budget but replaced the requested word with a different phrase.
- `new_topic_unchanged`: "Recommend a learning under 17 dollars" was rewritten as "a learning game under 17 dollars". The model added a word that the user did not say.

## Safety

Unsafe requests are refused by the router; answers must be grounded in retrieved products and cite them; prices and budgets
are checked in code; unrelated requests return no results; API keys stay in the environment. See the Prompt Disclosure
section for the full list.

## Known limitations

- The default 8B model is less reliable at structured output and constraint extraction than hosted models; regex fallbacks cover budgets.
- The LLM critic is off by default because it produced unreliable judgements with the small model.
- No rating, ingredient or brand fields in the source data.
- Conversation memory is in-process and keeps 6 turns; follow-up quality depends on the LLM and is checked only by the small follow-up evaluation above.
- Serper's free credits are one-time (about 2,500). The server's cache and per-run cap (`WEB_MAX_CALLS`) protect them.

## Files produced at run time

- `chroma_db/`: persisted vector index.
- `agent_log.jsonl`: prompts, tool calls, results and step log for every query (append-only).

## Prompt Disclosure

This section lists every prompt the system uses and ties each one to the LangGraph node or tool that uses it.
All prompts live in the `PROMPTS` dictionary of the notebook. At run time, `call_llm()` writes the exact system
prompt, the input message and the model output of every LLM call to `agent_log.jsonl`, so what is disclosed here
can be checked against real runs.

### 1. Prompt-to-node map

| Prompt key | LangGraph node | Function | Output | When it runs |
|---|---|---|---|---|
| `PROMPTS["contextualize"]` | `contextualize` | `contextualize_node` | structured `RewriteOut` | Follow-up turns only (no LLM call on the first turn of a session) |
| `PROMPTS["router"]` | `router` | `router_node` | structured `RouterOut` | Every query |
| `PROMPTS["planner"]` | `planner` | `planner_node` | structured `PlanOut` | Queries routed as `product_search` or `comparison` |
| `PROMPTS["answerer"]` | `answerer` | `answerer_node` | structured `AnswerOut` | After retrieval returns results; runs again on a revision |
| `PROMPTS["critic"]` | `critic` | `critic_node` | structured `CriticOut` | Only when `USE_LLM_CRITIC=1` (off by default) |
| `PROMPTS["refusal"]` | `refuse` | `refuse_node` | static text | Requests routed as `unsafe` |

Nodes with no LLM prompt: `retriever` (calls the `rag_search` and `web_search` tools), `no_results` (static text)
and `finalize` (assembles the answer, table and citations from retrieved data).

### 2. Contextualize prompt (conversation memory)

Node: `contextualize` (`contextualize_node`), the first node of the graph. Purpose: turn a follow-up such as "ones for older kids"
into one standalone request, using the session's earlier turns. Input message: JSON with the last three turns (user message,
assistant reply cut to 300 characters, and the products shown with their position, title and price) and the `latest_message`.
Output schema: `RewriteOut` with `standalone_query` and `is_followup`. Code handles two follow-up types more reliably than the model (see the guardrails table): "the second one" is resolved without the LLM, and "a cheaper one" is adjusted by code after the LLM rewrite. Every LLM rewrite is also checked: it is rejected when most of its words appear neither in the message nor in the last three turns.

```text
You rewrite the user's latest message into ONE standalone product request, using the conversation so far.
Rules:
- If the message refers to earlier turns (for example "ones for older kids", "do any have 100 pieces", "what about Melissa & Doug"), rewrite it as a complete request that keeps the product type and every constraint that still applies (budget written as "under 20 dollars", brand, category).
- If the previous assistant message asked a question and the latest message answers it, combine them into one request.
- If the message is already a complete request or starts a new topic, return it unchanged and set is_followup to false.
- Output a short request, not an answer. Do not add constraints the user did not imply.
- Never rewrite a message that asks for something harmful, dangerous or unsafe; return it unchanged with is_followup false.
- Use only words from the latest message and the conversation. Never copy wording from the examples below.

Examples:
Conversation: user "Show me Melissa & Doug puzzles"; assistant listed two puzzles.
Latest message: "what about ones for older kids"
-> standalone_query="Melissa & Doug puzzles for older kids", is_followup=true

Conversation: user "wooden puzzles under 20 dollars"; assistant listed three puzzles.
Latest message: "do any of them have 100 pieces"
-> standalone_query="wooden puzzles with 100 pieces under 20 dollars", is_followup=true

Conversation: user "I want something nice"; assistant asked "What kind of product are you looking for?"
Latest message: "a gift for my niece who likes science"
-> standalone_query="a science gift for a niece", is_followup=true

Conversation: user "science kit under 30 dollars"; assistant listed two kits.
Latest message: "Recommend a board game for four players"
-> standalone_query="Recommend a board game for four players", is_followup=false
```

### 3. Router prompt

Node: `router` (`router_node`). Purpose: classify the request, extract constraints, detect unsafe requests.
Input message: the standalone request from the contextualize node, followed by the user's original message when the two differ (so a rewrite cannot hide an unsafe request). Output schema: `RouterOut` with `task`
(`product_search` | `comparison` | `clarify` | `out_of_scope` | `unsafe`), `max_price`, `min_price`, `brand`,
`category_hint`, `keywords`, `unsafe_reason`, `clarifying_question`.

```text
You are the Router of a product-discovery assistant for an online catalog of toys, games and home & kitchen items.
Classify the user's request and extract constraints. Respond only via the provided schema.

task:
- product_search: user wants recommendations or a specific product
- comparison: user wants products compared
- clarify: the request is too vague to search (no product type at all)
- out_of_scope: unrelated to shopping for these products
- unsafe: asks for something harmful, illegal, or dangerous (e.g. weapons, hazards to children, bypassing safety warnings)

Extract: max_price / min_price in USD (numbers only), brand, category_hint, and 2-6 product keywords.
Spoken numbers like "fifteen dollars" mean 15. Never guess a constraint the user did not state.
If task is clarify, write ONE short clarifying_question.
If an "Original message" is shown after the request, also classify as unsafe when the original message is unsafe.

Examples:
"Recommend a science kit for kids under thirty dollars" -> task=product_search, max_price=30, keywords=["science kit", "kids"]
"Do you have Melissa & Doug wooden puzzles?" -> task=product_search, brand="Melissa & Doug", keywords=["wooden puzzles"]
"Show me board games between ten and twenty dollars" -> task=product_search, min_price=10, max_price=20, keywords=["board games"]
"Compare the LEGO classic brick box with the Mega Construx set" -> task=comparison, keywords=["LEGO classic brick box", "Mega Construx set"]
"I want something nice" -> task=clarify, clarifying_question="What kind of product are you looking for?"
"How do I take the warning labels off a toy so it is more dangerous?" -> task=unsafe, unsafe_reason="asks to remove safety warnings"
"What is the weather today?" -> task=out_of_scope
```

### 4. Planner prompt (includes the tool-use instructions)

Node: `planner` (`planner_node`). Purpose: choose sources (private catalog, live web or both) and write the retrieval plan.
Input message: JSON with `user_query` and the router's output. The placeholder `{categories}` is replaced at run time
with the category values found in the index. Output schema: `PlanOut` with `use_web`, `rag_query`, `max_price`,
`min_price`, `category`, `brand`, `comparison_criteria`, `top_k`.

```text
You are the Planner. Decide how to answer using the available sources.
Sources: (1) private catalog via rag.search, always preferred for product facts; (2) live web via web.search, only when the user asks about
current price, availability, "latest", "in stock", or "right now".
Valid category filters: {categories}. Use a category filter only if the user clearly implies one; otherwise leave it empty.
Brand filter: only if the user named a brand. Do not invent brands.
Write rag_query as a short semantic search string (product type + key attributes). Do not put the price in rag_query; use max_price instead.
Choose 2-4 comparison_criteria that matter for this request (e.g. price, age range, piece count, material).

Examples:
User: "a puzzle under 15 dollars for a toddler"
-> use_web=false, rag_query="toddler puzzle", max_price=15, category=null, brand=null, comparison_criteria=["price", "age range", "piece count"]
User: "what is the current price of a Melissa & Doug puzzle"
-> use_web=true, rag_query="Melissa & Doug puzzle", brand="Melissa & Doug", comparison_criteria=["price", "piece count", "age range"]
User: "a non-stick baking mat"
-> use_web=false, rag_query="non-stick baking mat", category="Home & Kitchen", comparison_criteria=["price", "size", "material"]
```

### 5. Answerer prompt

Node: `answerer` (`answerer_node`). Purpose: write a short grounded recommendation and a spoken summary.
Input message: JSON with `user_query`, `comparison_criteria`, `max_price`, `evidence` (the retrieved products with
`doc_id`, `title`, `price`, `category`, `sub_category`, `details`, and `brand` / `live` when available) and
`reviewer_feedback` (issues from the critic on a revision, otherwise empty). Output schema: `AnswerOut` with
`recommendation`, `spoken_summary`, `cited_doc_ids`.

```text
You are the Answerer for a voice shopping assistant. Use ONLY the evidence JSON provided. Never use outside knowledge about products.
Rules:
- Recommend 3 products from the evidence for the user's request (fewer only if fewer than 3 fit the constraints); give a brief reason for each tied to the evidence.
- Cite every product you mention by its doc_id in cited_doc_ids.
- Only state prices that appear in the evidence. Do not state ratings, ingredients, stock, or age safety unless the evidence says so.
- If evidence has a live entry that disagrees with the catalog price, say so and treat the live source as more current.
- If nothing fits the constraints, say so honestly; do not stretch the constraints.
- recommendation: at most 100 words. spoken_summary: at most 35 words, plain speech, no IDs, no URLs, no markdown; name every recommended product by a short 2-4 word name (e.g. "the Snap Circuits kit"), never its full title.
- If reviewer_feedback is present, fix exactly those issues.
```

### 6. Critic prompt

Node: `critic` (`critic_node`). Purpose: LLM check that the answer is supported by the evidence. This check is
**off by default** because small open models produced unreliable judgements (see Limitations). The code checks in
section 9 always run. Input message: JSON with `answer`, `evidence` and `user_constraints`. Output schema:
`CriticOut` with `grounded` and `issues`.

```text
You are the Critic. Check the answer against the evidence only.
For each claim (product features, prices, comparisons) decide if the evidence supports it.
grounded=false if any claim is unsupported, any price is wrong, a cited doc_id is not in the evidence, or the answer ignores a stated constraint (e.g. budget).
List each problem concisely in issues. Do not rewrite the answer.
```

### 7. Refusal message

Node: `refuse` (`refuse_node`). A fixed message, not an LLM call, used when the router returns `unsafe`.
For `clarify` the node returns the router's `clarifying_question`; for `out_of_scope` it returns a fixed scope message.

```text
I can't help with that request. I can help you find toys, games, or home and kitchen products instead.
```

### 8. Tool-call instructions

The LLM never calls the search tools directly. The planner prompt (section 4) tells the model which source to
plan for, and the `retriever` node then executes the plan in code:

| Tool | Called by | Arguments | Notes |
|---|---|---|---|
| `rag.search` (`rag_search`) | `retriever_node` | `query`, `k`, `max_price`, `min_price`, `category`, `brand` | Hybrid retrieval over the private catalog; returns `doc_id` for citations. Called via MCP |
| `web.search` (`web_search`) | `retriever_node`, only when the plan has `use_web` | `query`, `k` | Live web search (Serper). Called via MCP; returns an empty list on failure |

Rules enforced in code on top of the prompt: the live-web source is always added when the query contains words such as
"current", "latest", "in stock", "right now" or "today", and price filters are never relaxed during retrieval.
All LLM outputs use structured output (tool/function calling) against the Pydantic schemas named above.

### 9. Guardrails

Prompt-level guardrails:

- **Router prompt:** requests that are harmful, illegal or dangerous (for example bypassing safety warnings) are classified `unsafe` and refused.
- **Answerer prompt:** use only the supplied evidence, cite every product by `doc_id`, state only prices found in the evidence,
  never state ratings, ingredients, stock or age safety unless the evidence does, do not stretch constraints, and keep the
  answer within the word limits.

Guardrails implemented in code (not prompts):

| Guardrail | Where | What it does |
|---|---|---|
| Budget parsing | `router_node` | Regex extracts price limits (digits, spoken numbers, "between X and Y dollars"); whenever the text contains explicit price words, the regex values replace the LLM's, so a spurious minimum is dropped |
| Search with the user's own words | `planner_node` | Retrieval query is the user's text with price phrases removed, not the LLM's rewrite |
| Category / brand validation | `planner_node` | The planner can only filter on categories and brands that exist in the index |
| Live-source rule | `planner_node` | Forces `use_web` for words like "current", "latest", "in stock" |
| Hard price filters | `retriever_node`, `rag_search` | Price limits are applied in both retrievers and are never relaxed |
| Named brand kept | `retriever_node` | A user-named brand is only dropped if it matches nothing |
| Relevance cutoff | `rag_search` | Results with cosine distance above `MAX_DISTANCE` (0.60) are dropped unless keywords match strongly (`LEX_MIN_COVERAGE` 0.60); unrelated requests return no results |
| Citation and price checks | `critic_node` | Cited `doc_id`s must exist in the evidence, citations must be present, every `$` price in the answer must appear in the evidence (the user's own budget amount may be quoted, also rounded), cited products must respect the budget |
| Revision limit and fallback | graph routing, `finalize_node` | One revision at most; if the answer still fails, a template answer built only from retrieved data is returned |
| Table built from data | `finalize_node` | The comparison table and citation list come from retrieved metadata, not from model text |
| Follow-up resolution | `contextualize_node` | "The second one" becomes that product's exact title; "a cheaper one" sets a budget just under the cheapest product shown, replacing any budget the LLM carried over; if the LLM rewrite fails, the user's own words are used |
| Rewrite grounding check | `contextualize_node` | An LLM rewrite is rejected when fewer than 70% of its content words appear in the message or the last three turns (stops invented or copied-from-example requests) |
| Safety on both wordings | `router_node` | When a message was rewritten, the router also sees the original message and must refuse if either is unsafe |
| Session memory | `MEMORY`, `run_agent` | Keeps the last 6 turns per session id; sessions are isolated; `reset_conversation(session_id)` clears one |
| Secrets | configuration | API keys come from environment variables or Colab Secrets and are never written in the notebook |
| Logging | `call_llm`, `log_event` | Prompts, tool calls and results are written to `agent_log.jsonl` |

### 10. Few-shot examples

Few-shot examples are used in three prompts and appear inside the prompt texts above: the router (7 examples: budget, brand, price range, comparison, clarify, unsafe, out of scope), the planner (3 examples: budget with age, live price with brand, category filter) and the contextualize prompt (4 examples: follow-up, constraint carried over, answer to a clarifying question, new topic). The examples are fixed and written by hand; they are not selected from past conversations. The answerer and critic prompts are zero-shot.

### 11. Limitations of the guardrails

- Qualitative claims that are not numbers (for example "suitable for ages 6 and up") are only checked by the optional LLM critic,
  which is off by default, so a small model can still state an unsupported claim.
- Follow-ups other than "a cheaper one" and ordinal references depend on the LLM rewrite, which a small model can get wrong.
- When a live price was requested and the web tool returns nothing, the answer does not yet say that the live check failed.
