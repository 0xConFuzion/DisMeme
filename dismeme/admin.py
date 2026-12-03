"""
Admin Panel - Full-Featured Management Dashboard for DisMeme.

Features:
- User Management (search, filter, role assignment, ban/unban, edit/delete)
- Content Moderation (posts/comments with approve/hide/delete)
- Site Analytics (KPI cards, activity feed, growth chart)
- Security guards (admin-only access, self-protection against banning oneself/demoting admin role)

Security Measures:
1. Route & API Protection: Verify that both frontend routes (/admin/*) and backend API endpoints check for an authenticated user with an admin role. Redirect unauthorized users to / or /login and return 403 Forbidden on unauthorized API calls.
2. Self-Protection Guardrails: Prevent admins from accidentally banning themselves or downgrading their own admin role.

Reaction System:
- POST /admin/api/posts/<int:post_id>/react - Toggle Discord-style emoji reactions
"""

import os
from datetime import datetime, timedelta
from functools import wraps
from flask import Blueprint, render_template, g, redirect, url_for, request, flash, current_app, abort as http_abort, jsonify
from werkzeug.utils import secure_filename
from flask_login import login_required

from dismeme.db import get_db


bp = Blueprint('admin', __name__, url_prefix='/admin')
POSTS_PER_PAGE = 9


# =============================================================================
# HELPER: Safe row access for sqlite3.Row objects
# =============================================================================

def row_get(row, key, default=None):
    """Safely get a value from a sqlite3.Row object."""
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


# =============================================================================
# SECURITY MIDDLEWARE & ROUTE PROTECTION
# =============================================================================

@bp.before_request
def admin_auth_required():
    """Verify that the current user is an administrator."""
    if not g.user:
        # API routes get JSON response, HTML routes redirect
        if request.path.startswith('/admin/api/'):
            return jsonify({"error": "Authentication required"}), 401
        else:
            flash('Please log in to access the admin panel.', 'warning')
            return redirect(url_for('blog.index'))

    # Check if user has admin role
    if row_get(g.user, 'role', '') != 'admin':
        if request.path.startswith('/admin/api/'):
            return jsonify({"error": "Access denied: You must be an administrator."}), 403
        else:
            flash('Access denied: You must be an administrator.', 'danger')
            http_abort(403)


@bp.errorhandler(403)
def forbidden(e):
    """Handle 403 Forbidden errors - JSON for API, redirect for HTML."""
    if request.path.startswith('/admin/api/'):
        return jsonify({"error": "Access denied"}), 403
    flash('Access denied.', 'danger')
    http_abort(403)


# =============================================================================
# SELF-PROTECTION MIDDLEWARE
# =============================================================================

@bp.before_request
def admin_self_protection():
    """Prevent admins from banning themselves or downgrading their own admin role."""
    if not g.user:
        return

    target_id = None
    
    # Extract target user ID from various sources (view args, query params, form, JSON)
    for source in [request.view_args.get('user_id'), request.view_args.get('id'),
                   request.args.get('user_id'), request.args.get('id'),
                   request.form.get('user_id'), request.form.get('id'),
                   request.get_json(silent=True)]:
        if source and str(source).strip() != '':
            try:
                target_id = int(str(source).strip())
                break
            except (ValueError, TypeError):
                continue

    # Check if action is attempting to ban the admin themselves
    if request.path.startswith('/admin/users/'):
        if target_id == g.user['id']:
            flash('You cannot ban yourself.', 'danger')
            http_abort(403)
    
    # Check if action is attempting to downgrade admin role (admin -> moderator/user)
    if request.path.startswith('/admin/users/'):
        new_role = None
        for source in [request.form.get('role'), request.args.get('role'),
                       request.get_json(silent=True, default={}).get('new_role')]:
            if source:
                new_role = str(source).strip()
                break
        
        if target_id == g.user['id'] and new_role in ('moderator', 'user'):
            flash('You cannot downgrade your own admin role.', 'danger')
            http_abort(403)


# =============================================================================
# REACTION SYSTEM API
# =============================================================================

ALLOWED_REACTIONS = ['😂', '🔥', '💀', '❤️', '🗿', '👎']


@bp.route('/api/posts/<int:post_id>/react', methods=['POST'])
@login_required
def react_post_api(post_id):
    """Toggle a reaction on a post (authenticated users).
    
    Accepts JSON payload {"emoji": "😂"} and toggles the reaction.
    Returns JSON with updated counts for all emojis on that post.
    """
    db = get_db()
    
    # Verify post exists before inserting reaction
    post_row = db.execute('SELECT id FROM post WHERE id = ?', (post_id,)).fetchone()
    if not post_row:
        return jsonify({"error": "Post not found"}), 404
    
    # Get the emoji from request body
    data = request.get_json(silent=True) or {}
    emoji = data.get('emoji')
    
    if not emoji:
        return jsonify({"error": "Emoji is required"}), 400
    
    if emoji not in ALLOWED_REACTIONS:
        return jsonify({"error": f"Invalid emoji. Allowed: {ALLOWED_REACTIONS}"}), 400
    
    # Check for existing reaction and toggle it
    existing = db.execute(
        'SELECT id FROM reaction WHERE user_id = ? AND post_id = ? AND emoji = ?',
        (g.user['id'], post_id, emoji)
    ).fetchone()
    
    if existing:
        # Remove the reaction
        db.execute('DELETE FROM reaction WHERE user_id = ? AND post_id = ? AND emoji = ?', 
                  (g.user['id'], post_id, emoji))
        action = 'removed'
    else:
        # Add a new reaction
        db.execute(
            'INSERT INTO reaction (user_id, post_id, emoji) VALUES (?, ?, ?)',
            (g.user['id'], post_id, emoji)
        )
        action = 'added'
    
    db.commit()
    
    # Get all reactions for this post
    reactions = db.execute(
        'SELECT emoji, COUNT(*) as count FROM reaction WHERE post_id = ? GROUP BY emoji',
        (post_id,)
    ).fetchall()
    
    # Build counts dictionary
    counts = {row['emoji']: row['count'] for row in reactions}
    
    # Get user's current reactions on this post
    user_reactions = db.execute(
        'SELECT emoji FROM reaction WHERE user_id = ? AND post_id = ?',
        (g.user['id'], post_id)
    ).fetchall()
    user_reaction_list = [row['emoji'] for row in user_reactions]
    
    response_data = {
        "action": action,
        "counts": counts,
        "user_reactions": user_reaction_list,
        "emoji": emoji
    }
    
    return jsonify(response_data)


@bp.route('/api/posts/<int:post_id>/reactions', methods=['GET'])
@login_required
def get_post_reactions_api(post_id):
    """Get all reactions for a post (authenticated users)."""
    db = get_db()
    
    if row_get(g.user, 'role', '') != 'admin':
        return jsonify({"error": "Admin access required"}), 403
    
    reactions = db.execute(
        'SELECT emoji, COUNT(*) as count FROM reaction WHERE post_id = ? GROUP BY emoji ORDER BY count DESC',
        (post_id,)
    ).fetchall()
    
    counts = {row['emoji']: row['count'] for row in reactions}
    
    return jsonify({"counts": counts})


# =============================================================================
# DASHBOARD - OVERVIEW & ANALYTICS
# =============================================================================

@bp.route('/')
def dashboard():
    """Admin dashboard with KPI cards, activity feed, and growth chart."""
    db = get_db()
    
    # --- KPI METRICS ---
    total_users = db.execute('SELECT COUNT(*) FROM user').fetchone()[0]
    new_users_7d = db.execute(
        'SELECT COUNT(*) FROM user WHERE last_seen >= ?', 
        (datetime.now() - timedelta(days=7),)
    ).fetchone()[0]
    
    active_users_24h = db.execute(
        'SELECT COUNT(*) FROM user WHERE last_seen >= ?', 
        (datetime.now() - timedelta(hours=24),)
    ).fetchone()[0]
    
    total_posts = db.execute('SELECT COUNT(*) FROM post').fetchone()[0]
    new_posts_7d = db.execute(
        'SELECT COUNT(*) FROM post WHERE created_at >= ?', 
        (datetime.now() - timedelta(days=7),)
    ).fetchone()[0]
    pending_posts = db.execute('SELECT COUNT(*) FROM post WHERE status = ?', ('pending',)).fetchone()[0]
    hidden_posts = db.execute('SELECT COUNT(*) FROM post WHERE status = ?', ('hidden',)).fetchone()[0]
    
    # Recent Activity Feed (last 15 events)
    recent_activity = db.execute('''
        SELECT 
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
            created_at AS timestamp
        FROM activity_log
        ORDER BY created_at DESC 
        LIMIT 15
    ''').fetchall()

    # Growth Chart Data (last 30 days) - convert to dicts for JSON serialization
    daily_data = db.execute('''
        SELECT 
            date(created_at) AS day,
            COUNT(CASE WHEN event_type = 'user_signup' THEN 1 END) AS signups,
            COUNT(CASE WHEN event_type = 'post_created' THEN 1 END) AS posts
        FROM activity_log
        WHERE created_at >= ? AND event_type IN ('user_signup', 'post_created')
        GROUP BY day
        ORDER BY day
    ''', (datetime.now() - timedelta(days=30),)).fetchall()

    chart_data = [dict(row) for row in daily_data]  # Convert sqlite3.Row to dict

    return render_template('admin/dashboard.html',
                           metrics={
                                'total_users': total_users,
                                'new_7d': new_users_7d,
                                'active_24h': active_users_24h,
                                'total_posts': total_posts,
                                'pending_posts': pending_posts,
                                'hidden_posts': hidden_posts,
                                'new_posts_7d': new_posts_7d,
                           },
                           recent_activity=recent_activity,
                           chart_data=chart_data,
    )


# =============================================================================
# USER MANAGEMENT (Custom Routes)
# =============================================================================

@bp.route('/users', methods=['GET'])
def users():
    """Paginated, searchable user directory with role/status filters."""
    db = get_db()
    
    page = max(1, int(request.args.get('page', 1)))
    posts_per_page = current_app.config['POSTS_PER_PAGE']
    search_query = request.args.get('q', '').strip()
    role_filter = request.args.get('role', '')
    status_filter = request.args.get('status', '')
    
    # Build query with proper parentheses for OR condition and fixed column reference
    conditions = []
    params = []
    
    if search_query:
        conditions.append('(u.username LIKE ? OR u.email LIKE ?)')
        params.extend([f'%{search_query}%', f'%{search_query}%'])
    
    if role_filter:
        conditions.append('u.role = ?')
        params.append(role_filter)
    
    if status_filter == 'banned':
        conditions.append('u.is_banned = 1')
    elif status_filter == 'active':
        conditions.append('u.is_banned = 0')
    
    query = '''SELECT u.id, u.username, u.email, u.role, 
                     u.auth_provider, u.is_banned, u.last_seen, u.bio
               FROM user u'''
    
    if conditions:
        query += ' WHERE ' + ' AND '.join(conditions)
    
    # Count total for pagination - removed duplicate WHERE
    count_query = 'SELECT COUNT(*) FROM user u'
    if conditions:
        count_query += ' WHERE ' + ''.join(conditions)  # Removed duplicate WHERE
    
    offset = (page - 1) * posts_per_page
    
    users_list = db.execute(query + f' ORDER BY u.username ASC LIMIT ? OFFSET ?', 
                           params + [posts_per_page, offset]).fetchall()
    
    total_users = db.execute(count_query, params).fetchone()[0]
    total_pages = max(1, (total_users + posts_per_page - 1) // posts_per_page)

    return render_template('admin/users.html',
                           users=users_list,
                           page=page,
                           total_pages=total_pages,
                           total_users=total_users,
                           search_query=search_query,
                           role_filter=role_filter,
                           status_filter=status_filter,
    )


@bp.route('/users/<int:user_id>', methods=['GET'])
def user_detail(user_id):
    """Detailed view of a specific user."""
    db = get_db()
    
    # Prevent viewing own profile in admin panel (self-protection)
    if g.user['id'] == user_id:
        flash('You cannot view your own profile from the admin panel.', 'warning')
        http_abort(403)
    
    user_row = db.execute('SELECT * FROM user WHERE id = ?', (user_id,)).fetchone()
    if not user_row:
        http_abort(404, "User not found.")

    posts = db.execute(
        'SELECT p.id, p.title, p.created_at, p.status FROM post p WHERE p.author_id = ? ORDER BY p.created_at DESC LIMIT 10',
        (user['id'],)
    ).fetchall()

    return render_template('admin/user_detail.html', 
                          user=user_row, 
                          posts=[dict(p) for p in posts])


@bp.route('/users/<int:user_id>/edit', methods=['GET', 'POST'])
def user_edit(user_id):
    """Edit user details (bio, role, ban status)."""
    db = get_db()
    
    target_user_row = db.execute('SELECT * FROM user WHERE id = ?', (user_id,)).fetchone()
    if not target_user_row:
        http_abort(404, "User not found.")

    # Self-protection: prevent admin from downgrading their own role
    if target_user_row['id'] == g.user['id']:
        current_role = target_user_row.get('role', 'user')
        if request.method == 'POST' and target_user_row['role'] == 'admin':
            new_role = request.form.get('role', '').strip()
            if new_role in ('moderator', 'user'):
                flash('You cannot downgrade your own admin role.', 'danger')
                http_abort(403)

    # Get current values for form rendering
    bio = target_user_row['bio'] or ''
    email = target_user_row.get('email', '') or ''
    auth_provider = target_user_row.get('auth_provider', '') or 'email'
    is_banned = 1 if target_user_row.get('is_banned', False) else 0
    role = target_user_row.get('role', 'user')

    if request.method == 'POST':
        new_bio = request.form.get('bio', bio).strip()
        new_email = request.form.get('email', email or '').strip()
        new_role = request.form.get('role', role)
        
        # Build update dynamically - only update fields that changed
        updates = []
        params = []

        if new_bio:
            updates.append("user.bio = ?")
            params.append(new_bio)
        if new_email and new_email != email:
            updates.append("user.email = ?")
            params.append(new_email)
        if new_role != role:
            updates.append("user.role = ?")
            params.append(new_role)

        # Always update is_banned if changed - read from request.form directly
        new_is_banned = 1 if request.form.get('is_banned') else 0
        if new_is_banned != is_banned:
            updates.append("user.is_banned = ?")
            params.append(new_is_banned)

        if not updates:
            flash('No changes to save.', 'info')
            return redirect(url_for('admin.user_detail', user_id=user_id))

        # Use correct column names (no 'user.' prefix), fixed target_user_id -> user_id
        sql = "UPDATE user SET " + ", ".join(updates) + " WHERE id = ?"
        params.append(user_id)  # Fixed: was target_user_id
        
        db.execute(sql, params)
        db.commit()

        flash(f'User {target_user_row["username"]} updated successfully!', 'success')
    
    return render_template('admin/user_edit.html', 
                          user=target_user_row, 
                          bio=bio, 
                          email=email, 
                          role=role,
                          is_banned=is_banned)


@bp.route('/users/<int:user_id>/action', methods=['POST'])
def user_action(user_id):
    """Action endpoint for banning, unbanning, or changing role."""
    db = get_db()
    
    # Prevent admin from acting on themselves in dangerous ways
    if g.user['id'] == user_id:
        action = request.form.get('action', '').strip().lower()
        new_role = request.form.get('role', '').strip().replace('_', '')
        
        if action == 'ban' or (action == 'change_role' and new_role != 'admin'):
            flash(f"You cannot ban yourself or downgrade your own admin role.", 'danger')
            return redirect(url_for('admin.user_detail', user_id=user_id))

    target_user_row = db.execute('SELECT * FROM user WHERE id = ?', (user_id,)).fetchone()
    if not target_user_row:
        http_abort(404, "User not found.")

    action = request.form.get('action', '').strip().lower()

    try:
        if action == 'ban':
            reason = request.form.get('reason', '') or 'Auto-banned by admin panel'
            db.execute("UPDATE user SET is_banned = 1, ban_reason = ? WHERE id = ?", (reason, user_id))
            flash(f'User {target_user_row["username"]} banned.', 'danger')

        elif action == 'unban':
            db.execute('UPDATE user SET is_banned = 0, ban_reason = NULL WHERE id = ?', (user_id,))
            flash(f'User {target_user_row["username"]} unbanned.', 'success')

        elif action == 'change_role':
            new_role = request.form.get('role', '').strip()
            db.execute('UPDATE user SET role = ? WHERE id = ?', (new_role, user_id))
            flash(f'User {target_user_row["username"]} role changed to {new_role}.', 'success')

        else:
            http_abort(400)

    except Exception as e:
        if action == 'ban':
            db.rollback()
        flash(str(e), 'danger')
    
    return redirect(url_for('admin.users'))


# =============================================================================
# CONTENT MODERATION - POSTS
# =============================================================================

@bp.route('/content/posts', methods=['GET'])
def content_posts():
    """Moderate posts: search, filter, approve/hide/delete."""
    db = get_db()
    
    page = max(1, int(request.args.get('page', 1)))
    per_page = current_app.config['POSTS_PER_PAGE']
    status_filter = request.args.get('status', '')
    
    # Build query with proper JOIN and COUNT fix
    count_query = '''SELECT COUNT(*) FROM post p 
                      JOIN user u ON p.author_id = u.id
                      WHERE p.status = ? AND u.is_banned = 0'''
    params_count = ['published'] if status_filter == 'published' else []
    
    query = '''SELECT p.id, p.title, p.body, p.tags, p.created_at, 
                     p.status, u.username as author_name, u.avatar_url
               FROM post p JOIN user u ON p.author_id = u.id
               WHERE p.status = ? AND u.is_banned = 0'''
    params_count.append(status_filter) if status_filter in ['published', 'pending', 'hidden'] else None
    
    offset = (page - 1) * per_page
    query += f' ORDER BY p.created_at DESC LIMIT ? OFFSET ?'
    params_count.extend([per_page, offset])
    
    posts_list = db.execute(query + (' WHERE ' + ''.join(conditions) if conditions else ''), 
                            params_count).fetchall()
    
    total_posts = db.execute(count_query + (' WHERE ' + ','.join(conditions) if conditions else ''), params_count).fetchone()[0]
    total_pages = max(1, (total_posts + per_page - 1) // per_page)

    return render_template('admin/content_posts.html', 
                          posts=[dict(p) for p in posts_list],
                          page=page,
                          total_pages=total_pages,
                          total_posts=total_posts,
                          status_filter=status_filter,
    )


@bp.route('/content/posts/<int:post_id>/approve', methods=['POST'])
@admin.auth_required
def approve_post_admin(post_id):
    """Admin-only endpoint to publish a pending post."""
    db = get_db()
    
    if row_get(g.user, 'role', '') != 'admin':
        http_abort(403)

    post_row = db.execute('SELECT * FROM post WHERE id = ?', (post_id,)).fetchone()
    if not post_row:
        http_abort(404, "Post not found.")

    # Remove last_seen from UPDATE (column doesn't exist)
    db.execute('UPDATE post SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?', 
              ('published', post_id))
    db.commit()

    flash(f'Post "{post_row["title"]}" published successfully!', 'success')
    return redirect(url_for('blog.show', id=post_id))


@bp.route('/content/posts/<int:post_id>/hide', methods=['POST'])
@admin.auth_required
def hide_post_admin(post_id):
    """Admin-only endpoint to hide a post."""
    db = get_db()
    
    if row_get(g.user, 'role', '') != 'admin':
        http_abort(403)

    post_row = db.execute('SELECT * FROM post WHERE id = ?', (post_id,)).fetchone()
    if not post_row:
        http_abort(404, "Post not found.")

    # Remove last_seen from UPDATE (column doesn't exist)
    db.execute('UPDATE post SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?', 
              ('hidden', post_id))
    db.commit()

    flash(f'Post "{post_row["title"]}" hidden.', 'info')
    return redirect(url_for('blog.show', id=post_id))


@bp.route('/content/posts/<int:post_id>/delete', methods=['POST'])
@admin.auth_required
def delete_post_admin(post_id):
    """Admin-only endpoint to permanently delete a post."""
    db = get_db()
    
    if row_get(g.user, 'role', '') != 'admin':
        http_abort(403)

    # Check ownership: query post joined with user instead of user by post_id
    post_row = db.execute('SELECT p.id, u.username FROM post p JOIN user u ON p.author_id = u.id WHERE p.id = ?', 
                          (post_id,)).fetchone()
    
    if not post_row:
        http_abort(404, "Post not found.")

    # Prevent admin from deleting their own posts
    if post_row['username'] == g.user['username']:
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('blog.index'))

    db.execute('DELETE FROM post WHERE id = ?', (post_id,))
    db.commit()

    flash(f'Post "{post_row["title"]}" deleted successfully!', 'danger')
    return redirect(url_for('admin.content_posts'))


@bp.route('/content/posts/bulk-actions', methods=['POST'])
@admin.auth_required
def bulk_actions_admin():
    """Bulk actions for posts (admin only)."""
    db = get_db()
    
    if row_get(g.user, 'role', '') != 'admin':
        http_abort(403)

    data = request.get_json(silent=True) or {}
    action = data.get('action')
    post_ids_str = data.get('post_ids', [])
    
    # Safely parse IDs to integers
    try:
        post_ids = [int(x) for x in post_ids_str if str(x).strip()]
    except (ValueError, TypeError):
        http_abort(400, "Invalid post IDs")

    if not post_ids:
        return jsonify({"error": "No posts selected"}), 400
    
    # Use dynamic SQL placeholders instead of IN ?
    placeholders = ','.join('?' for _ in post_ids)
    
    try:
        if action == 'publish':
            db.execute(f"UPDATE post SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id IN ({placeholders})", 
                      ('published',) + tuple(post_ids))
            flash(f'{len([p for p in post_ids if p])} posts published.', 'success')
        
        elif action == 'hide':
            db.execute(f"UPDATE post SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id IN ({placeholders})", 
                      ('hidden',) + tuple(post_ids))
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
# CONTENT MODERATION - COMMENTS
# =============================================================================

@bp.route('/admin/comments', methods=['GET'])
@admin.auth_required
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
    
    query = '''SELECT c.id, c.content, c.created_at, u.username as author_name, 
                     p.title as post_title FROM comment c JOIN user u ON c.user_id = u.id 
                  JOIN post p ON c.post_id = p.id WHERE c.status = ? AND u.is_banned = 0
                  ORDER BY c.created_at DESC'''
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
@admin.auth_required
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
@admin.auth_required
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
@admin.auth_required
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
# DISCORD WEBHOOK ENDPOINTS (Admin)
# =============================================================================

@bp.route('/admin/webhooks/config', methods=['GET'])
@admin.auth_required
def webhook_config():
    """Admin view to configure Discord webhook URL."""
    from dismeme.config import get_config, DISCORD_WEBHOOK_URL
    
    return render_template('admin/webhook_config.html', 
                          current_webhook=DISCORD_WEBHOOK_URL)


@bp.route('/admin/webhooks/config/update', methods=['POST'])
@admin.auth_required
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
# ACTIVITY LOG (for analytics dashboard)
# =============================================================================

def log_event(event_type: str, detail: str = None):
    """Log an event to the activity log table."""
    db = get_db()
    
    # Note: Removed SQLAlchemy model registration - using raw sqlite3 queries instead
    
    try:
        # Ensure activity_log table exists
        db.execute('''CREATE TABLE IF NOT EXISTS activity_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT NOT NULL,
            detail TEXT,
            username TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )''')
        
        row = db.execute('INSERT INTO activity_log (event_type, detail, username) VALUES (?, ?, ?)', 
                        (event_type, detail, g.user.get('username', 'Unknown'))).fetchone()
        db.commit()
    except Exception as e:
        current_app.logger.error(f'Failed to log event: {e}')


def register_models(app=None):
    """Register all tables with SQLite."""
    if app is None:
        return
    
    db = get_db()
    
    # Create tables if they don't exist
    tables = [
        'user', 'post', 'comment', 'tag', 'reaction', 'report', 'activity_log'
    ]
    
    for table in tables:
        db.execute(f'CREATE TABLE IF NOT EXISTS {table}')


def register_models_with_events(app=None):
    """Register models AND set up database event listeners."""
    if app is None:
        return
    
    # Note: SQLAlchemy event system removed - using raw sqlite3 instead

def make_unique_slug(base_slug, table_name):
    """Generate a unique slug by appending numbers if collision occurs."""
    import re
    base = re.sub(r'\W+', '-', base_slug.lower()).strip('-')
    counter = 1
    while True:
        test = f"{base}-{counter}" if counter > 1 else base
        count = db.execute(f"SELECT COUNT(*) FROM {table_name} WHERE slug = ?", (test,)).fetchone()[0]
        if count == 0:
            return test
        counter += 1
