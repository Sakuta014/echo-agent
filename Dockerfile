FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY scripts/fetch_vad.py scripts/
RUN python scripts/fetch_vad.py
COPY vendor/Alicization/src/ vendor/Alicization/src/
COPY integrations/ integrations/
COPY packages/ packages/
COPY server/ server/
COPY clients/web/ clients/web/
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "server"]
