import os
from contextlib import asynccontextmanager
from datetime import date

import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel
from langchain.agents import create_agent
from langchain_mcp_adapters.client import MultiServerMCPClient

MODEL = os.getenv("MODEL", "groq:openai/gpt-oss-120b")
state = {}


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
    print("Loaded MCP tools:", [t.name for t in tools])

    # 2. Build the agent: Groq LLM + tools from both servers
    state["agent"] = create_agent(
        MODEL,
        tools,
        system_prompt=(
            f"You are a travel assistant. Today is {date.today()}. "
            "For flight questions, use the flight search tool and give prices, "
            "times, airline and the booking link. "
            "For weather questions, use the weather tool."
        ),
    )
    yield


app = FastAPI(title="Travel Agent", lifespan=lifespan)


class Ask(BaseModel):
    question: str


@app.post("/ask")
async def ask(body: Ask):
    # 3. Send the question to the agent; it calls Kiwi when needed
    result = await state["agent"].ainvoke(
        {"messages": [{"role": "user", "content": body.question}]}
    )
    return {"answer": result["messages"][-1].content}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)