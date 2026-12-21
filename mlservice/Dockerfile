FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN groupadd --system app && useradd --system --gid app --no-create-home app

COPY mlservice/requirements.txt mlservice/requirements.txt
RUN pip install --upgrade pip setuptools && pip install -r mlservice/requirements.txt

# Only the code the service needs: the shared feature rules and the app itself.
COPY ml/__init__.py ml/features.py ml/
COPY mlservice/__init__.py mlservice/app.py mlservice/

USER app

EXPOSE 8100

HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8100/health', timeout=2)"]

CMD ["uvicorn", "mlservice.app:app_from_environment", "--factory", "--host", "0.0.0.0", "--port", "8100", "--no-server-header"]
