FROM python:3.12-slim
# Node.js + npm so the agent can start the weather MCP with npx
RUN apt-get update && apt-get install -y --no-install-recommends nodejs npm \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
# Print logs immediately (so Render's log view shows them right away)
ENV PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY agent.py chat.html ./
EXPOSE 8000
CMD ["python", "agent.py"]