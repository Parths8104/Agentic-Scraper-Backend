FROM python:3.12-slim
WORKDIR /app
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/browsers
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && playwright install --with-deps chromium && useradd -m worker
COPY main.py agent.py browser_tools.py ./
USER worker
CMD ["uvicorn","main:app","--host","0.0.0.0","--port","8000"]
