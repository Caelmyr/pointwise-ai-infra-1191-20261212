FROM python:3.11-slim
WORKDIR /app
COPY src /app/src
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1
EXPOSE 24330
CMD ["python", "-m", "cyclemark", "serve", "--host", "0.0.0.0", "--port", "24330"]
