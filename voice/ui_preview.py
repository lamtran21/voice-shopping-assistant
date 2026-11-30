"""Catalog example and voice input preview for the Streamlit app."""

EXAMPLE_QUESTION = "Find me a science kit for kids under $30."

_PRODUCTS = (
    ("Scientific Explorer My First Science Experiment Kit", 13.37, "27dafe72be189138b44172546637336e"),
    ("Learning Resources Primary Science Deluxe Lab Set", 12.91, "98218fdaa910a1aaac79601fa7dc2329"),
    ("Klutz Grow Your Own Crystal Mini Worlds", 14.79, "aca947573a4eb994c8999dd726215a7f"),
)


def preview_agent(text: str, *, session_id: str) -> dict:
    if text != EXAMPLE_QUESTION:
        reply = "Voice input is ready. Connect the notebook agent to get recommendations for your own question."
        return {"text": reply, "spoken": reply, "status": "preview"}

    return {
        "text": (
            "I’d start with the **Scientific Explorer My First Science Experiment Kit**. "
            "It was listed at **$13.37** in the 2020 catalog. The lab set and crystal kit are two alternatives under $30."
        ),
        "spoken": (
            "Try the Scientific Explorer My First Science Experiment Kit at thirteen dollars and thirty-seven cents. "
            "The catalog lists two other options under thirty dollars."
        ),
        "status": "preview",
        "table": [
            {"Product": title, "Price": price, "Category": "Toys & Games", "Citation": doc_id}
            for title, price, doc_id in _PRODUCTS
        ],
        "citations": {"private": [product[2] for product in _PRODUCTS], "live": []},
        "trace": [{"node": "catalog_example", "summary": "Loaded 3 sample products from the 2020 catalog."}],
    }
