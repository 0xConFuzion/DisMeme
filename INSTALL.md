# DisMeme Installation Guide

## Prerequisites
- Python 3.8 or higher
- pip package manager

## Setup Steps

### 1. Create Required Directories
```bash
mkdir -p /vm/bionic/dismeme/static/uploads
mkdir -p /vm/bionic/instance
```

### 2. Set up Environment Variables
Create a `.env` file with:
```bash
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

### 3. Install Dependencies
```bash
pip install Flask Flask-SQLAlchemy Flask-Migrate python-dotenv requests
```

### 4. Initialize Database
The database schema is defined in `dismeme/schema.sql`. You can initialize it manually:
```python
import sqlite3
import os

# Connect to database
conn = sqlite3.connect('/vm/bionic/instance/database.sqlite')
with open('/vm/bionic/dismeme/schema.sql', 'r') as f:
    conn.executescript(f.read())
conn.close()
```

### 5. Run Application
```bash
python run_flask.py
```

## Expected Output
When running successfully, you should see:
- "DisMeme Flask application is running!"
- The app will be accessible at http://0.0.0.0:5000

## Troubleshooting
If you encounter import errors:
1. Make sure Python path includes `/vm/bionic`
2. Ensure all required modules are installed
3. Check that directory structures exist as expected