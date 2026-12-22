# AgriSense for any Docker host (Render free plan: see render.yaml; Hugging Face Spaces needs a paid plan).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=7860
# Keep memory under 512 MB (free hosts): one math thread, give freed memory back to the system
ENV MALLOC_ARENA_MAX=2 MALLOC_TRIM_THRESHOLD_=65536 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ARROW_DEFAULT_MEMORY_POOL=system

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
