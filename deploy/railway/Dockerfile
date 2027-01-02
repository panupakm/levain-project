FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY . ./
# The book, the photos and the app's own copies live on the Railway volume at /data.
# start_online.py runs the app with --lan, which listens on Railway's private network.
# Never add a public domain or TCP proxy.
CMD ["python", "start_online.py"]
