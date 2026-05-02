FROM python:3.12-slim

# Install bash (slim images omit it)
RUN apt-get update && apt-get install -y --no-install-recommends bash && rm -rf /var/lib/apt/lists/*

# Run as non-root
USER nobody

WORKDIR /tmp
