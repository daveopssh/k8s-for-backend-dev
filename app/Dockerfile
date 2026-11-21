FROM python:3.12-alpine
WORKDIR /app
COPY server.py .
ARG APP_VERSION=1.0
ENV APP_VERSION=${APP_VERSION} PORT=8080
EXPOSE 8080
CMD ["python", "-u", "server.py"]
