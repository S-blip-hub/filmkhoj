FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY scripts/get_model.py scripts/get_model.py
RUN python scripts/get_model.py
COPY . .
RUN useradd --create-home app && mkdir -p /data && chown app /data
USER app
ENV FILMKHOJ_DB=/data/filmkhoj.db
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/health')"
CMD ["uvicorn", "filmkhoj.api:app", "--host", "0.0.0.0", "--port", "8000"]
