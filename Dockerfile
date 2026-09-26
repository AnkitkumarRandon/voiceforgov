FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
COPY requirements-ai.txt .
RUN pip install --no-cache-dir -r requirements.txt -r requirements-ai.txt
COPY app app
COPY web web
ENV DB_PATH=/data/aajeevika.db
VOLUME /data
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
