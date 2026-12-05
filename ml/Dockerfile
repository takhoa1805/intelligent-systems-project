FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# PYTHONHASHSEED keeps gensim's single-worker training reproducible.
ENV PYTHONUNBUFFERED=1 \
    PYTHONHASHSEED=0 \
    GIT_PYTHON_REFRESH=quiet

ENTRYPOINT ["python", "-m", "signal_ml"]
CMD ["list"]
