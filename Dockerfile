# Litmus validator / miner image. CPU only.
#   docker build -t litmus .                         (VPS)
#   docker build --build-arg WITH_LLM=0 -t litmus .  (plumbing-only image, no llama-cpp)
# Behind a TLS-intercepting proxy, pass its CA as an optional BuildKit secret:
#   docker build --secret id=ca,src=/path/to/ca.crt ...
FROM python:3.12-slim
ARG WITH_LLM=1
WORKDIR /app
RUN pip install --no-cache-dir uv==0.11.32
COPY pyproject.toml README.md ./
COPY litmus ./litmus
COPY data ./data
RUN --mount=type=secret,id=ca,required=false \
    if [ -f /run/secrets/ca ]; then export SSL_CERT_FILE=/run/secrets/ca UV_NATIVE_TLS=1 \
         REQUESTS_CA_BUNDLE=/run/secrets/ca; fi; \
    EXTRAS="chain"; \
    if [ "$WITH_LLM" = "1" ]; then \
      EXTRAS="chain,llm"; \
      # only llama-cpp-python comes from the CPU wheel index, pinned and without deps, so no
      # other package name can be resolved from that index (dependency confusion)
      uv pip install --system --no-cache --no-deps \
        --index-url https://abetlen.github.io/llama-cpp-python/whl/cpu llama-cpp-python==0.3.38; \
    fi; \
    uv pip install --system --no-cache ".[${EXTRAS}]"
RUN useradd --create-home --uid 10001 litmus && mkdir -p /data && chown litmus /data
USER litmus
ENV PYTHONUNBUFFERED=1
ENTRYPOINT ["python", "-m"]
