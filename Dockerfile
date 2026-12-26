FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV DATA_DIR=/app/storage
ENV SUPERADMIN_EMAIL=direzione@serrastudio.it
ENV APP_BASE_URL=https://cantina.187.126.30.207.sslip.io

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && python3 -c "import pathlib, streamlit; p = pathlib.Path(streamlit.__file__).parent / 'static' / 'index.html'; s = p.read_text(encoding='utf-8'); s = s.replace('<html lang=\"en\">', '<html lang=\"it\" translate=\"no\" class=\"notranslate\">').replace('<html>', '<html lang=\"it\" translate=\"no\" class=\"notranslate\">'); s = s.replace('<head>', '<head><meta name=\"google\" content=\"notranslate\"/>', 1); p.write_text(s, encoding='utf-8')"

COPY . .
RUN mkdir -p /app/storage && ln -sf /app/storage/images /app/static

EXPOSE 8501

CMD ["streamlit", "run", "cantina_app.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true", "--server.enableStaticServing=true"]
