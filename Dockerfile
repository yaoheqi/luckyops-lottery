FROM node:22-alpine AS frontend

WORKDIR /build
COPY app/static/admin.js app/static/campaign.js ./
RUN npx --yes terser@5.43.1 admin.js --compress --mangle toplevel --output admin.js \
    && npx --yes terser@5.43.1 campaign.js --compress --mangle toplevel --output campaign.js

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY --from=frontend /build/admin.js ./app/static/admin.js
COPY --from=frontend /build/campaign.js ./app/static/campaign.js

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
