# MCP Travel Agent

An AI agent that answers flight and weather questions with **live data**, by calling two MCP servers:

- **Kiwi.com flight search**, a remote MCP server reached by URL
- **[@subhakantasahoo/weather-mcp](https://www.npmjs.com/package/@subhakantasahoo/weather-mcp)**, a local MCP server started with `npx`

It's built with **LangChain/LangGraph** and a free **Groq** LLM, served through **FastAPI**, and runs in **Docker**.

```
You (browser / Postman / curl)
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
Final answer
```

## Tech stack

| Part | Tool |
|---|---|
| API | FastAPI + Uvicorn |
| Agent | LangChain `create_agent` (runs on LangGraph) |
| MCP client | `langchain-mcp-adapters` (`MultiServerMCPClient`) |
| LLM | Groq, free tier |
| Runtime | Docker / Docker Compose |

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

## Getting started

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

### 2. Run it
```bash
docker compose up --build
```
When the logs show `Loaded MCP tools: [...]` listing the flight and weather tools, the agent is ready.

### 3. Ask it something

**Browser:** open [http://localhost:8010/docs](http://localhost:8010/docs), choose `POST /ask` and click **Try it out**.

**Postman:** send `POST http://localhost:8010/ask` with this raw JSON body:
```json
{ "question": "Cheapest flight from BBI to DEL next Friday, and what's the weather in Delhi?" }
```

**curl:**
```bash
curl -X POST http://localhost:8010/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "Weather in Bhubaneswar right now?"}'
```

**Response:**
```json
{ "answer": "..." }
```

## Useful commands

```bash
docker compose up -d --build   # run in the background
docker compose logs -f         # follow the logs
docker compose down            # stop the agent
```

## Configuration

> The agent runs on port **8010** on your machine (port 8000 inside the container). To use another port, change the left side of `"8010:8000"` in `docker-compose.yml`.

| Variable | Required | Default | Description |
|---|---|---|---|
| `GROQ_API_KEY` | yes | none | Groq API key, read automatically by `langchain-groq` |
| `MODEL` | no | `groq:openai/gpt-oss-120b` | The LLM to use, in `provider:model` format (e.g. `groq:openai/gpt-oss-20b`, `groq:qwen/qwen3.8-27b`) |

## Project structure

```
.
├── agent.py             # MCP client + agent + FastAPI app
├── requirements.txt     # Python dependencies
├── Dockerfile           # Python 3.12 + Node.js (for npx)
├── docker-compose.yml   # one-command run
├── .env.example         # template for your .env
└── .gitignore
```

## How it works

1. **Startup:** the app connects to both MCP servers and loads their tools.
2. **Agent:** `create_agent` combines the Groq LLM, those tools, and a system prompt that includes today's date.
3. **Request:** `POST /ask` sends your question to the agent, which calls tools as needed and returns the final message.

## Notes

- The free Groq tier has rate limits, which reset over time. Check your limits in the Groq console.
- Flight results come from Kiwi.com, and their booking links open on Kiwi.com.
- Never commit `.env`. It's already listed in `.gitignore`.
