"""Run the ProofAgent-integrated pipeline notebook headlessly and serve it to Streamlit.

Executes the code cells of "Agentic RAG + LangGraph/PipelineNotebook_cleaned.ipynb" in
order (the notebook stays the single source of the agent), then keeps the agent bridge
at http://127.0.0.1:8765/ask running until Ctrl+C. Use instead of keeping Jupyter open:

    .venv/bin/python run_agent_server.py
"""

import json
import os
import re
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NOTEBOOK = ROOT / "Agentic RAG + LangGraph" / "PipelineNotebook_cleaned.ipynb"
MAGIC = re.compile(r"^(\s*)[!%].*$", re.M)   # shell / magic lines; Colab and Ollama setup only


def main() -> None:
    os.chdir(ROOT)
    namespace = {"__name__": "__notebook__"}
    cells = [c for c in json.loads(NOTEBOOK.read_text())["cells"] if c["cell_type"] == "code"]
    for number, cell in enumerate(cells, 1):
        source = MAGIC.sub(r"\1pass", "".join(cell["source"]))
        print(f"--- running code cell {number}/{len(cells)}", flush=True)
        exec(compile(source, f"{NOTEBOOK.name}[cell {number}]", "exec"), namespace)

    if namespace.get("voice_server") is None:
        sys.exit("The notebook did not start the agent bridge.")
    print("Ready: agent bridge at http://127.0.0.1:8765/ask (Ctrl+C to stop)", flush=True)
    try:
        threading.Event().wait()   # not signal.pause(): it returns on any handled signal (SIGCHLD)
    except KeyboardInterrupt:
        pass
    finally:
        namespace["voice_server"].shutdown()
        if namespace.get("MCP"):
            namespace["MCP"].close()


if __name__ == "__main__":
    main()
