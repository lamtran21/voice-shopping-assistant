# Shopping Assistant — Domain Knowledge

## Product Catalog

The shopping assistant uses a private historical Amazon product catalog containing 7,276 products.

The catalog contains two primary product categories:

- Toys & Games
- Home & Kitchen

Product records may contain product names, descriptions, categories, subcategories, historical prices, image URLs, brand information, and unique document identifiers.

Brand metadata is incomplete. The absence of a brand field does not establish that a product has no brand.

## Historical Pricing

Prices in the private catalog are historical prices denominated in USD.

Catalog prices do not establish current retail prices, inventory, availability, discounts, or seller information.

Current prices and availability may be obtained through live web search when enabled and when relevant results are available.

## Product Evidence and Citations

Private catalog products are identified by unique document IDs.

Live web listings are identified by source URLs.

Retrieved product records and live search results provide the factual evidence for individual product recommendations.

Missing information should not be interpreted as confirmation of a product attribute.

## System Capabilities and Limitations

The assistant supports product discovery, recommendations, comparisons, budget filtering, category filtering, and conversational follow-up requests.

The assistant uses hybrid semantic and keyword retrieval over the private product catalog.

The assistant has access to two search tools:

- rag.search: searches the private product catalog.
- web.search: searches the live web for product information.

Neither tool provides the ability to purchase products, process payments, modify orders, issue refunds, or access customer accounts.

Live web search may return incomplete results or fail to establish current pricing and availability.