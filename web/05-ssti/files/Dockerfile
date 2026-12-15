FROM python:3.12-slim

ARG FLAG=RCPISS{sst1_t0_rce_1nj3ct10n}

WORKDIR /app
RUN pip install --no-cache-dir flask==3.0.3

COPY . /app
RUN echo -n "${FLAG}" > /flag.txt && chmod 444 /flag.txt

ENV PORT=8080 \
    PYTHONUNBUFFERED=1

EXPOSE 8080
CMD ["python", "app.py"]