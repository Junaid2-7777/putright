ARG PYTHON=3.12
FROM python:${PYTHON}-slim
ARG REQUIREMENT
ARG CUTOFF
RUN pip install --no-cache-dir --disable-pip-version-check uv==0.13.0
# Install the release with the dependencies people had that day, not today's.
RUN uv pip install --system --no-cache --exclude-newer "$CUTOFF" $REQUIREMENT
COPY probe.py inside.py stub.py /lab/
ENV HOME=/tmp PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /tmp
ENTRYPOINT ["python", "-X", "utf8", "/lab/inside.py"]
