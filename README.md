# MCP Travel Agent

**🌐 Live demo: [mcp-travel-agent-8cvb.onrender.com](https://mcp-travel-agent-8cvb.onrender.com/)**

> Hosted on Render's free tier. If the first question takes about a minute, the service is waking up.

An AI agent that answers flight and weather questions with **live data**, by calling two MCP servers:

- **Kiwi.com flight search**, a remote MCP server reached by URL
- **[@subhakantasahoo/weather-mcp](https://www.npmjs.com/package/@subhakantasahoo/weather-mcp)**, a local MCP server started with `npx`

It's built with **LangChain/LangGraph** and a free **Groq** LLM, served through **FastAPI** with a small chat UI, and runs in **Docker**.

```
You (chat page / Postman / curl)
   │  "Cheapest flight BBI to DEL next Friday, and weather in Delhi?"
   ▼
FastAPI  POST /ask
   │
   ▼
LangGraph agent (Groq · openai/gpt-oss-120b)
   │  decides which tools to call
   ├──► Kiwi.com MCP   (HTTP, remote)    → live flight prices
   └──► Weather MCP    (stdio, local)    → live weather
   ▼
Answer + token usage + estimated cost
```

## Features

- **Live flights:** cheapest and fastest options, with route, stops, price in INR, and booking links
- **Live weather** for any city
- **Chat UI** at `/`, which renders tables and links and shows token usage, cost and the exact tool calls for each answer
- **Token usage and estimated USD cost** returned with every answer
- **Fits the free Groq tier:** Kiwi's large tool schema and results are trimmed to stay under the 8k tokens-per-minute limit
- **Keep-alive** so the Render free instance doesn't sleep

## Tech stack

| Part | Tool |
|---|---|
| API and UI | FastAPI + Uvicorn, plain HTML/JS chat page |
| Agent | LangChain `create_agent` (runs on LangGraph) |
| MCP client | `langchain-mcp-adapters` (`MultiServerMCPClient`) |
| LLM | Groq, free tier |
| Runtime | Docker / Docker Compose |
| Hosting | Render (free web service) |

## Two ways to connect an MCP server

This project uses both MCP transports:

```python
MultiServerMCPClient({
    # Remote server: connect by URL
    "kiwi": {"transport": "http", "url": "https://mcp.kiwi.com"},

    # Local server: start it as a process
    "weather": {
        "transport": "stdio",
        "command": "npx",
        "args": ["-y", "@subhakantasahoo/weather-mcp"],
    },
})
```

| | stdio (local) | HTTP (remote) |
|---|---|---|
| Server runs | on your machine, as a child process | on someone else's server |
| You provide | `command` + `args` | `url` |
| Secrets go in | `env` | `headers` |

## Run it locally

### Prerequisites
- [Docker Desktop](https://www.docker.com/products/docker-desktop/)
- A free Groq API key from [console.groq.com/keys](https://console.groq.com/keys)

You don't need Python or Node on your machine, because both run inside the container.

### 1. Clone the repo and add your key
```bash
git clone https://github.com/subhakantsahoo/mcp-travel-agent.git
cd mcp-travel-agent
cp .env.example .env      # Windows PowerShell: copy .env.example .env
```
Open `.env` and set `GROQ_API_KEY`.

### 2. Start it
```bash
docker compose up --build
```
When the logs show `Loaded MCP tools: [...]` listing the flight and weather tools, the agent is ready.

### 3. Ask it something

**Chat page:** open [http://localhost:8010/](http://localhost:8010/).

**API docs:** open [http://localhost:8010/docs](http://localhost:8010/docs), choose `POST /ask` and click **Try it out**.

**Postman:** send `POST http://localhost:8010/ask` with this raw JSON body:
```json
{ "question": "Cheapest flight from Bhubaneswar to Mumbai on 19 December, and weather in Mumbai" }
```

**curl:**
```bash
curl -X POST http://localhost:8010/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "Weather in Bhubaneswar right now?"}'
```

> Use city names (e.g. "Mumbai") or correct IATA codes (Mumbai is `BOM`). A wrong code like `MUB` is a real airport (Maun, Botswana), and the agent will search for it.

## API

| Method | Path | What it does |
|---|---|---|
| `GET` | `/` | Chat UI |
| `POST` | `/ask` | Ask a question. Body: `{"question": "..."}` |
| `GET` | `/health` | Status check, with no LLM call: `{"status":"ok","agent_ready":true}` |
| `GET` | `/docs` | Interactive API docs (Swagger) |

**Example `/ask` response:**
```json
{
  "answer": "## ✈️ Flights: BBI → BOM, 19/12/2026\n| Airline & flight | Route | ... |",
  "usage": {
    "model": "groq:openai/gpt-oss-120b",
    "llm_calls": 3,
    "tool_calls": [
      { "name": "search-flight", "args": { "flyFrom": "BBI", "flyTo": "BOM", "departureDate": "19/12/2026", "currency": "INR" } },
      { "name": "getweatherdatabycityname", "args": { "city": "Mumbai" } }
    ],
    "input_tokens": 5289,
    "output_tokens": 1116,
    "total_tokens": 6405,
    "estimated_cost_usd": 0.001463
  }
}
```
`estimated_cost_usd` is what the usage would cost at Groq's paid list price. On the free tier you pay nothing.

## Deploy on Render (free)

1. Push this repo to GitHub.
2. On [render.com](https://render.com), choose **New → Web Service** and pick the repo. Render detects the `Dockerfile`.
3. Choose the **Free** instance type and the region closest to your users.
4. Add the environment variable `GROQ_API_KEY`.
5. Under **Advanced**, set **Health Check Path** to `/health`.
6. Deploy. Every `git push` to `main` then redeploys automatically.

Render sets `PORT` and `RENDER_EXTERNAL_URL` itself, and the app reads both.

**Keep-alive:** Render's free tier sleeps after 15 minutes without outside traffic. On Render, the app pings its own public `/health` URL every 14 minutes to stay awake. That uses about 744 of the 750 free instance hours per month, which are shared across your workspace. Set `KEEP_ALIVE_MINUTES=0` to turn it off and let the service sleep.

## Configuration

| Variable | Required | Default | Description |
|---|---|---|---|
| `GROQ_API_KEY` | yes | none | Groq API key, read automatically by `langchain-groq` |
| `MODEL` | no | `groq:openai/gpt-oss-120b` | The LLM to use, in `provider:model` format (e.g. `groq:openai/gpt-oss-20b`, `groq:qwen/qwen3.8-27b`) |
| `KEEP_ALIVE_MINUTES` | no | `14` | Interval of the self-ping on Render. `0` turns it off |
| `PRICE_IN_PER_M` | no | `0.15` | USD per 1M input tokens, used for the cost estimate |
| `PRICE_OUT_PER_M` | no | `0.60` | USD per 1M output tokens, used for the cost estimate |

Locally, the agent runs on port **8010** on your machine (port 8000 inside the container). To use another port, change the left side of `"8010:8000"` in `docker-compose.yml`.

## Project structure

```
.
├── agent.py             # MCP client, agent, FastAPI app, keep-alive
├── chat.html            # chat UI served at /
├── requirements.txt     # Python dependencies
├── Dockerfile           # Python 3.12 + Node.js (for npx)
├── docker-compose.yml   # one-command local run
├── .env.example         # template for your .env
└── .gitignore
```

## How it works

1. **Startup:** the app connects to both MCP servers and loads their tools. Kiwi's flight tool is wrapped to accept fewer parameters and to return only the top 5 flights with the useful fields.
2. **Agent:** `create_agent` combines the Groq LLM, the tools, and a system prompt that sets the rules (today's date, IATA codes, INR, answer format, and facts from tools only).
3. **Request:** `POST /ask` runs the agent loop (think, call tools, answer) and returns the answer together with token usage, cost and the tool calls.

## Notes

- The free Groq tier allows about 8,000 tokens per minute per model. A flight and weather question uses about 5–6k, so wait about a minute between questions if you hit the limit.
- Flight results come from Kiwi.com, and their booking links open on Kiwi.com. Prices can include Kiwi's fees, so check the airline's own site before booking.
- Never commit `.env`. It's already listed in `.gitignore`.
