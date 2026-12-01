# Serves code/app.py, which wraps the compiled LangGraph.
# Verified against Python 3.12; the suites also pass on 3.14, so the floor is not tight.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Dependencies first so edits to code/ or data/ do not invalidate the install layer.
# Installs the lockfile, not the range spec: ranges let a rebuild pick up a new
# langchain minor, which requirements.txt's own comment warns breaks graph.py.
COPY requirements.txt requirements.lock.txt ./
RUN pip install --no-cache-dir -r requirements.lock.txt

# Only what the service actually reads at runtime. The notebook, docs/, output/ and
# the demo video are deliberately left out of the image.
COPY code/ ./code/
COPY data/ ./data/

# Run unprivileged. Nothing in the service writes to disk.
RUN useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request,os,sys; \
sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/health',timeout=4).status==200 else 1)"

# --app-dir puts code/ on sys.path so the module's sibling imports resolve the same
# way they do for the eval runners. PORT is supplied by the host.
CMD ["sh", "-c", "uvicorn app:app --app-dir code --host 0.0.0.0 --port ${PORT:-8000}"]
