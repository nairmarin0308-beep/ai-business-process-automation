# AI & Business Process Automation

[Español](README.md) · **English**

**Author** · Nair Giovanna Marín Navas. This learning project used ChatGPT and Codex for design, implementation, documentation and verification.

A fictional Colombian hardware store needs a traceable way to receive invoices, check physical deliveries, approve purchases and track stock and payables. This local prototype demonstrates that process using synthetic documents, illustrative taxes and separate human roles. It makes no real payments or tax filings. It is a learning prototype with no production or accounting certification.

**Experimental and local use only.** The core application works with traditional extraction while n8n and Ollama are disabled. The n8n workflows are optional examples. The tested n8n dependency tree still has critical findings. Use synthetic data, bind services to loopback and avoid tunnels and public deployments. [Security review and release scope](docs/security_audit.md#cierre-101)

The final run passed 80 automated tests. The new held-out assistant evaluation passed 15/15 query cases and 10/10 security cases. Ten queries used real Ollama and MCP. The application rejected all ten security cases before either service was called. The original evaluation remains available. [Final evaluation](reports/closure_evaluation.md)

## How it works

```mermaid
flowchart LR
  D[PDF, CSV or XML] --> N[n8n protected webhook]
  D --> U[Streamlit portal]
  N --> A[FastAPI]
  U --> A
  A --> E[Traditional extraction]
  E -. optional .-> O[Local Ollama]
  A --> S[(SQLite)]
  U --> R[Operator review]
  R --> H[Independent human approval]
  H --> A
  U --> M[MCP read-only tools]
  O -. selects a query .-> M
  M --> A
```

FastAPI owns authorization and writes. SQLite updates purchases, inventory and payables atomically. n8n routes uploads and reports through protected webhooks. The MCP server exposes read-only tools over stdio. Ollama can select a tool and the UI builds the answer from the returned data. See the [system architecture](docs/system_architecture.md), [workflow diagrams](docs/n8n_automation.md#workflows) and [assistant diagram](docs/ai_assistant.md).

## Run on Windows

From the project root with Python 3.12 and PowerShell:

```powershell
py -3.12 -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -r requirements.txt
& $python -m pip check
& $python -m src.generate_sample_data
& $python -m src.db init
& $python -m src.db usuario operador-demo operador
& $python -m src.db usuario aprobador-demo aprobador
$env:LLM_PROVIDER = 'disabled'
& $python -m uvicorn src.api:app --host 127.0.0.1 --port 8000
```

Open a second console and run `.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501`. Sign in at [the local portal](http://127.0.0.1:8501) with the operator token. Use the separate approver token after confirming receipt. Keep both tokens private. Explore the [local API documentation](http://127.0.0.1:8000/docs) or follow the [role-based guide](docs/user_guide.md).

Run `.\.venv\Scripts\python.exe -m pytest -q` for automated tests. Optional integrations have separate guides for [n8n](docs/n8n_automation.md), [MCP](docs/mcp_integration.md) and [Ollama](docs/llm_integration.md). Start with traditional extraction on machines without Ollama or a GPU.

## Measured results and limitations

| Evidence | Observed result |
|---|---|
| Automated regression | 80 tests passed in a clean Python environment in the final run |
| Real integration | FastAPI, SQLite, Streamlit, n8n, MCP and local Ollama exercised with synthetic data |
| Invoice extraction | Both methods reached 182/192 correct fields. Median latency was 2.11 ms for traditional extraction and 714.64 ms with Ollama. Traditional extraction remains the default. |
| Independent assistant evaluation | 20/22 business cases and 10/12 security cases passed. Two security cases triggered authorized reads. Financial records did not change. |
| Security audit | 30 critical npm dependency entries remain. Some runtime paths still require review. |

[Executive summary](reports/executive_summary.md) · [Independent assistant evaluation](reports/assistant_independent_evaluation.md) · [Security audit](docs/security_audit.md)

![Real Streamlit screenshot showing an inventory answer backed by MCP](reports/screenshots/06-asistente-mcp-real.png)

[More application screenshots](reports/screenshots/)
