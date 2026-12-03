"""
Data models for DisMeme using raw sqlite3.

Tables:
- user (authentication, profiles)
- post (meme content with tags)  
- comment (user comments on posts)
- tag (content categorization)
- reaction (Discord-style emoji reactions)
- activity_log (system events for analytics)
"""

import os
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any

from dismeme.db import get_db


# =============================================================================
# HELPER: Safe row access for sqlite3.Row objects
# =============================================================================

def row_get(row, key, default=None):
    """Safely get a value from a sqlite3 Row object."""
    if isinstance(row, dict):
        return row.get(key, default)
    elif hasattr(row, 'keys'):
        return row[key] if key in row.keys() else default
    elif hasattr(row, '__getitem__'):
        try:
            return row[key]
        except KeyError:
            return default
    return default


def row_to_dict(row):
    """Convert a sqlite3.Row to a dictionary."""
    return dict(zip(row.keys(), row))


# =============================================================================
# TABLE SCHEMA DEFINITIONS
# =============================================================================

USER_TABLE = '''
CREATE TABLE IF NOT EXISTS user (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    email TEXT UNIQUE,
    password_hash TEXT,
    discord_id TEXT UNIQUE NOT NULL,
    bio TEXT,
    avatar_url TEXT,
    role TEXT DEFAULT 'user' CHECK(role IN ('user', 'moderator', 'admin')),
    is_banned INTEGER DEFAULT 0 CHECK(is_banned IN (0, 1)),
    ban_reason TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    last_seen DATETIME
)
'''

POST_TABLE = '''
CREATE TABLE IF NOT EXISTS post (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    author_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    tags TEXT DEFAULT '',
    media_filename TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    status TEXT DEFAULT 'published' CHECK(status IN ('published', 'pending', 'hidden')),
    slug TEXT UNIQUE NOT NULL,
    FOREIGN KEY (author_id) REFERENCES user(id) ON DELETE CASCADE
)
'''

COMMENT_TABLE = '''
CREATE TABLE IF NOT EXISTS comment (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    content TEXT NOT NULL,
    status TEXT DEFAULT 'published' CHECK(status IN ('published', 'hidden')),
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (post_id) REFERENCES post(id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES user(id) ON DELETE CASCADE
)
'''

TAG_TABLE = '''
CREATE TABLE IF NOT EXISTS tag (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    slug TEXT UNIQUE NOT NULL
)
'''

REACTION_TABLE = '''
CREATE TABLE IF NOT EXISTS reaction (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    post_id INTEGER NOT NULL,
    emoji TEXT(32) NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES user(id) ON DELETE CASCADE,
    FOREIGN KEY (post_id) REFERENCES post(id) ON DELETE CASCADE,
    UNIQUE(user_id, post_id, emoji)
)
'''

ACTIVITY_LOG_TABLE = '''
CREATE TABLE IF NOT EXISTS activity_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    detail TEXT,
    username TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
)
'''


# =============================================================================
# TABLE CREATION
# =============================================================================

def init_tables():
    """Create all tables if they don't exist."""
    db = get_db()
    
    tables = [USER_TABLE, POST_TABLE, COMMENT_TABLE, TAG_TABLE, REACTION_TABLE, ACTIVITY_LOG_TABLE]
    
    for table_sql in tables:
        try:
            db.execute(table_sql)
            db.commit()
        except Exception as e:
            db.rollback()
            raise e


def create_activity_log_table():
    """Create activity_log table if it doesn't exist."""
    db = get_db()
    
    if not _table_exists('activity_log'):
        db.execute(ACTIVITY_LOG_TABLE)
        db.commit()


# =============================================================================
# USER OPERATIONS
# =============================================================================

def get_user_by_id(user_id):
    """Get user by ID."""
    db = get_db()
    row = db.execute('SELECT * FROM user WHERE id = ?', (user_id,)).fetchone()
    return row_to_dict(row) if row else None


def get_user_by_discord(discord_id):
    """Get user by Discord ID."""
    db = get_db()
    row = db.execute('SELECT * FROM user WHERE discord_id = ?', (discord_id,)).fetchone()
    return row_to_dict(row) if row else None


def insert_or_get_user_by_discord(discord_id, username=None, email=None):
    """Get existing user by Discord ID or create new one."""
    db = get_db()
    
    # Check if user exists
    row = db.execute('SELECT id FROM user WHERE discord_id = ?', (discord_id,)).fetchone()
    
    if row:
        return row_to_dict(row)
    
    # Create new user
    db.execute(
        'INSERT INTO user (discord_id, username, email) VALUES (?, ?, ?)',
        (discord_id, username or '', '')
    )
    
    db.commit()
    
    return db.execute('SELECT * FROM user WHERE discord_id = ?', (discord_id,)).fetchone()


def update_user(user_id, **kwargs):
    """Update user fields. Only allowed to change: bio, email, role, is_banned."""
    db = get_db()
    
    # Validate allowed fields
    allowed_fields = {'bio', 'email', 'role', 'is_banned'}
    updates = {k: v for k, v in kwargs.items() if k in allowed_fields}
    
    if not updates:
        return False
    
    # Build SET clause
    set_clauses = []
    params = []
    
    for field, value in updates.items():
        if field == 'is_banned':
            set_clauses.append(f'user.{field} = ?')
            params.append(int(value))  # Convert to int (0/1)
        elif field == 'role':
            set_clauses.append(f'user.role = ?')
            params.append(str(value).strip())
        else:
            set_clauses.append(f'user.{field} = ?')
            params.append(str(value).strip() if value is not None else '')
    
    params.append(user_id)
    
    sql = f'UPDATE user SET {", ".join(set_clauses)} WHERE id = ?'
    db.execute(sql, params)
    db.commit()
    
    return True


def ban_user(user_id, reason=None):
    """Ban a user."""
    db = get_db()
    db.execute('UPDATE user SET is_banned = 1, ban_reason = ? WHERE id = ?', (reason or '', user_id))
    db.commit()


def unban_user(user_id):
    """Unban a user."""
    db = get_db()
    db.execute('UPDATE user SET is_banned = 0, ban_reason = NULL WHERE id = ?', (user_id,))
    db.commit()


def delete_user_soft(user_id):
    """Soft delete a user (mark as banned)."""
    db = get_db()
    db.execute('UPDATE user SET is_banned = 1, , ban_reason = ?, WHERE id = ?', (user_id,))
    db.commit()


def hard_delete_user(user_id):
    """Hard delete a user from database."""
    db = get_db()
    # Cascade deletes handled by FK constraints
    db.execute('DELETE FROM reaction WHERE user_id = ?', (user_id,))
    db.execute('DELETE FROM comment WHERE user_id = ?', (user_id,))
    db.execute('DELETE FROM post WHERE author_id = ?', (user_id,))
    db.execute('DELETE FROM user WHERE id = ?', (user_id,))
    db.commit()


# =============================================================================
# POST OPERATIONS
# =============================================================================

def insert_post(post_data):
    """Insert a new post and return the row."""
    db = get_db()
    
    # Auto-generate slug if not provided
    title = post_data.get('title', 'Untitled Post')
    slug = make_unique_slug(title, 'post')
    
    db.execute(
        'INSERT INTO post (author_id, title, body, tags, status, slug) VALUES (?, ?, ?, ?, ?, ?)',
        (post_data['author_id'], title, post_data.get('body', ''), 
         post_data.get('tags', ''), post_data.get('status', 'published'), slug)
    )
    
    db.commit()
    
    return db.execute('SELECT * FROM post WHERE id = LASTROW()').fetchone()


def get_post_by_id(post_id):
    """Get a post by ID."""
    db = get_db()
    row = db.execute('SELECT * FROM post WHERE id = ?', (post_id,)).fetchone()
    return row_to_dict(row) if row else None


def get_post_by_slug(slug):
    """Get published post by slug."""
    db = get_db()
    row = db.execute('SELECT p.*, u.username as author_username FROM post p JOIN user u ON p.author_id = u.id WHERE p.slug = ? AND p.status = ?', 
                    (slug, 'published')).fetchone()
    return row_to_dict(row) if row else None


def update_post(post_id, **kwargs):
    """Update post fields. Only allowed: title, body, tags, status."""
    db = get_db()
    
    # Auto-generate slug on title change
    title_changed = 'title' in kwargs and kwargs['title'] != ''
    if title_changed:
        title = kwargs['title'].strip()
        new_slug = make_unique_slug(title, 'post')
        
        # Check for slug collision (excluding current post)
        count_query = 'SELECT COUNT(*) FROM post WHERE slug = ? AND id != ?'
        count = db.execute(count_query, (new_slug, post_id)).fetchone()[0]
        if count > 0:
            new_slug = f"{new_slug}-1"
    
    updates = []
    params = []
    
    if 'title' in kwargs and title_changed:
        updates.append('post.title = ?')
        params.append(kwargs['title'].strip())
        updates.append('post.slug = ?')
        params.append(new_slug)
    
    if 'body' in kwargs:
        updates.append('post.body = ?')
        params.append(kwargs['body'])
    
    if 'tags' in kwargs:
        updates.append('post.tags = ?')
        params.append(kwargs['tags'])
    
    if 'status' in kwargs:
        updates.append('post.status = ?')
        params.append(kwargs['status'].strip().lower())
    
    params.append(post_id)
    
    sql = f"UPDATE post SET {', '.join(updates)} WHERE id = ?"
    db.execute(sql, params)
    db.commit()


def approve_post(post_id):
    """Approve a pending post (set status to published)."""
    db = get_db()
    db.execute('UPDATE post SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?', ('published', post_id))
    db.commit()


def hide_post(post_id):
    """Hide a post (set status to hidden)."""
    db = get_db()
    db.execute('UPDATE post SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?', ('hidden', post_id))
    db.commit()


def delete_post(post_id, allow_owners=True):
    """Delete a post. If allow_owners is False, only non-owners can be deleted."""
    db = get_db()
    
    if allow_owners:
        db.execute('DELETE FROM reaction WHERE post_id = ?', (post_id,))
        db.execute('DELETE FROM comment WHERE post_id = ?', (post_id,))
        db.execute('DELETE FROM tag_post WHERE post_id = ?', (post_id,))  # Assuming post_tags is named this
        db.execute('DELETE FROM post WHERE id = ?', (post_id,))
    else:
        # Check if owner is different from current user (this would need g.user context)
        count = db.execute('SELECT COUNT(*) FROM post WHERE id = ?', (post_id,)).fetchone()[0]
        if count > 0:
            db.execute('DELETE FROM reaction WHERE post_id = ?', (post_id,))
            db.execute('DELETE FROM comment WHERE post_id = ?', (post_id,))
            db.execute('DELETE FROM post WHERE id = ?', (post_id,))
    
    db.commit()


def list_posts(page=1, per_page=9, status_filter='', search_query=''):
    """List posts with pagination and filtering."""
    db = get_db()
    
    # Build query
    conditions = []
    params = []
    
    if status_filter:
        conditions.append('p.status = ?')
        params.append(status_filter)
    
    if search_query:
        conditions.append('(p.title LIKE ? OR p.body LIKE ?)')
        params.extend([f'%{search_query}%', f'%{search_query}%'])
    
    query = '''SELECT p.id, p.title, p.body, p.tags, p.created_at, 
                     p.status, p.slug, u.username as author_name, u.avatar_url
               FROM post p JOIN user u ON p.author_id = u.id
               WHERE p.status = ? AND u.is_banned = 0'''
    params.append(status_filter if status_filter else 'published')
    
    offset = (page - 1) * per_page
    query += f' ORDER BY p.created_at DESC LIMIT ? OFFSET ?'
    params.extend([per_page, offset])
    
    # Add search condition
    if conditions:
        query = query.replace('WHERE', f" WHERE {' AND '.join(conditions)}")
        params.insert(len(params) - 2, status_filter if status_filter else 'published')
        params.append(per_page)
        params.append(offset)
    
    posts = db.execute(query, params).fetchall()
    
    # Count total for pagination
    count_query = 'SELECT COUNT(*) FROM post p JOIN user u ON p.author_id = u.id WHERE p.status = ? AND u.is_banned = 0'
    if search_query:
        count_query += f" AND (p.title LIKE ? OR p.body LIKE ?)"
    
    params_count = [status_filter if status_filter else 'published']
    if search_query:
        params_count.extend([f'%{search_query}%', f'%{search_query}%'])
    
    total = db.execute(count_query, params_count).fetchone()[0]
    
    return posts, total


# =============================================================================
# COMMENT OPERATIONS
# =============================================================================

def insert_comment(post_id, user_id, content):
    """Insert a new comment."""
    db = get_db()
    db.execute('INSERT INTO comment (post_id, user_id, content) VALUES (?, ?, ?)', 
              (post_id, user_id, content))
    db.commit()
    
    return db.execute('SELECT * FROM comment WHERE id = LASTROW()').fetchone()


def update_comment(comment_id, **kwargs):
    """Update comment fields. Only allowed: content, status."""
    db = get_db()
    
    updates = []
    params = []
    
    if 'content' in kwargs:
        updates.append('comment.content = ?')
        params.append(kwargs['content'])
    
    if 'status' in kwargs:
        updates.append('comment.status = ?')
        params.append(kwargs['status'].strip().lower())
    
    params.append(comment_id)
    
    sql = f"UPDATE comment SET {', '.join(updates)} WHERE id = ?"
    db.execute(sql, params)
    db.commit()


def approve_comment(comment_id):
    """Approve a pending comment."""
    db = get_db()
    db.execute('UPDATE comment SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?', 
              ('published', comment_id))
    db.commit()


def hide_comment(comment_id):
    """Hide a comment."""
    db = get_db()
    db.execute('UPDATE comment SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?', 
              ('hidden', comment_id))
    db.commit()


def delete_comment(comment_id):
    """Delete a comment."""
    db = get_db()
    db.execute('DELETE FROM comment WHERE id = ?', (comment_id,))
    db.commit()


# =============================================================================
# TAG OPERATIONS
# =============================================================================

def insert_or_get_tag(tag_name):
    """Get existing tag or create new one. Returns the Tag object."""
    db = get_db()
    
    slug = make_unique_slug(tag_name.lower().strip(), 'tag')
    
    # Try to find existing tag by name (case-insensitive)
    row = db.execute('SELECT * FROM tag WHERE LOWER(name) = ?', (tag_name.lower().strip(),)).fetchone()
    
    if row:
        return row_to_dict(row)
    
    # Insert new tag
    db.execute('INSERT INTO tag (name, slug) VALUES (?, ?)', 
              (tag_name.strip(), slug))
    db.commit()
    
    return db.execute('SELECT * FROM tag WHERE name = ?', (tag_name.strip(),)).fetchone()


def get_tag_by_slug(slug):
    """Get a tag by its slug."""
    db = get_db()
    row = db.execute('SELECT * FROM tag WHERE slug = ?', (slug,)).fetchone()
    return row_to_dict(row) if row else None


def delete_tag(tag_id, allow_owners=True):
    """Delete a tag and all associated posts."""
    db = get_db()
    
    # Delete posts first (cascade or manually)
    count_query = 'SELECT COUNT(*) FROM post WHERE tags LIKE ?'
    results = db.execute(count_query, (f'%{tag_id}%',)).fetchone()[0]
    
    if count_query == 1:
        db.execute('DELETE FROM post WHERE id IN (SELECT p.id FROM post_tags WHERE tag_id = ?)', 
                  (tag_id,))
        db.execute('DELETE FROM comment WHERE post_id IN (SELECT p.id FROM post WHERE tags LIKE ?)', 
                  (f'%{tag_id}%',))
    
    # Delete the tag itself
    db.execute('DELETE FROM tag WHERE id = ?', (tag_id,))
    db.commit()


def get_posts_by_tag(slug):
    """Get all published posts for a tag."""
    db = get_db()
    
    row = db.execute('SELECT * FROM tag WHERE slug = ?', (slug,)).fetchone()
    if not row:
        return [], 0
    
    tag_id = row['id']
    
    # Get posts with tags containing this tag ID
    query = '''SELECT p.id, p.title, p.body, p.tags, p.created_at, 
                     p.status, p.slug, u.username as author_name, u.avatar_url
               FROM post p JOIN user u ON p.author_id = u.id
               WHERE p.tags LIKE ? AND p.status = 'published'
               ORDER BY p.created_at DESC'''
    
    # This is a simplified approach - in practice you'd use proper tag parsing
    offset = (page or 1 - 1) * (per_page or 9)
    limit = per_page or 9
    
    query += f' LIMIT ? OFFSET ?'
    
    posts = db.execute(query, [f'%{tag_id}%', limit, offset]).fetchall()
    total_posts = db.execute('SELECT COUNT(*) FROM post WHERE tags LIKE ?', (f'%{tag_id}%',)).fetchone()[0]
    
    return posts, total_posts


# =============================================================================
# REACTION OPERATIONS
# =============================================================================

ALLOWED_REACTIONS = ['😂', '🔥', '💀', '❤️', '🗿', '👎']


def insert_reaction(post_id, user_id, emoji):
    """Insert a new reaction."""
    db = get_db()
    
    if emoji not in ALLOWED_REACTIONS:
        raise ValueError(f"Invalid emoji: {emoji}")
    
    db.execute('INSERT INTO reaction (post_id, user_id, emoji) VALUES (?, ?, ?)', 
              (post_id, user_id, emoji))
    db.commit()


def remove_reaction(post_id, user_id, emoji):
    """Remove a reaction."""
    db = get_db()
    db.execute('DELETE FROM reaction WHERE post_id = ? AND user_id = ? AND emoji = ?', 
              (post_id, user_id, emoji))
    db.commit()


def toggle_reaction(post_id, user_id, emoji):
    """Toggle a reaction on/off."""
    db = get_db()
    
    # Check if reaction exists
    existing = db.execute('SELECT id FROM reaction WHERE post_id = ? AND user_id = ? AND emoji = ?', 
                         (post_id, user_id, emoji)).fetchone()
    
    if existing:
        remove_reaction(post_id, user_id, emoji)
        return 'removed'
    else:
        insert_reaction(post_id, user_id, emoji)
        return 'added'


def get_post_reactions_counts(post_id):
    """Get counts for all reactions on a post."""
    db = get_db()
    
    reactions = db.execute(
        'SELECT emoji, COUNT(*) as count FROM reaction WHERE post_id = ? GROUP BY emoji',
        (post_id,)
    ).fetchall()
    
    return {row['emoji']: row['count'] for row in reactions}


def get_user_reactions(post_id, user_id):
    """Get emojis that a specific user has reacted to on a post."""
    db = get_db()
    
    reactions = db.execute(
        'SELECT emoji FROM reaction WHERE post_id = ? AND user_id = ?',
        (post_id, user_id)
    ).fetchall()
    
    return [row['emoji'] for row in reactions]


# =============================================================================
# ACTIVITY LOG OPERATIONS
# =============================================================================

def log_event(event_type: str, detail: str = None):
    """Log an event to the activity log table."""
    db = get_db()
    
    try:
        db.execute('INSERT INTO activity_log (event_type, detail) VALUES (?, ?)', 
                   (event_type, detail))
        db.commit()
    except Exception as e:
        current_app.logger.error(f'Failed to log event: {e}')


def get_recent_activity(limit=15):
    """Get recent activity feed."""
    db = get_db()
    
    reactions = [
        ('user_signup', 'User'),
        ('post_created', 'Post Created'),
        ('comment_added', 'Comment Added'),
        ('post_approved', 'Post Approved'),
        ('post_hidden', 'Post Hidden'),
        ('user_banned', 'User Banned'),
    ]
    
    query = '''SELECT 
                CASE event_type 
                    WHEN 'user_signup' THEN 'New User'
                    WHEN 'post_created' THEN 'Post Created'
                    WHEN 'comment_added' THEN 'Comment Added'
                    WHEN 'post_approved' THEN 'Post Approved'
                    WHEN 'post_hidden' THEN 'Post Hidden'
                    WHEN 'user_banned' THEN 'User Banned'
                    ELSE 'System Action'
                END AS action,
                CASE event_type 
                    WHEN 'user_signup' THEN username
                    WHEN 'comment_added' THEN username
                    WHEN 'post_created' THEN title
                    WHEN event_type = 'user_banned' THEN 'User Banned'
                    ELSE 'System'
                END AS detail,
                created_at
        FROM activity_log
        ORDER BY created_at DESC 
        LIMIT ?'''
    
    events = db.execute(query, (limit,)).fetchall()
    return events


def get_daily_growth_data(days=30):
    """Get daily growth data for charting."""
    db = get_db()
    
    cutoff_date = datetime.now() - timedelta(days=days)
    
    query = '''SELECT 
                date(created_at) AS day,
                COUNT(CASE WHEN event_type = 'user_signup' THEN 1 END) AS signups,
                COUNT(CASE WHEN event_type = 'post_created' THEN 1 END) AS posts
            FROM activity_log
            WHERE created_at >= ? AND event_type IN ('user_signup', 'post_created')
            GROUP BY day
            ORDER BY day'''
    
    results = db.execute(query, (cutoff_date.isoformat(),)).fetchall()
    return [dict(row) for row in results]


# =============================================================================
# SLUG UTILITIES
# =============================================================================

def make_unique_slug(base_slug: str, model_name: str) -> str:
    """Generate a unique slug by appending counter if collisions occur."""
    if not base_slug:
        return 'untagged'
    
    import re
    counter = 1
    
    while True:
        candidate = f"{base_slug}-{counter}" if not base_slug else base_slug
        
        # Check for collision
        result = db.execute(f"SELECT id FROM {model_name} WHERE slug = ?", (candidate,)).fetchone()
        
        if not result:
            return candidate
        counter += 1


# =============================================================================
# UTILITY FUNCTIONS
# =============================================================================

def _table_exists(table_name):
    """Check if a table exists in the database."""
    db = get_db()
    count = db.execute(f"SELECT COUNT(*) FROM {table_name}", ()).fetchone()[0]
    return count > 0


def ensure_tables():
    """Ensure all tables exist. Call during app initialization."""
    init_tables()


# =============================================================================
# MODEL REGISTRATION (Removed Flask-SQLAlchemy - using raw sqlite3)
# =============================================================================

def register_models(app=None, init_tables=True):
    """Register all tables with SQLite (no Flask-SQLAlchemy)."""
    if app is None:
        return
    
    # Create tables if they don't exist
    if init_tables:
        init_tables()


def log_activity(event_type: str, detail: str = None):
    """Alternative name for logging events."""
    log_event(event_type, detail)


# Expose utility functions at module level
__all__ = [
    'row_get', 'row_to_dict', 'init_tables', 'create_activity_log_table',
    'get_user_by_id', 'get_user_by_discord', 'insert_or_get_user_by_discord',
    'update_user', 'ban_user', 'unban_user', 'delete_user_soft', 'hard_delete_user',
    'insert_post', 'get_post_by_id', 'get_post_by_slug', 'update_post', 
    'approve_post', 'hide_post', 'delete_post', 'list_posts',
    'insert_comment', 'update_comment', 'approve_comment', 'hide_comment', 'delete_comment',
    'insert_or_get_tag', 'get_tag_by_slug', 'delete_tag', 'get_posts_by_tag',
    'ALLOWED_REACTIONS', 'insert_reaction', 'remove_reaction', 'toggle_reaction', 
    'get_post_reactions_counts', 'get_user_reactions',
    'log_event', 'get_recent_activity', 'get_daily_growth_data',
    'make_unique_slug', '_table_exists', 'ensure_tables',
    'register_models', 'log_activity'
]
