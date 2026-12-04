#!/usr/bin/env python3
"""
Authentication module for MemeHost using Discord OAuth.
"""

import functools
import os
from datetime import datetime, timedelta
from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for, abort as http_abort
from werkzeug.security import check_password_hash, generate_password_hash

# Discord OAuth configuration from config/env
DISCORD_CLIENT_ID = os.environ.get('DISCORD_CLIENT_ID', 'your_client_id')
DISCORD_CLIENT_SECRET = os.environ.get('DISCORD_CLIENT_SECRET', 'your_client_secret')
DISCORD_REDIRECT_URI = os.environ.get('DISCORD_REDIRECT_URI', 'http://localhost:5000/auth/discord/callback')

from flask_login import login_required, current_user
from flask import current_app

from dismeme.db import get_db

bp = Blueprint('auth', __name__, url_prefix='/auth')


# =============================================================================
# EMAIL/PASSWORD AUTH (existing) - Will be deprecated for Discord-only
# =============================================================================

@bp.route('/register', methods=('GET', 'POST'))
def register():
    """Register with email/password (deprecated, use Discord only)."""
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        
        if not username or not password:
            flash('Username and password are required.', 'danger')
            return render_template('auth/register.html', error='Username and password are required.')

        db = get_db()
        
        # Check if user already exists
        email = request.form.get('email', '').strip()
        existing = db.execute(
            "SELECT id FROM user WHERE username = ? OR email = ?", 
            (username, email)
        ).fetchone()
        
        if existing:
            flash('Username or email already registered.', 'danger')
            return render_template('auth/register.html', error='Username or email already exists.')

        try:
            user_data = db.execute(
                "INSERT INTO user (username, password_hash, auth_provider) VALUES (?, ?, ?)",
                (username, generate_password_hash(password), 'email'),
            ).fetchone()
            
            db.commit()
            flash('Registration successful! Please use Discord to log in.', 'success')
        except Exception:
            flash('Registration failed. Username may already be taken.', 'danger')

    return render_template('auth/register.html', error=None)


@bp.route('/login', methods=('GET', 'POST'))
def login():
    """Login with email/password (deprecated, use Discord only)."""
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        
        db = get_db()
        user = db.execute(
            'SELECT * FROM user WHERE username = ? OR email = ?', 
            (username, username)
        ).fetchone()

        if not user or not check_password_hash(user['password_hash'], password):
            flash('Invalid credentials.', 'danger')
            return render_template('auth/login.html', error='Invalid username/password.')

        # Login with Flask-Login
        from flask_login import login_user as fl_login
        g.user = dict(user)
        fl_login(g.user)
        
        flash(f'Welcome back, {user["username"]}!', 'success')
        return redirect(url_for('blog.index'))

    return render_template('auth/login.html', error=None)


# =============================================================================
# DISCORD OAUTH2 AUTHENTICATION (NEW - Main Auth Flow)
# =============================================================================

@bp.route('/login/discord', methods=['GET'])
def login_discord():
    """Redirect to Discord OAuth consent screen."""
    authorize_url = f"https://discord.com/authorize?client_id={DISCORD_CLIENT_ID}&redirect_uri={DISCORD_REDIRECT_URI}&scope=identify%20email"
    
    # Store user's intended destination in session
    next_page = request.args.get('next', url_for('blog.index'))
    session['next'] = next_page
    
    return redirect(authorize_url)


@bp.route('/auth/discord/callback')
def auth_discord_callback():
    """Handle Discord OAuth callback and create/update user."""
    import requests
    
    # Extract authorization code from query params
    code = request.args.get('code')
    if not code:
        flash('Authorization failed. Please try again.', 'danger')
        return redirect(url_for('blog.index'))

    next_page = session.pop('next', url_for('blog.index'))

    # Exchange authorization code for tokens
    try:
        import requests
        token_response = requests.post(
            f"https://discord.com/oauth2/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "client_id": DISCORD_CLIENT_ID,
                "redirect_uri": DISCORD_REDIRECT_URI,
                "client_secret": DISCORD_CLIENT_SECRET,
            }
        )
        token_data = token_response.json() if token_response.status_code == 200 else None
    except Exception as e:
        print(f"Error during token exchange: {e}")
        token_data = None

    if not token_data:
        flash('Failed to get Discord tokens. Please try again.', 'danger')
        return redirect(url_for('blog.index'))

    # Fetch user profile from Discord API
    headers = {'Authorization': f'Bearer {token_data["access_token"]}'}
    response = requests.get(
        "https://discord.com/api/v9/users/me",
        headers=headers,
        timeout=10
    )
    
    if response.status_code != 200:
        flash('Failed to fetch Discord profile.', 'danger')
        return redirect(url_for('blog.index'))

    discord_user = response.json()

    # Create or update user in database
    db = get_db()
    
    # Check if user exists by Discord ID
    existing_user = db.execute(
        "SELECT * FROM user WHERE discord_id = ?", 
        (str(discord_user['id']),)
    ).fetchone()

    if existing_user:
        # Update existing user
        new_data = {
            'username': discord_user.get('username', ''),
            'email': discord_user.get('email'),
            'avatar_url': discord_user.get('avatar') or discord_user.get('default_avatar'),
            'last_seen': datetime.utcnow(),
        }
        
        # Auto-assign admin role if Discord ID matches configured admin ID
        ADMIN_DISCORD_ID = os.environ.get('ADMIN_DISCORD_ID', '')
        if existing_user['discord_id'] == ADMIN_DISCORD_ID and existing_user.get('role', 'user') != 'admin':
            new_data['role'] = 'admin'

        db.execute(
            "UPDATE user SET username = ?, email = ?, avatar_url = ?, role = ?, last_seen = ? WHERE discord_id = ?",
            (new_data['username'], new_data['email'], new_data['avatar_url'], 
             new_data.get('role'), new_data['last_seen'], existing_user['discord_id'])
        )
    else:
        # Create new user
        new_user_data = {
            'username': discord_user.get('username', ''),
            'email': discord_user.get('email'),
            'discord_id': str(discord_user['id']),
            'avatar_url': discord_user.get('avatar') or discord_user.get('default_avatar'),
            'role': 'user',
        }

        # Auto-assign admin role if Discord ID matches configured admin ID
        ADMIN_DISCORD_ID = os.environ.get('ADMIN_DISCORD_ID', '')
        if new_user_data['discord_id'] == ADMIN_DISCORD_ID:
            new_user_data['role'] = 'admin'

        db.execute(
            "INSERT INTO user (username, email, discord_id, avatar_url, role) VALUES (?, ?, ?, ?, ?)",
            (new_user_data['username'], new_user_data['email'], 
             new_user_data['discord_id'], new_user_data['avatar_url'], new_user_data['role'])
        )

    # Check if user is banned
    user = db.execute(
        "SELECT * FROM user WHERE discord_id = ?", 
        (str(discord_user['id']),)
    ).fetchone()

    if user and getattr(user, 'is_banned', False):
        flash(f'Your account has been banned. Reason: {user.get("ban_reason") or "Unknown reason"}', 'danger')
        return redirect(url_for('blog.index'))

    # Login with Flask-Login
    from flask_login import login_user as fl_login
    g.user = dict(user)
    fl_login(g.user)

    flash(f'Welcome back, {user["username"]}!', 'success')
    return redirect(next_page)


# =============================================================================
# DISCORD WEBHOOK NOTIFICATIONS (NEW)
# =============================================================================

DISCORD_WEBHOOK_URL = os.environ.get('DISCORD_WEBHOOK_URL', '')

def send_meme_to_discord(post):
    """Send a Discord webhook notification for a new published post."""
    if not DISCORD_WEBHOOK_URL:
        return
    
    try:
        import requests
        
        # Build the embed payload
        emoji_tags = ' '.join([f"#{tag}" for tag in (post.tags or '').split(',') if tag.strip()])
        
        embed = {
            "title": post.title,
            "url": f"{current_app.url_prefix}posts/{post.slug}",
            "description": f"{emoji_tags}\n{post.body[:500]}{'...' if len(post.body) > 500 else ''}",
            "color": 0x5865F2,  # Discord Blurple
            "author": {
                "name": post.author.username,
                "icon_url": post.author.avatar_url or "",
            },
            "image": f"{current_app.url_prefix}static/uploads/{post.media_filename}",
            "footer": {"text": "Posted via Meme Hub"},
            "timestamp": datetime.utcnow().isoformat(),
        }

        # Send webhook
        response = requests.post(
            DISCORD_WEBHOOK_URL,
            json=embed,
            headers={'Content-Type': 'application/json'},
            timeout=10
        )
        
        if response.status_code != 204:
            print(f"Discord webhook failed: {response.text}")

    except Exception as e:
        # Never let Discord API failures break post creation
        print(f"Failed to send Discord webhook: {e}")


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def request_json(url, method='GET', **kwargs):
    """Make a JSON request with timeout."""
    import requests
    
    kwargs.setdefault('timeout', 10)
    if method.upper() == 'POST':
        response = requests.post(url, **kwargs)
    else:
        response = requests.get(url, **kwargs)
    return response.json() if response.status_code == 200 else None


# =============================================================================
# DISCORD INVITE URL (for banner/footer)
# =============================================================================

DISCORD_INVITE_URL = os.environ.get('DISCORD_INVITE_URL', '')

def get_discord_invite_url():
    """Get Discord invite URL for display in templates."""
    return DISCORD_INVITE_URL if DISCORD_INVITE_URL else ''

@bp.route('/login/test')
def login_test():
    """Test login for development purposes."""
    if not current_app.config.get('DEBUG', False):
        return redirect(url_for('blog.index'))
    
    # For testing, we'll simulate a user login
    from flask_login import login_user
    from .db import get_db
    
    # Create or get test user using raw SQLite queries
    db = get_db()
    
    try:
        # Try to get existing test user first
        user = db.execute(
            'SELECT * FROM user WHERE discord_id = ?', 
            ('test_user',)
        ).fetchone()
        
        if not user:
            # Check if tables exist and create them if needed
            try:
                from .models import init_tables
                init_tables()
            except Exception:
                # If we can't initialize, continue anyway
                pass
            
            # Try again to get the user after ensuring tables exist
            user = db.execute(
                'SELECT * FROM user WHERE discord_id = ?', 
                ('test_user',)
            ).fetchone()
            
            if not user:
                # Create new test user with proper column names
                try:
                    db.execute(
                        "INSERT INTO user (username, email, discord_id, avatar_url, role) VALUES (?, ?, ?, ?, ?)",
                        ('TestUser', 'test@example.com', 'test_user', '', 'user')
                    )
                    db.commit()
                    
                    # Get the newly created user
                    user = db.execute(
                        'SELECT * FROM user WHERE discord_id = ?', 
                        ('test_user',)
                    ).fetchone()
                except Exception as e:
                    print(f"Error creating test user: {e}")
                    # If we can't create a user, just redirect anyway
                    return redirect(url_for('blog.index'))
        
        if user:
            # Login with Flask-Login
            from flask_login import login_user as fl_login
            from dismeme.models import row_to_dict
            
            g.user = row_to_dict(user)
            fl_login(g.user)
        
        return redirect(url_for('blog.index'))
    except Exception as e:
        print(f"Error in login_test: {e}")
        # If there's an error, we still want to redirect
        return redirect(url_for('blog.index'))

@bp.route('/logout')
def logout():
    """Logout the user."""
    from flask_login import logout_user
    logout_user()
    return redirect(url_for('blog.index'))