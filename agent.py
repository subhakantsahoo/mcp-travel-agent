import asyncio
import json
import os
from contextlib import asynccontextmanager
from datetime import date

import httpx
import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel
from langchain.agents import create_agent
from langchain_core.tools import StructuredTool
from langchain_mcp_adapters.client import MultiServerMCPClient

MODEL = os.getenv("MODEL", "groq:openai/gpt-oss-120b")
state = {}

# Price in USD per 1 million tokens (Groq list price for gpt-oss-120b).
# On the free tier you pay $0; this shows what the same usage would cost on a paid plan.
PRICE_IN_PER_M = float(os.getenv("PRICE_IN_PER_M", "0.15"))
PRICE_OUT_PER_M = float(os.getenv("PRICE_OUT_PER_M", "0.60"))

# Keep-alive: Render's free tier sleeps after 15 min without outside traffic.
# Render sets RENDER_EXTERNAL_URL automatically, so this only runs on Render
# (not locally). Set KEEP_ALIVE_MINUTES=0 to turn it off.
KEEP_ALIVE_URL = os.getenv("RENDER_EXTERNAL_URL")
KEEP_ALIVE_MINUTES = int(os.getenv("KEEP_ALIVE_MINUTES", "14"))


async def keep_alive():
    """Ping our own public /health URL every few minutes so Render sees traffic."""
    url = KEEP_ALIVE_URL.rstrip("/") + "/health"
    async with httpx.AsyncClient(timeout=30) as http:
        while True:
            await asyncio.sleep(KEEP_ALIVE_MINUTES * 60)
            try:
                r = await http.get(url)
                print(f"Keep-alive ping {url}: {r.status_code}")
            except Exception as e:
                print(f"Keep-alive ping failed: {e}")

# Groq free tier allows ~8,000 tokens per minute, and Kiwi's flight tool is big
# (47 parameters, ~15 full itineraries per search). We keep only what's useful.
MAX_FLIGHTS = 5
KEEP_ARGS = ["flyFrom", "flyTo", "departureDate", "departureDateFlexDays", "returnDate",
             "returnDateFlexDays", "adults", "children", "infants", "cabinClass",
             "currency", "max_sector_stopovers", "sort"]


def _leg(leg):
    if not leg:
        return None
    return {
        "depart": leg.get("departureTime"),
        "arrive": leg.get("arrivalTime"),
        "stops": leg.get("stops"),
        "route": "-".join(leg.get("route", [])),
        "flights": [f'{s.get("carrierName") or s.get("carrier")} {s.get("flightNumber")}'
                    for s in leg.get("segments", [])],
    }


def compact_flights(result):
    """Shrink Kiwi's big JSON to the top flights with only the useful fields."""
    text = result[0]["text"] if isinstance(result, list) and result else str(result)
    try:
        data = json.loads(text)
    except ValueError:
        return text[:3000]
    if data.get("error"):
        return json.dumps({"error": data["error"]})
    out = {"query": data.get("query"), "currency": data.get("currency"), "flights": []}
    for it in data.get("itineraries", [])[:MAX_FLIGHTS]:
        out["flights"].append({
            "price": it.get("priceFormatted"),
            "duration_min": (it.get("totalDurationSeconds") or 0) // 60,
            "outbound": _leg(it.get("outbound")),
            "return": _leg(it.get("inbound")),
            "book": it.get("bookingUrl"),
        })
    return json.dumps(out, separators=(",", ":"))


def slim_flight_tool(tool):
    """Same Kiwi tool, but with fewer parameters and a smaller result."""
    schema = tool.args_schema if isinstance(tool.args_schema, dict) else tool.args_schema.model_json_schema()
    small = {
        "type": "object",
        "properties": {k: v for k, v in schema["properties"].items() if k in KEEP_ARGS},
        "required": [k for k in schema.get("required", []) if k in KEEP_ARGS],
    }

    async def run(**kwargs):
        return compact_flights(await tool.ainvoke(kwargs))

    return StructuredTool.from_function(coroutine=run, name=tool.name,
                                        description=tool.description, args_schema=small)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. Connect to BOTH MCP servers and load their tools
    client = MultiServerMCPClient(
        {
            # Remote server: reached by URL
            "kiwi": {
                "transport": "http",
                "url": "https://mcp.kiwi.com",
            },
            # Local server: started as a process with npx
            "weather": {
                "transport": "stdio",
                "command": "npx",
                "args": ["-y", "@subhakantasahoo/weather-mcp"],
            },
        }
    )
    tools = await client.get_tools()

    # Drop Kiwi's feedback tool and slim down the flight tool
    tools = [
        slim_flight_tool(t) if t.name == "search-flight" else t
        for t in tools
        if t.name != "feedback-to-devs"
    ]
    print("Loaded MCP tools:", [t.name for t in tools])

    # 2. Build the agent: Groq LLM + tools from both servers
    state["agent"] = create_agent(
        MODEL,
        tools,
        system_prompt=(
            f"You are a travel assistant. Today is {date.today()}. "
            "Use the flight tool for flights and the weather tool for weather. "
            "Flight search rules: use 3-letter IATA airport codes for flyFrom and flyTo "
            "(e.g. Bhubaneswar=BBI, Mumbai=BOM, Delhi=DEL, Bengaluru=BLR), "
            "dates as dd/mm/yyyy, currency INR unless the user asks otherwise. "
            "Only pass parameters the user asked for; do not add filters, flex days, "
            "airlines, stopovers or sort unless requested. "
            "Check every result's route ends at the requested destination; "
            "never show a result whose route does not. "
            "Only state facts that come from the tools. No fun facts, no trivia. "
            "Be short and clear. Format:\n"
            "## ✈️ Flights: <FROM> → <TO>, <date>\n"
            "A table with columns: Airline & flight | Route | Depart → Arrive | Duration | Stops | Price | Book\n"
            "Route is the route field from the tool, e.g. BBI-HYD-BOM.\n"
            "The Book column is a markdown link [Book](url). "
            "Show at most 3 options, cheapest first, then one line saying which is cheapest and which is fastest.\n"
            "## 🌤️ Weather: <city>\n"
            "One line: temperature, feels like, condition, humidity, wind.\n"
            "Skip any section the user didn't ask about."
        ),
    )

    # 3. Start the keep-alive pinger (only on Render)
    pinger = None
    if KEEP_ALIVE_URL and KEEP_ALIVE_MINUTES > 0:
        pinger = asyncio.create_task(keep_alive())
        print(f"Keep-alive on: pinging {KEEP_ALIVE_URL}/health every {KEEP_ALIVE_MINUTES} min")

    yield

    if pinger:
        pinger.cancel()


app = FastAPI(title="Travel Agent", lifespan=lifespan)


class Ask(BaseModel):
    question: str


@app.get("/", include_in_schema=False)
async def chat_page():
    # Simple chat UI that calls /ask and renders the markdown answer
    return FileResponse(os.path.join(os.path.dirname(__file__), "chat.html"))


@app.get("/health")
async def health():
    # Cheap check for Render and the keep-alive ping: no LLM call, no tokens used
    return {"status": "ok", "agent_ready": "agent" in state}


@app.post("/ask")
async def ask(body: Ask):
    # 3. Send the question to the agent; it calls Kiwi when needed
    result = await state["agent"].ainvoke(
        {"messages": [{"role": "user", "content": body.question}]}
    )

    # 4. Add up token usage from every LLM call in this run
    #    (one question can take several calls: think -> tool -> think -> answer)
    input_tokens = output_tokens = llm_calls = 0
    tool_calls = []
    for msg in result["messages"]:
        usage = getattr(msg, "usage_metadata", None)
        if usage:
            llm_calls += 1
            input_tokens += usage.get("input_tokens", 0)
            output_tokens += usage.get("output_tokens", 0)
        # Record which tool the LLM called and with what inputs,
        # so a wrong search (e.g. wrong airport) is easy to spot
        for call in getattr(msg, "tool_calls", None) or []:
            tool_calls.append({"name": call["name"], "args": call["args"]})
            print("Tool call:", call["name"], json.dumps(call["args"]))

    cost = (input_tokens * PRICE_IN_PER_M + output_tokens * PRICE_OUT_PER_M) / 1_000_000

    return {
        "answer": result["messages"][-1].content,
        "usage": {
            "model": MODEL,
            "llm_calls": llm_calls,
            "tool_calls": tool_calls,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
            "estimated_cost_usd": round(cost, 6),
        },
    }


if __name__ == "__main__":
    # Render (and most hosts) tell the app which port to use via $PORT
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")))