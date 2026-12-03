"""
Blog module for DisMeme - Post management, comments, and interactions.

Uses raw sqlite3 via get_db() from dismeme.db instead of Flask-SQLAlchemy.
"""

import os
from datetime import datetime, timedelta
from functools import wraps
from flask import Blueprint, flash, g, redirect, render_template, request, url_for, jsonify, current_app, abort as http_abort
from flask_login import login_required
from werkzeug.exceptions import Forbidden

from dismeme.db import get_db


bp = Blueprint('blog', __name__)
POSTS_PER_PAGE = 9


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


def get_post(id, check_author=True):
    """Get a post by ID. If check_author is True, only the author can view it."""
    db = get_db()
    
    from flask_login import current_user
    if not current_user.is_authenticated and check_author:
        flash('Please log in to view posts.', 'warning')
        return redirect(url_for('blog.index'))
    
    post_row = db.execute(
        'SELECT p.id, title, body, tags, created, status, slug, author_id FROM post p JOIN user u ON p.author_id = u.id WHERE p.id = ?',
        (id,)
    ).fetchone()

    if not post_row:
        http_abort(404, "Post not found.")

    return dict(post_row)


@bp.route('/')
def index():
    """Main blog posts listing."""
    page = request.args.get('page', 1, type=int)
    posts_per_page = current_app.config['POSTS_PER_PAGE']
    db = get_db()

    total_posts = db.execute('SELECT COUNT(*) FROM post WHERE status = ?', ('published',)).fetchone()[0]
    offset = (page - 1) * posts_per_page

    # Use eager loading to prevent N+1 queries
    query = '''
        SELECT p.id, title, body, tags, created, author_id, username, slug
        FROM post p JOIN user u ON p.author_id = u.id
        WHERE p.status = 'published'
        ORDER BY p.created DESC
        LIMIT ? OFFSET ?
    '''
    
    posts_list = db.execute(
        query, (posts_per_page, offset)
    ).fetchall()

    total_pages = max(1, (total_posts + posts_per_page - 1) // posts_per_page)

    # Get current user from Flask-Login's current_user
    from flask_login import current_user
    return render_template('blog/index.html', 
                           posts=posts_list, 
                           page=page, 
                           total_posts=total_posts,
                           current_user=current_user if current_user.is_authenticated else None,
                           posts_per_page=posts_per_page)


@bp.route('/post/<int:id>/edit', methods=('GET', 'POST'))
@login_required
def edit_post_owner(id):
    """Edit a post (only the author can edit their own posts)."""
    db = get_db()
    
    # Check if user is banned
    from flask_login import current_user
    user_row = db.execute('SELECT * FROM user WHERE id = ?', (current_user.id,)).fetchone()
    
    if user_row and row_get(user_row, 'is_banned', False):
        flash('You cannot edit posts while your account is banned.', 'danger')
        return redirect(url_for('blog.index'))

    post_row = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()

    if not post_row:
        http_abort(404, "Post not found.")

    # Check ownership - only author can edit their own posts
    if g.user['id'] != post_row['author_id']:
        flash('You can only edit your own posts.', 'danger')
        return redirect(url_for('blog.index'))

    if request.method == 'POST':
        title = request.form.get('title', post_row['title']) or ''
        body = request.form.get('body', post_row['body'] or '')
        tags = request.form.get('tags', '').strip()

        # Auto-generate slug from title if needed
        from dismeme.models import make_unique_slug
        
        base_slug = slugify.slugify(title.lower())
        existing_slugs = db.execute(
            'SELECT COUNT(*) FROM post WHERE slug = ? AND id != ?', 
            (base_slug, id)
        ).fetchone()[0]
        
        if existing_slugs > 0:
            counter = 1
            while True:
                test_slug = f"{base_slug}-{counter}"
                count = db.execute(
                    'SELECT COUNT(*) FROM post WHERE slug = ? AND id != ?', 
                    (test_slug, id)
                ).fetchone()[0]
                if count == 0:
                    break
                counter += 1
        else:
            test_slug = base_slug
        
        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ?, slug = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (title, body, tags, test_slug, id)
        )
        db.commit()

        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('blog.index'))

    return render_template('blog/update.html', post=dict(post_row))


@bp.route('/<int:id>')
def show(id):
    """Display a single post."""
    db = get_db()
    
    if not g.user and request.path != '/':
        flash('Please log in to view posts.', 'warning')
        return redirect(url_for('blog.index'))

    post_row = db.execute(
        'SELECT p.id, title, body, tags, created, status, slug, author_id FROM post p JOIN user u ON p.author_id = u.id WHERE p.id = ? AND (p.status = "published" OR g.user["role"] = "admin")',
        (id,)
    ).fetchone()

    if not post_row:
        http_abort(404, "Post not found.")

    return render_template('blog/show.html', 
                          post=dict(post_row), 
                          current_user=g.user if g.user else None,
                          allowed_reactions=['😂', '🔥', '💀', '❤️', '🗿', '👎'])


@bp.route('/<int:id>/delete', methods=('GET', 'POST'))
@login_required
def delete_post(id):
    """Delete a post (only the author can delete their own posts)."""
    db = get_db()
    
    if g.user['id'] != id:
        flash('You can only delete your own posts.', 'danger')
        return redirect(url_for('blog.index'))

    # Check if user is banned
    user_row = db.execute('SELECT * FROM user WHERE id = ?', (g.user['id'],)).fetchone()
    if user_row and row_get(user_row, 'is_banned', False):
        flash('You cannot delete posts while your account is banned.', 'danger')
        return redirect(url_for('blog.index'))

    post_row = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()
    
    if not post_row:
        http_abort(404, "Post not found.")

    # Check for existing comments and reactions to clean up
    comment_count = db.execute(
        'SELECT COUNT(*) FROM comment WHERE post_id = ?', (id,)
    ).fetchone()[0]

    reaction_count = db.execute(
        'SELECT COUNT(*) FROM reaction WHERE post_id = ?', (id,)
    ).fetchone()[0]

    # Delete related comments and reactions first
    if comment_count > 0:
        db.execute('DELETE FROM comment WHERE post_id = ?', (id,))
    
    if reaction_count > 0:
        db.execute('DELETE FROM reaction WHERE post_id = ?', (id,))

    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash(f'Post "{post_row["title"]}" deleted successfully!', 'success')
    return redirect(url_for('blog.index'))


@bp.route('/<int:id>/like', methods=['POST'])
@login_required
def like_post(id):
    """Like or dislike a post."""
    db = get_db()
    
    # Check if user is banned
    user_row = db.execute('SELECT * FROM user WHERE id = ?', (g.user['id'],)).fetchone()
    if user_row and row_get(user_row, 'is_banned', False):
        flash('You cannot interact with posts while your account is banned.', 'danger')
        return redirect(url_for('blog.index'))

    post_id = id
    
    # Check current vote status
    current_vote = db.execute(
        "SELECT * FROM post_vote WHERE post_id = ? AND user_id = ?",
        (post_id, g.user['id'])
    ).fetchone()

    if current_vote:
        # Toggle like/dislike
        if row_get(current_vote, 'vote_type') == 'like':
            db.execute(
                "DELETE FROM post_vote WHERE post_id = ? AND user_id = ?",
                (post_id, g.user['id'])
            )
            flash('Your like removed.', 'info')
        else:
            # Add a like instead of dislike
            db.execute(
                "UPDATE post_vote SET vote_type = ? WHERE post_id = ? AND user_id = ?",
                ('like', post_id, g.user['id'])
            )
            flash('You now liked this post!', 'success')
    else:
        # Add a like by default
        db.execute(
            "INSERT INTO post_vote (post_id, user_id, vote_type) VALUES (?, ?, ?)",
            (post_id, g.user['id'], 'like')
        )
        flash('You liked this post!', 'success')

    return redirect(url_for('blog.show', id=post_id))


@bp.route('/<int:id>/dislike', methods=['POST'])
@login_required
def dislike_post(id):
    """Dislike a post."""
    db = get_db()
    
    # Check if user is banned
    user_row = db.execute('SELECT * FROM user WHERE id = ?', (g.user['id'],)).fetchone()
    if user_row and row_get(user_row, 'is_banned', False):
        flash('You cannot interact with posts while your account is banned.', 'danger')
        return redirect(url_for('blog.index'))

    post_id = id
    
    # Toggle dislike/dislike
    current_vote = db.execute(
        "SELECT * FROM post_vote WHERE post_id = ? AND user_id = ?",
        (post_id, g.user['id'])
    ).fetchone()

    if current_vote:
        # If already liked, change to dislike or remove
        if row_get(current_vote, 'vote_type') == 'like':
            db.execute(
                "UPDATE post_vote SET vote_type = 'dislike' WHERE post_id = ? AND user_id = ?",
                (post_id, g.user['id'])
            )
            flash('You now disliked this post!', 'info')
        else:
            # Remove dislike
            db.execute(
                "DELETE FROM post_vote WHERE post_id = ? AND user_id = ?",
                (post_id, g.user['id'])
            )
            flash('Your dislike removed.', 'info')
    else:
        # Add a dislike
        db.execute(
            "INSERT INTO post_vote (post_id, user_id, vote_type) VALUES (?, ?, ?)",
            (post_id, g.user['id'], 'dislike')
        )
        flash('You disliked this post!', 'info')

    return redirect(url_for('blog.show', id=post_id))


# =============================================================================
# COMMENT OPERATIONS
# =============================================================================

@bp.route('/<int:id>/comment', methods=['GET', 'POST'])
@login_required
def comment_post(id):
    """Add a comment to a post."""
    db = get_db()
    
    # Check if user is banned
    user_row = db.execute('SELECT * FROM user WHERE id = ?', (g.user['id'],)).fetchone()
    if user_row and row_get(user_row, 'is_banned', False):
        flash('You cannot comment on posts while your account is banned.', 'danger')
        return redirect(url_for('blog.index'))

    post = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()
    
    if not post:
        http_abort(404, "Post not found.")

    if request.method == 'POST':
        content = request.form.get('content', '').strip()
        
        if not content:
            flash('Comment cannot be empty.', 'danger')
            return redirect(url_for('blog.show', id=id))

        # Create a new comment
        db.execute(
            'INSERT INTO comment (post_id, user_id, content) VALUES (?, ?, ?)',
            (id, g.user['id'], content)
        )
        db.commit()

        flash(f'Comment added!', 'success')
        return redirect(url_for('blog.show', id=id))

    return render_template('blog/comment.html', post=dict(post))


@bp.route('/<int:comment_id>/edit', methods=('GET', 'POST'))
@login_required
def edit_comment(comment_id):
    """Edit a comment (only the author can edit their own comments)."""
    db = get_db()
    
    # Check if user is banned
    user_row = db.execute('SELECT * FROM user WHERE id = ?', (g.user['id'],)).fetchone()
    if user_row and row_get(user_row, 'is_banned', False):
        flash('You cannot edit comments while your account is banned.', 'danger')
        return redirect(url_for('blog.index'))

    comment_row = db.execute(
        'SELECT * FROM comment WHERE id = ? AND user_id = ?', 
        (comment_id, g.user['id'])
    ).fetchone()

    if not comment_row:
        http_abort(404, "Comment not found.")

    if request.method == 'POST':
        content = request.form.get('content', comment_row['content'] or '')
        
        db.execute(
            'UPDATE comment SET content = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
            (content, comment_id)
        )
        db.commit()

        flash('Comment updated successfully!', 'success')
        return redirect(url_for('blog.show', id=comment_row['post_id']))

    return render_template('blog/edit_comment.html', comment=dict(comment_row))


@bp.route('/<int:comment_id>/delete', methods=['POST'])
@login_required
def delete_comment(comment_id):
    """Delete a comment (only the author can delete their own comments)."""
    db = get_db()
    
    if g.user['id'] != comment_id:
        flash('You can only delete your own comments.', 'danger')
        return redirect(url_for('blog.index'))

    # Check if user is banned
    user_row = db.execute('SELECT * FROM user WHERE id = ?', (g.user['id'],)).fetchone()
    if user_row and row_get(user_row, 'is_banned', False):
        flash('You cannot delete comments while your account is banned.', 'danger')
        return redirect(url_for('blog.index'))

    db.execute('DELETE FROM comment WHERE id = ?', (comment_id,))
    db.commit()

    flash(f'Comment by {current_app.config.get("SITE_NAME", "DisMeme")} deleted successfully!', 'success')
    return redirect(url_for('blog.show', id=comment_row['post_id']))


# =============================================================================
# EVENT LOGGING HELPER (replaces SQLAlchemy event listeners)
# =============================================================================

def log_activity(event_type: str, detail: str = None):
    """Log an activity event to the database."""
    db = get_db()
    
    try:
        db.execute(
            'INSERT INTO activity_log (event_type, detail, username) VALUES (?, ?, ?)',
            (event_type, detail, g.user.get('username', 'Unknown'))
        )
        db.commit()
    except Exception as e:
        current_app.logger.error(f'Failed to log event {event_type}: {e}')


@bp.route('/<int:id>/approve', methods=['POST'])
@login_required
def approve_post(id):
    """Admin-only endpoint to publish a pending post."""
    db = get_db()
    
    if row_get(g.user, 'role', '') != 'admin':
        http_abort(403)

    post_row = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()
    if not post_row:
        http_abort(404, "Post not found.")

    db.execute(
        'UPDATE post SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?', 
        ('published', id)
    )
    db.commit()

    # Log the event
    log_activity('post_approved', f'Post "{post_row["title"]}" approved by admin')

    flash(f'Post "{post_row["title"]}" published successfully!', 'success')
    return redirect(url_for('blog.show', id=id))


@bp.route('/<int:id>/hide', methods=['POST'])
@login_required
def hide_post(id):
    """Admin-only endpoint to hide a post."""
    db = get_db()
    
    if row_get(g.user, 'role', '') != 'admin':
        http_abort(403)

    post_row = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()
    if not post_row:
        http_abort(404, "Post not found.")

    db.execute(
        'UPDATE post SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?', 
        ('hidden', id)
    )
    db.commit()

    # Log the event
    log_activity('post_hidden', f'Post "{post_row["title"]}" hidden by admin')

    flash(f'Post "{post_row["title"]}" hidden.', 'info')
    return redirect(url_for('blog.show', id=id))


@bp.route('/<int:id>/delete', methods=['POST'])
@login_required
def delete_post_admin(id):
    """Admin-only endpoint to permanently delete a post."""
    db = get_db()
    
    if row_get(g.user, 'role', '') != 'admin':
        http_abort(403)

    # Check ownership: query post joined with user instead of user by post_id
    post_row = db.execute(
        'SELECT p.id, u.username FROM post p JOIN user u ON p.author_id = u.id WHERE p.id = ?', 
        (id,)
    ).fetchone()
    
    if not post_row:
        http_abort(404, "Post not found.")

    # Prevent admin from deleting their own posts
    if post_row['username'] == g.user['username']:
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('blog.index'))

    # Delete related content first
    db.execute('DELETE FROM comment WHERE post_id = ?', (id,))
    db.execute('DELETE FROM reaction WHERE post_id = ?', (id,))

    # Delete the post itself
    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash(f'Post "{post_row["title"]}" deleted successfully!', 'danger')
    return redirect(url_for('blog.index'))


@bp.route('/admin/comments', methods=['GET'])
@login_required
def admin_comments():
    """Admin view of all comments with moderation actions."""
    db = get_db()
    
    page = max(1, int(request.args.get('page', 1)))
    per_page = current_app.config['POSTS_PER_PAGE']
    status_filter = request.args.get('status', '')
    
    conditions = []
    params = []
    
    if status_filter:
        conditions.append('c.status = ?')
        params.append(status_filter)
    
    query = '''SELECT c.id, c.content, c.created, u.username as author_name, 
                     p.title as post_title FROM comment c JOIN user u ON c.user_id = u.id 
                  JOIN post p ON c.post_id = p.id WHERE c.status = ? AND u.is_banned = 0
                  ORDER BY c.created DESC'''
    params.append(status_filter if status_filter else 'published')
    
    offset = (page - 1) * per_page
    query += f' LIMIT ? OFFSET ?'
    params.extend([per_page, offset])
    
    comments_list = db.execute(query + (' WHERE ' + ''.join(conditions) if conditions else ''), 
                              params).fetchall()
    
    total_comments = db.execute(f"SELECT COUNT(*) FROM comment c JOIN user u ON c.user_id = u.id WHERE c.status = ? AND u.is_banned = 0", 
                               (status_filter,)).fetchone()[0]
    total_pages = max(1, (total_comments + per_page - 1) // per_page)

    return render_template('admin/comments.html', 
                          comments=[dict(c) for c in comments_list],
                          page=page,
                          total_posts=total_comments,
                          total_pages=total_pages,
                          status_filter=status_filter,
    )


@bp.route('/admin/comments/<int:comment_id>/approve', methods=['POST'])
@login_required
def approve_comment_admin(comment_id):
    """Admin-only endpoint to approve a pending comment."""
    db = get_db()
    
    if row_get(g.user, 'role', '') != 'admin':
        http_abort(403)

    comment_row = db.execute('SELECT * FROM comment WHERE id = ?', (comment_id,)).fetchone()
    if not comment_row:
        http_abort(404, "Comment not found.")

    # Remove last_seen from UPDATE (column doesn't exist in comments table)
    db.execute('UPDATE comment SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?', 
              ('published', comment_id))
    db.commit()

    flash(f'Comment by {comment_row["author_name"]} approved.', 'success')
    return redirect(url_for('admin.admin_comments'))


@bp.route('/admin/comments/<int:comment_id>/hide', methods=['POST'])
@login_required
def hide_comment_admin(comment_id):
    """Admin-only endpoint to hide a comment."""
    db = get_db()
    
    if row_get(g.user, 'role', '') != 'admin':
        http_abort(403)

    comment_row = db.execute('SELECT * FROM comment WHERE id = ?', (comment_id,)).fetchone()
    if not comment_row:
        http_abort(404, "Comment not found.")

    # Remove last_seen from UPDATE (column doesn't exist in comments table)
    db.execute('UPDATE comment SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?', 
              ('hidden', comment_id))
    db.commit()

    flash(f'Comment by {comment_row["author_name"]} hidden.', 'info')
    return redirect(url_for('admin.admin_comments'))


@bp.route('/admin/comments/<int:comment_id>/delete', methods=['POST'])
@login_required
def delete_comment_admin(comment_id):
    """Admin-only endpoint to permanently delete a comment."""
    db = get_db()
    
    if row_get(g.user, 'role', '') != 'admin':
        http_abort(403)

    comment_row = db.execute('SELECT * FROM comment WHERE id = ?', (comment_id,)).fetchone()
    if not comment_row:
        http_abort(404, "Comment not found.")

    db.execute('DELETE FROM comment WHERE id = ?', (comment_id,))
    db.commit()

    flash(f'Comment by {comment_row["author_name"]} deleted.', 'danger')
    return redirect(url_for('admin.admin_comments'))


# =============================================================================
# DISCARD WEBHOOK ENDPOINTS (Admin)
# =============================================================================

@bp.route('/admin/webhooks/config', methods=['GET'])
@login_required
def webhook_config():
    """Admin view to configure Discord webhook URL."""
    from dismeme.config import get_config, DISCORD_WEBHOOK_URL
    
    return render_template('admin/webhook_config.html', 
                          current_webhook=DISCORD_WEBHOOK_URL)


@bp.route('/admin/webhooks/config/update', methods=['POST'])
@login_required
def update_webhook():
    """Admin-only endpoint to update Discord webhook URL."""
    from dismeme.config import set_config
    
    webhook_url = request.form.get('webhook_url', '').strip()
    
    if not webhook_url:
        flash('Webhook URL is required.', 'danger')
        return redirect(url_for('admin.webhook_config'))

    # Validate webhook URL format
    if not webhook_url.startswith(('https://', 'http://')):
        flash('Invalid webhook URL format.', 'danger')
        return redirect(url_for('admin.webhook_config'))

    try:
        set_config('DISCORD_WEBHOOK_URL', webhook_url)
        flash(f'Webhook URL updated successfully!', 'success')
    except Exception as e:
        flash(f'Failed to update webhook: {e}', 'danger')

    return redirect(url_for('admin.webhook_config'))


# =============================================================================
# EVENT LOGGING HELPER (replaces SQLAlchemy event listeners)
# =============================================================================

def log_event(event_type: str, detail: str = None):
    """Log an event to the activity log table."""
    db = get_db()
    
    try:
        db.execute(
            'INSERT INTO activity_log (event_type, detail) VALUES (?, ?)',
            (event_type, detail)
        )
        db.commit()
    except Exception as e:
        current_app.logger.error(f'Failed to log event {event_type}: {e}')


def register_models(app=None):
    """Register all tables with SQLite."""
    if app is None:
        return
    
    db = get_db()
    
    # Create tables if they don't exist
    tables = [USER_TABLE, POST_TABLE, COMMENT_TABLE]
    
    for table_sql in tables:
        try:
            db.execute(table_sql)
            db.commit()
        except Exception as e:
            db.rollback()
            raise e


def register_models_with_events(app=None):
    """Register models (no SQLAlchemy event listeners - using raw sqlite3)."""
    if app is None:
        return

# =============================================================================
# SLUG UTILITIES
# =============================================================================

import slugify

def make_unique_slug(base_slug, table_name):
    """Generate a unique slug by appending counter if collisions occur."""
    if not base_slug:
        return 'untagged'
    
    counter = 1
    while True:
        candidate = f"{base_slug}-{counter}" if not base_slug else base_slug
        
        # Check for collision in the database
        count_query = f"SELECT COUNT(*) FROM {table_name} WHERE slug = :slug AND id != CURRENT_ROWS_ID()"
        result = db.execute(count_query, {'slug': candidate}).fetchone()[0]
        
        if result == 0:
            return candidate
        counter += 1


# =============================================================================
# POSTING HELPER (for admin to publish pending posts)
# =============================================================================

def publish_post(post_id):
    """Publish a pending post."""
    db = get_db()
    
    post_row = db.execute('SELECT * FROM post WHERE id = ?', (post_id,)).fetchone()
    if not post_row:
        http_abort(404, "Post not found.")

    # Log the event
    log_event('post_approved', f'Post "{post_row["title"]}" approved by admin')

    db.execute(
        'UPDATE post SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?', 
        ('published', post_id)
    )
    db.commit()


def hide_post(post_id):
    """Hide a published post."""
    db = get_db()
    
    post_row = db.execute('SELECT * FROM post WHERE id = ?', (post_id,)).fetchone()
    if not post_row:
        http_abort(404, "Post not found.")

    # Log the event
    log_event('post_hidden', f'Post "{post_row["title"]}" hidden by admin')

    db.execute(
        'UPDATE post SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?', 
        ('hidden', post_id)
    )
    db.commit()


def delete_post(post_id):
    """Delete a published post."""
    db = get_db()
    
    # Check ownership: query post joined with user instead of user by post_id
    post_row = db.execute(
        'SELECT p.id, u.username FROM post p JOIN user u ON p.author_id = u.id WHERE p.id = ?', 
        (post_id,)
    ).fetchone()
    
    if not post_row:
        http_abort(404, "Post not found.")

    # Prevent admin from deleting their own posts
    if post_row['username'] == g.user['username']:
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('blog.index'))

    # Delete related content first
    db.execute('DELETE FROM comment WHERE post_id = ?', (post_id,))
    db.execute('DELETE FROM reaction WHERE post_id = ?', (post_id,))

    # Delete the post itself
    db.execute('DELETE FROM post WHERE id = ?', (post_id,))
    db.commit()

    flash(f'Post "{post_row["title"]}" deleted successfully!', 'danger')
    return redirect(url_for('blog.index'))


# =============================================================================
# BULK ACTION HELPER
# =============================================================================

def bulk_actions_admin(action: str, post_ids: list):
    """Bulk actions for posts (admin only)."""
    db = get_db()
    
    if row_get(g.user, 'role', '') != 'admin':
        http_abort(403)

    # Safely parse IDs to integers
    try:
        post_ids = [int(x) for x in post_ids if str(x).strip()]
    except (ValueError, TypeError):
        http_abort(400, "Invalid post IDs")

    if not post_ids:
        return jsonify({"error": "No posts selected"}), 400
    
    # Use dynamic SQL placeholders instead of IN ?
    placeholders = ','.join('?' for _ in post_ids)
    
    try:
        if action == 'publish':
            db.execute(
                f"UPDATE post SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id IN ({placeholders})", 
                ('published',) + tuple(post_ids)
            )
            flash(f'{len([p for p in post_ids if p])} posts published.', 'success')
        
        elif action == 'hide':
            db.execute(
                f"UPDATE post SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id IN ({placeholders})", 
                ('hidden',) + tuple(post_ids)
            )
            flash(f'{len([p for p in post_ids if p])} posts hidden.', 'success')
        
        elif action == 'delete':
            # Select both p.id and u.username to verify ownership
            results = db.execute(
                f"SELECT p.id, u.username FROM post p JOIN user u ON p.author_id = u.id WHERE p.id IN ({placeholders})", 
                tuple(post_ids)
            ).fetchall()
            
            owned_posts = [r['id'] for r in results if r['username'] == g.user['username']]
            others = [r['id'] for r in results if r['username'] != g.user['username']]
            
            # Delete only posts we own or are allowed to delete (non-admins)
            if not owned_posts:
                db.execute(f"DELETE FROM post WHERE id IN ({placeholders})", tuple(post_ids))
            else:
                others_placeholders = ','.join('?' for _ in others)
                db.execute(f"DELETE FROM post WHERE id IN ({others_placeholders})", tuple(others))
            
            flash(f'{len(others)} posts deleted.', 'danger')

        else:
            http_abort(400, "Invalid action")

    except Exception as e:
        db.rollback()
        raise
    
    db.commit()
    return jsonify({"action": action, "count": len([p for p in post_ids if p])})


# =============================================================================
# TAG OPERATIONS (for /tags/<slug> archive page)
# =============================================================================

def get_tag_by_slug(slug):
    """Get a tag by its slug."""
    db = get_db()
    
    row = db.execute('SELECT * FROM tag WHERE slug = ?', (slug,)).fetchone()
    return dict(row) if row else None


def get_posts_by_tag(slug):
    """Get all published posts for a tag."""
    db = get_db()
    
    # Get the tag ID first
    tag_row = db.execute('SELECT id FROM tag WHERE slug = ?', (slug,)).fetchone()
    if not tag_row:
        return [], 0
    
    tag_id = tag_row['id']
    
    # This is a simplified approach - in practice you'd use proper tag parsing
    query = '''SELECT p.id, p.title, p.body, p.tags, p.created, 
                     p.status, p.slug, u.username as author_name, u.avatar_url
               FROM post p JOIN user u ON p.author_id = u.id
               WHERE p.tags LIKE ? AND p.status = 'published'
               ORDER BY p.created DESC'''
    
    offset = (page or 1 - 1) * (per_page or 9)
    limit = per_page or 9
    
    query += f' LIMIT ? OFFSET ?'
    
    posts = db.execute(query, [f'%{tag_id}%', limit, offset]).fetchall()
    total_posts = db.execute('SELECT COUNT(*) FROM post WHERE tags LIKE ?', (f'%{tag_id}%',)).fetchone()[0]
    
    return posts, total_posts


# =============================================================================
# ACTIVITY LOGGING HELPER (for analytics dashboard)
# =============================================================================

def get_recent_activity(limit=15):
    """Get recent activity feed."""
    db = get_db()
    
    reactions = [
        ('user_signup', 'New User'),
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
                created
            FROM activity_log
            ORDER BY created DESC 
            LIMIT ?'''
    
    events = db.execute(query, (limit,)).fetchall()
    return events


def get_daily_growth_data(days=30):
    """Get daily growth data for charting."""
    from datetime import timedelta
    
    db = get_db()
    
    cutoff_date = datetime.now() - timedelta(days=days)
    
    query = '''SELECT 
                date(created) AS day,
                COUNT(CASE WHEN event_type = 'user_signup' THEN 1 END) AS signups,
                COUNT(CASE WHEN event_type = 'post_created' THEN 1 END) AS posts
            FROM activity_log
            WHERE created >= ? AND event_type IN ('user_signup', 'post_created')
            GROUP BY day
            ORDER BY day'''
    
    results = db.execute(query, (cutoff_date.isoformat(),)).fetchall()
    return [dict(row) for row in results]


# =============================================================================
# MODEL REGISTRATION (Removed Flask-SQLAlchemy - using raw sqlite3)
# =============================================================================

def register_models(app=None):
    """Register all tables with SQLite."""
    if app is None:
        return
    
    db = get_db()
    
    # Create tables if they don't exist
    tables = [USER_TABLE, POST_TABLE, COMMENT_TABLE]
    
    for table_sql in tables:
        try:
            db.execute(table_sql)
            db.commit()
        except Exception as e:
            db.rollback()
            raise e


def register_models_with_events(app=None):
    """Register models (no SQLAlchemy event listeners - using raw sqlite3)."""
    if app is None:
        return
    
    # Note: No SQLAlchemy event system - using raw sqlite3 instead

# =============================================================================
# SLUG UTILITIES
# =============================================================================

def make_unique_slug(base_slug, table_name):
    """Generate a unique slug by appending counter if collisions occur."""
    import re
    base = re.sub(r'\W+', '-', base_slug.lower()).strip('-')
    counter = 1
    
    while True:
        candidate = f"{base}-{counter}" if not base else base
        
        # Check for collision in the database
        count_query = f"SELECT COUNT(*) FROM {table_name} WHERE slug = :slug AND id != CURRENT_ROWS_ID()"
        result = db.execute(count_query, {'slug': candidate}).fetchone()[0]
        
        if result == 0:
            return candidate
        counter += 1


# Expose utility functions at module level
__all__ = [
    'row_get', 'row_to_dict', 'get_post', 'index', 'edit_post_owner', 
    'show', 'delete_post', 'like_post', 'dislike_post',
    'comment_post', 'edit_comment', 'delete_comment',
    'approve_post', 'hide_post', 'delete_post_admin',
    'admin_comments', 'approve_comment_admin', 'hide_comment_admin', 
    'delete_comment_admin',
    'webhook_config', 'update_webhook',
    'log_event', 'register_models', 'register_models_with_events',
    'make_unique_slug', 'publish_post', 'bulk_actions_admin',
    'get_tag_by_slug', 'get_posts_by_tag', 'get_recent_activity', 
    'get_daily_growth_data'
]

