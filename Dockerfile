# AgriSense on Hugging Face Spaces (Docker SDK). Also works on any Docker host.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=7860

# Spaces run the container as user 1000
RUN useradd -m -u 1000 user
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt "scikit-learn==1.9.1"
# ^ the saved models in models/ were made with scikit-learn 1.9.1; another version retrains them on every start

COPY --chown=user . .
USER user

# Build the Parquet data lake now so the first start is fast
RUN python pipeline/01_ingest_to_lake.py

EXPOSE 7860
# No USB sensor in the cloud: the simulator feeds the Live tab
CMD ["sh", "-c", "python server/app.py --sim --host 0.0.0.0 --http ${PORT} --no-browser"]
