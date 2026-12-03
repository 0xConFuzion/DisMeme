# Project Map (`/vm/bionic`)

- **Venv:** `.venv/bin/python` / `.venv/bin/flask` (or system Python)
- **Entrypoint:** `run.py` (or `flask --app dismeme run --host=0.0.0.0 --port=5000`)
- **Config / Env:** `config.py` + `.env`
- **Database:** SQLite (`dismeme.db`), init via `flask db upgrade` or `db.create_all()`
- **Logs:** `/tmp/flask.log`

## Setup Instructions

1. Ensure Python 3.8+ is installed
2. Create required directories:
   ```bash
   mkdir -p /vm/bionic/dismeme/static/uploads
   mkdir -p /vm/bionic/instance
   ```
3. Set up environment variables in `.env`:
   ```
   SECRET_KEY=dev-secret-key-change-me
   DATABASE_URL=sqlite:///dismeme.db
   DISCORD_CLIENT_ID=dummy_client_id
   DISCORD_CLIENT_SECRET=dummy_client_secret
   DISCORD_REDIRECT_URI=http://127.0.0.1:5000/auth/discord/callback
   UPLOAD_FOLDER=/vm/bionic/dismeme/static/uploads
   MAX_CONTENT_LENGTH=15728640
   ALLOWED_EXTENSIONS=png,jpg,jpeg,gif,webp
   STORAGE_BACKEND=local
   ```

4. Install dependencies:
   ```bash
   pip install Flask Flask-SQLAlchemy Flask-Migrate python-dotenv requests
   ```

5. Initialize database:
   ```bash
   flask db upgrade  # or manually run schema.sql
   ```

6. Run the application:
   ```bash
   python run.py
   ```