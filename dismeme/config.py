"""
Configuration settings for DisMeme.

Environment Variables:
- SECRET_KEY: Secret key for Flask sessions (required)
- DATABASE_URL: Database URL (default: SQLite instance/database.sqlite)
- STORAGE_BACKEND: Storage backend type ('local', 's3', 'remote')
- UPLOAD_FOLDER: Local upload folder path (for local storage)
- MAX_CONTENT_LENGTH: Max file upload size in bytes (default: 15 MB)
- ALLOWED_EXTENSIONS: Allowed image extensions (default: png, jpg, jpeg, gif, webp)
  
- DISCORD_CLIENT_ID: Discord OAuth2 client ID
- DISCORD_CLIENT_SECRET: Discord OAuth2 client secret
- DISCORD_REDIRECT_URI: Discord OAuth callback URL (e.g., http://localhost:5000/auth/discord/callback)
- ADMIN_DISCORD_ID: Discord user ID to auto-assign admin role on login
  
- DISCORD_WEBHOOK_URL: Discord webhook URL for post notifications

Optional S3/R2 Configuration:
- S3_ENDPOINT_URL: S3/Cloudflare R2 endpoint URL (e.g., https://r2.example.com)
- S3_BUCKET_NAME: S3 bucket name
- S3_ACCESS_KEY_ID: S3 access key ID
- S3_SECRET_ACCESS_KEY: S3 secret access key
- S3_REGION: S3 region (default: 'auto' for R2, or 'us-east-1', etc.)
- S3_PUBLIC_BASE_URL: Public URL prefix for S3 bucket (e.g., https://cdn.example.com/bucket/)

Optional R2 Configuration:
- R2_ENDPOINT_URL: Cloudflare R2 endpoint URL
- R2_BUCKET_NAME: Cloudflare R2 bucket name
- R2_ACCESS_KEY_ID: Cloudflare R2 access key ID
- R2_SECRET_ACCESS_KEY: Cloudflare R2 secret access key
"""

import os
from datetime import timedelta

# =============================================================================
# Core Application Settings
# =============================================================================

SECRET_KEY = os.environ.get('SECRET_KEY', 'your-secret-key-here-change-in-production')
DATABASE_URL = os.environ.get('DATABASE_URL', 'flaskr.sqlite')  # SQLite by default

# Session and Security
SESSION_COOKIE_SECURE = False  # Set to True in production with HTTPS
SESSION_COOKIE_HTTPONLY = True
PERMANENT_SESSION_LIFETIME = timedelta(hours=24)

# Upload Settings
UPLOAD_FOLDER = os.environ.get('UPLOAD_FOLDER', '/vm/bionic/dismeme/static/uploads')
MAX_CONTENT_LENGTH = int(os.environ.get('MAX_CONTENT_LENGTH', '15 * 1024 * 1024'))  # 15 MB default
ALLOWED_EXTENSIONS = set(os.environ.get('ALLOWED_EXTENSIONS', 'png,jpg,jpeg,gif,webp').split(','))

# =============================================================================
# Discord OAuth Configuration
# =============================================================================

DISCORD_CLIENT_ID = os.environ.get('DISCORD_CLIENT_ID', '')
DISCORD_CLIENT_SECRET = os.environ.get('DISCORD_CLIENT_SECRET', '')
DISCORD_REDIRECT_URI = os.environ.get('DISCORD_REDIRECT_URI', 'http://localhost:5000/auth/discord/callback')
ADMIN_DISCORD_ID = os.environ.get('ADMIN_DISCORD_ID', '')  # Discord ID to auto-assign admin role

# =============================================================================
# Discord Webhook Configuration
# =============================================================================

DISCORD_WEBHOOK_URL = os.environ.get('DISCORD_WEBHOOK_URL', '')
DISCORD_INVITE_URL = os.environ.get('DISCORD_INVITE_URL', '')  # For banner/footer displays

# =============================================================================
# S3 / Cloudflare R2 Storage Configuration
# =============================================================================

STORAGE_BACKEND = os.environ.get('STORAGE_BACKEND', 'local')  # local, s3, remote, hybrid

if STORAGE_BACKEND in ['s3', 'hybrid']:
    S3_ENDPOINT_URL = os.environ.get('S3_ENDPOINT_URL', '')
    S3_BUCKET_NAME = os.environ.get('S3_BUCKET_NAME', '')
    S3_ACCESS_KEY_ID = os.environ.get('S3_ACCESS_KEY_ID', '')
    S3_SECRET_ACCESS_KEY = os.environ.get('S3_SECRET_ACCESS_KEY', '')
    S3_REGION = os.environ.get('S3_REGION', 'auto')  # 'auto' for R2, or specific region like 'us-east-1'
    S3_PUBLIC_BASE_URL = os.environ.get('S3_PUBLIC_BASE_URL', '')

# Cloudflare R2 specific (alternative to S3 config)
R2_ENDPOINT_URL = os.environ.get('R2_ENDPOINT_URL', '')
R2_BUCKET_NAME = os.environ.get('R2_BUCKET_NAME', '')
R2_ACCESS_KEY_ID = os.environ.get('R2_ACCESS_KEY_ID', '')
R2_SECRET_ACCESS_KEY = os.environ.get('R2_SECRET_ACCESS_KEY', '')

# =============================================================================
# Application Constants
# =============================================================================

POSTS_PER_PAGE = int(os.environ.get('POSTS_PER_PAGE', 9))
ALLOWED_REACTIONS = ['😂', '🔥', '💀', '❤️', '🗿', '👎']

# =============================================================================
# Helper Functions
# =============================================================================

def get_config():
    """Return current configuration as dictionary."""
    return {k: v for k, v in globals().items() if not k.startswith('_')}


def set_config(key, value):
    """Set a configuration value (for admin webhook config updates)."""
    global DISCORD_WEBHOOK_URL
    
    if key == 'DISCORD_WEBHOOK_URL':
        DISCORD_WEBHOOK_URL = value
        # In production, save to persistent storage (database, file, etc.)
    
    return True

def get_storage_config():
    """Return storage backend configuration."""
    config = {
        'backend': STORAGE_BACKEND,
        'endpoint_url': S3_ENDPOINT_URL or R2_ENDPOINT_URL,
        'bucket_name': S3_BUCKET_NAME or R2_BUCKET_NAME,
        'access_key_id': S3_ACCESS_KEY_ID or R2_ACCESS_KEY_ID,
        'secret_access_key': S3_SECRET_ACCESS_KEY or R2_SECRET_ACCESS_KEY,
        'region': S3_REGION,
        'public_base_url': S3_PUBLIC_BASE_URL or '',
    }
    
    # Determine if using Cloudflare R2
    config['is_r2'] = STORAGE_BACKEND in ['s3', 'hybrid'] and (S3_ENDPOINT_URL.startswith('https://r2.') or S3_REGION == 'auto')
    
    return config


def get_upload_folder():
    """Get the configured upload folder path."""
    return UPLOAD_FOLDER

def get_max_content_length():
    """Get the max content length in bytes."""
    return MAX_CONTENT_LENGTH

def is_remote_url(url):
    """Check if a URL points to an external remote image."""
    import re
    
    # Check for common public CDNs
    cdn_patterns = [
        r'^https?://(i\.imdb\.\com|img\.sh|img\.cdn\.io|placeit\.co|pixabay\.com)',
        r'^(https?://)?(github\.com|githubs\.com)',
        r'^https?://(twitter\.com|x\.t\.com|d\.d\.d|i\.a\.m|c\.h\.i)',  # Twitter/X, Imgur, etc.
    ]
    
    for pattern in cdn_patterns:
        if re.match(pattern, url):
            return True
    
    # Check if URL doesn't start with our domain or common local domains
    excluded = ['localhost', '127.0.0.1', '0.0.0.0']
    for excluded_domain in excluded:
        if url.startswith(f"http://{excluded_domain}") or url.startswith(f"https://{excluded_domain}"):
            return False
    
    # Allow http/https and common image extensions
    allowed_extensions = ['.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg']
    allowed_schemes = ['http://', 'https://']
    
    if not any(url.startswith(scheme) for scheme in allowed_schemes):
        return False
    
    return any(url.endswith(ext) for ext in allowed_extensions)

def get_discord_invite_url():
    """Get the Discord invite URL."""
    return DISCORD_INVITE_URL or ''

def is_admin(user_id, user_role=None):
    """Check if a user has admin role."""
    if not user_role:
        from dismeme.models import User
        db = get_db()
        user = db.execute('SELECT role FROM user WHERE id = ?', (user_id,)).fetchone()
        return user and user.get('role', 'user') == 'admin'
    
    return user_role == 'admin'

# =============================================================================
# Logging Helper
# =============================================================================

def log_action(action: str, detail: str = None):
    """Log an action for activity tracking."""
    try:
        from dismeme.models import ActivityLog
        db = get_db()
        
        event = ActivityLog(
            event_type=action,
            detail=detail
        )
        db.add(event)
        db.commit()
    except Exception as e:
        print(f"Failed to log activity: {e}")

def send_discord_webhook(embed_data):
    """Send a webhook notification to Discord."""
    from dismeme.config import DISCORD_WEBHOOK_URL
    
    if not DISCORD_WEBHOOK_URL:
        return False
    
    try:
        import requests
        
        response = requests.post(
            DISCORD_WEBHOOK_URL,
            json=embed_data,
            headers={'Content-Type': 'application/json'},
            timeout=10
        )
        
        return response.status_code == 204
    except Exception as e:
        print(f"Failed to send Discord webhook: {e}")
        return False

def get_allowed_extensions():
    """Get the allowed file extensions."""
    return ALLOWED_EXTENSIONS

def is_valid_image_extension(filename):
    """Check if a filename has a valid image extension."""
    ext = os.path.splitext(filename)[1].lower().strip('.')
    return ext in ALLOWED_EXTENSIONS
