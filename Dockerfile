FROM python:3.12-slim AS base
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt && python -m pip check

# Les tests utilisent des simulations. Aucun secret n'est nécessaire ici.
FROM base AS verification
COPY requirements-dev.txt ./
RUN python -m pip install --no-cache-dir -r requirements-dev.txt
COPY . .
USER 10001:10001
RUN python -m unittest discover -s tests -t .

# L'image du bot ne contient ni les tests ni leurs dépendances supplémentaires.
FROM base AS bot
COPY --from=verification /app/main.py /app/journal.py ./
COPY --from=verification /app/bot/ ./bot/
COPY --from=verification /app/jeu/ ./jeu/
COPY --from=verification /app/ia/ ./ia/
COPY --from=verification /app/assets/ ./assets/
ENV TRIVIUM_CLOUD=1
USER 10001:10001
CMD ["python", "main.py"]
