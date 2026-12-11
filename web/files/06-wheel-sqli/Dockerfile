FROM python:3.12-slim

ARG FLAG=RCPISS{f0rtun3_pr3d1ct10n_2nd_0rd3r_sql1}

ENV PYTHONUNBUFFERED=1 \
    PORT=3002 \
    DB_PATH=/app/wheel.db

WORKDIR /app

RUN pip install --no-cache-dir flask==3.0.3

COPY . /app

RUN echo -n "${FLAG}" > /flag.txt && chmod 444 /flag.txt

EXPOSE 3002

CMD ["python", "app.py"]
