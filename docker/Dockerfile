ARG PYTHON=3.12
FROM python:${PYTHON}-slim
ARG REQUIREMENT
ARG CUTOFF
RUN pip install --no-cache-dir --disable-pip-version-check uv==0.13.0
# Install the release with the dependencies people had that day, not today's.
RUN uv pip install --system --no-cache --exclude-newer "$CUTOFF" $REQUIREMENT
# Token counting downloads its tables on first use, which a sealed container cannot do. Fetch them while building.
ENV TIKTOKEN_CACHE_DIR=/opt/tiktoken
RUN python -c "import tiktoken; [tiktoken.get_encoding(n) for n in ('gpt2', 'cl100k_base', 'o200k_base')]" && chmod -R a+rX /opt/tiktoken || true
COPY probe.py inside.py stub.py /lab/
ENV HOME=/tmp PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /tmp
ENTRYPOINT ["python", "-X", "utf8", "/lab/inside.py"]
