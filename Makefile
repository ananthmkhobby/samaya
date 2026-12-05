COMPOSE=docker compose -f compose.yml -f compose.local.yml
up: ; $(COMPOSE) up -d --build
migrate: ; $(COMPOSE) run --rm api python manage.py migrate
test: ; cd backend && DJANGO_SETTINGS_MODULE=config.settings.test python -m pytest -q
lint: ; cd backend && ruff check .
audit: ; cd backend && pip-audit -r requirements.txt
