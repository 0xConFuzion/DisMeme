# DisMeme Flask Application

## Overview
DisMeme is a Flask-based web application for managing meme content with Discord authentication, user profiles, and admin functionality.

## Project Structure
```
/vm/bionic/
├── dismeme/              # Main application package
│   ├── __init__.py       # App creation and configuration
│   ├── auth.py           # Authentication routes
│   ├── blog.py           # Blog/post routes
│   ├── admin.py          # Admin functionality
│   ├── profile.py        # User profile routes
│   ├── db.py             # Database initialization
│   ├── models.py         # Database models
│   ├── config.py         # Configuration settings
│   └── schema.sql        # Database schema
├── instance/             # Instance folder for config and database
├── .env                  # Environment variables
├── run.py                # Application entrypoint
└── AGENTS.md             # Project setup instructions
```

## Setup Instructions

### Prerequisites
- Python 3.8 or higher
- pip package manager

### Installation Steps
1. Create required directories:
   ```bash
   mkdir -p /vm/bionic/dismeme/static/uploads
   mkdir -p /vm/bionic/instance
   ```

2. Install dependencies:
   ```bash
   pip install Flask Flask-SQLAlchemy Flask-Migrate python-dotenv requests
   ```

3. Configure environment variables in `.env`:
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

4. Initialize database:
   ```bash
   # Run schema.sql manually or use Flask-Migrate
   ```

5. Start the application:
   ```bash
   python run_flask.py
   ```

## Discord OAuth Setup

To enable Discord authentication, you'll need to:

1. Create a Discord application at https://discord.com/developers/applications
2. Set the redirect URI to: `http://127.0.0.1:5000/auth/discord/callback`
3. Replace the dummy credentials in `.env` with your actual Discord Client ID and Secret

## GitHub MCP Integration

This project supports integration with GitHub through MCP capabilities:
- Repository management
- Issue tracking
- Pull request handling
- CI/CD workflow automation

The GitHub MCP can be used for automating project maintenance tasks, code reviews, and deployment processes.

## Running the Application

The application will be available at http://0.0.0.0:5000

## Troubleshooting

### Common Issues
- **Import Errors**: Make sure Python path includes `/vm/bionic`
- **Missing Directories**: Ensure `uploads` and `instance` directories exist
- **Missing Dependencies**: Install required packages with pip

### Testing
You can test if the server is running by accessing:
```bash
curl -i http://127.0.0.1:5000
```

## Development Notes

This project uses a standard Flask structure with:
- Blueprints for modular routing
- SQLite database (with support for other backends)
- Environment-based configuration
- Discord OAuth integration
- File upload functionality

The `AGENTS.md` file contains detailed project setup information.