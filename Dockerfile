FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN --mount=type=secret,id=build_ca,target=/etc/ssl/certs/ca-certificates.crt pip install --no-cache-dir -r requirements.txt
COPY scripts/fetch_vad.py scripts/
RUN --mount=type=secret,id=build_ca,target=/etc/ssl/certs/ca-certificates.crt python scripts/fetch_vad.py
COPY vendor/Alicization/src/ vendor/Alicization/src/
COPY integrations/ integrations/
COPY packages/ packages/
COPY server/ server/
COPY clients/web/ clients/web/
RUN chmod -R a+rX packages integrations vendor server clients models
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "server"]
