FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .
RUN useradd --create-home agent
USER agent
EXPOSE 8000
ENTRYPOINT ["refund-agent"]
CMD ["serve"]
