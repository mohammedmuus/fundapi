# fundapi

Practice investment fund API built with Django and PostgreSQL.

## Setup

1. Create a virtual environment and install the developer requirements:
   Also install Gitleaks, used by the secret scanning hook: `winget install -e --id Gitleaks.Gitleaks`

   ```
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements-dev.txt
   pre-commit install
   ```

2. Copy `.env.example` to `.env` and fill in `SECRET_KEY`, `POSTGRES_PASSWORD` and `DATABASE_URL`.
3. Start PostgreSQL: `docker compose up -d`
4. Create the tables: `python manage.py migrate`
5. Run the server: `python manage.py runserver`

## Tests

```
python manage.py test
```
