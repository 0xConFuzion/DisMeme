"""
Admin Panel - Full-Featured Management Dashboard for DisMeme.

Features:
- User Management (search, filter, role assignment, ban/unban, edit/delete)
- Content Moderation (posts/comments with approve/hide/edit/delete)
- Site Analytics (KPI cards, activity feed, growth chart)
- Security guards (admin-only access, self-protection against banning oneself/demoting admin role)

Security Measures:
1. Route & API Protection: Verify that both frontend routes (/admin/*) and backend API endpoints check for an authenticated user with an admin role. Redirect unauthorized users to / or /login and return 403 Forbidden on unauthorized API calls.
2. Self-Protection Guardrails: Prevent admins from accidentally banning themselves or demoting their own admin role.
"""

import os
from datetime import datetime, timedelta
from functools import wraps
from flask import (
    Blueprint, render_template, g, redirect, url_for, request, 
    flash, current_app, abort, make_response, jsonify
)
from werkzeug.utils import secure_filename
from dismeme.db import get_db, close_db

bp = Blueprint('admin', __name__, url_prefix='/admin')
POSTS_PER_PAGE = 9


# ============================================================================
# SECURITY MIDDLEWARE & ROUTE PROTECTION
# ============================================================================

@bp.before_request
def admin_auth_required():
    """Verify that the current user is an administrator."""
    if g.user is None:
        flash('Please log in to access the admin panel.', 'warning')
        return redirect(url_for('auth.login'))
    
    # Check if user has admin role
    if not hasattr(g.user, 'role') or g.user.get('role', '') != 'admin':
        flash('Access denied: You must be an administrator.', 'danger')
        abort(403)

@bp.before_request
def admin_self_protection():
    """Prevent admins from banning themselves or downgrading their own admin role."""
    if g.user is None:
        return
    
    # Check if the action is attempting to ban the admin themselves
    if request.route and '/users/' in request.route:
        user_id = request.args.get('id', '').strip()
        if user_id == str(g.user['id']):
            flash('You cannot ban yourself.', 'danger')
            abort(403)
    
    # Check if the action is attempting to downgrade admin role (admin -> moderator/user)
    if request.route and '/users/' in request.route:
        user_id = request.args.get('id', '').strip()
        new_role = request.form.get('role') or request.args.get('role')
        
        if user_id == str(g.user['id']):
            # Check if role is being downgraded from admin
            current_roles = ['admin']  # Admin can only stay admin, not downgrade
            if new_role and new_role in ('moderator', 'user'):
                flash('You cannot downgrade your own admin role.', 'danger')
                abort(403)


# ============================================================================
# DASHBOARD - OVERVIEW & ANALYTICS
# ============================================================================

@bp.route('/')
def dashboard():
    """Admin dashboard with KPI cards, activity feed, and growth chart."""
    db = get_db()
    
    # --- KPI METRICS ---
    total_users = db.execute('SELECT COUNT(*) FROM user').fetchone()[0]
    new_users_7d = db.execute(
        'SELECT COUNT(*) FROM user WHERE last_active_at >= ?',
        (datetime.now() - timedelta(days=7),)
    ).fetchone()[0]
    
    active_users_24h = db.execute(
        'SELECT COUNT(*) FROM user WHERE last_active_at >= ?',
        (datetime.now() - timedelta(hours=24),)
    ).fetchone()[0]
    
    total_posts = db.execute('SELECT COUNT(*) FROM post').fetchone()[0]
    new_posts_7d = db.execute(
        'SELECT COUNT(*) FROM post WHERE created >= ?',
        (datetime.now() - timedelta(days=7),)
    ).fetchone()[0]
    
    # Recent activity feed (last 15 events)
    recent_activity = db.execute('''
        SELECT 
            CASE WHEN event_type = 'user_signup' THEN 'New User'
                 WHEN event_type = 'post_created' THEN 'Post Created'
                 WHEN event_type = 'comment_added' THEN 'Comment Added'
                 WHEN event_type = 'post_approved' THEN 'Post Approved'
                 WHEN event_type = 'post_hidden' THEN 'Post Hidden'
                 WHEN event_type = 'user_banned' THEN 'User Banned'
                 ELSE 'System Action'
            END AS action,
            CASE 
                WHEN event_type IN ('user_signup', 'comment_added') THEN username
                WHEN event_type IN ('post_created', 'post_approved', 'post_hidden') THEN title
                ELSE 'System'
            END AS detail,
            created_at AS timestamp
        FROM activity_log
        ORDER BY created_at DESC
        LIMIT 15
    ''').fetchall()
    
    # Growth chart data (last 30 days) - daily signups and posts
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
    
    # Sort data for charting (ensure consecutive days)
    chart_data = sorted(daily_data, key=lambda x: x[0])
    
    return render_template(
        'admin/dashboard.html',
        total_users=total_users,
        new_users_7d=new_users_7d,
        active_users_24h=active_users_24h,
        total_posts=total_posts,
        new_posts_7d=new_posts_7d,
        recent_activity=recent_activity,
        chart_data=chart_data,
    )


# ============================================================================
# USER MANAGEMENT
# ============================================================================

@bp.route('/users')
def users():
    """Paginated, searchable user directory with role/status filters."""
    db = get_db()
    
    # Search query (username or email)
    search_query = request.args.get('q', '').strip()
    
    # Filter by role
    role_filter = request.args.get('role', '')
    
    # Filter by status (active/banned)
    status_filter = request.args.get('status', '')  # active, banned
    
    # Build query
    query = 'SELECT u.id, u.username, u.email, u.role, u.auth_provider, u.is_banned, u.last_active_at, u.bio FROM user u'
    
    conditions = []
    params = []
    
    if search_query:
        conditions.append('u.username LIKE ? OR u.email LIKE ?')
        params.extend([f'%{search_query}%', f'%{search_query}%'])
    
    if role_filter:
        conditions.append('u.role = ?')
        params.append(role_filter)
    
    if status_filter == 'banned':
        conditions.append('u.is_banned = 1')
    elif status_filter == 'active':
        conditions.append('u.is_banned = 0')
    
    if conditions:
        query += ' WHERE ' + ' AND '.join(conditions)
    
    # Count total for pagination
    count_query = 'SELECT COUNT(*) FROM user u'
    if conditions:
        count_query += ' WHERE ' + ' AND '.join(conditions)
    total_users = db.execute(count_query, params).fetchone()[0]
    
    # Fetch users with pagination
    offset = (page - 1) * POSTS_PER_PAGE
    query += f' ORDER BY u.username ASC LIMIT ? OFFSET ?'
    params.extend([POSTS_PER_PAGE, offset])
    
    users_list = db.execute(query, params).fetchall()
    
    total_pages = max(1, (total_users + POSTS_PER_PAGE - 1) // POSTS_PER_PAGE)
    
    return render_template(
        'admin/users.html',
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
    
    # Prevent viewing one's own profile in admin panel (self-protection)
    if g.user['id'] == user_id:
        flash('You cannot view your own profile from the admin panel.', 'warning')
        abort(403)
    
    user = db.execute('SELECT * FROM user WHERE id = ?', (user_id,)).fetchone()
    if not user:
        abort(404, "User not found.")
    
    posts = db.execute(
        'SELECT p.id, p.title, p.created, p.status FROM post p WHERE p.author_id = ? ORDER BY p.created DESC LIMIT 10',
        (user['id'],)
    ).fetchall()
    
    return render_template('admin/user_detail.html', user=user, posts=posts)


@bp.route('/users/<int:user_id>/edit', methods=['GET', 'POST'])
def user_edit(user_id):
    """Edit user details (bio, role, ban status)."""
    db = get_db()
    
    admin_user_id = g.user['id']
    target_user = db.execute('SELECT * FROM user WHERE id = ?', (user_id,)).fetchone()
    
    if not target_user:
        abort(404, "User not found.")
    
    # Self-protection: prevent downgrading admin role
    if target_user['id'] == admin_user_id and target_user.get('role', 'user') == 'admin':
        current_role = target_user['role']
        
        # Check if user is trying to downgrade from admin
        if request.method == 'POST':
            new_role = request.form.get('role', '')
            if new_role in ('moderator', 'user'):
                flash('You cannot downgrade your own admin role.', 'danger')
                return redirect(url_for('admin.users'))
    
    # Get current values for form
    bio = target_user['bio'] or ''
    email = target_user['email'] or ''
    auth_provider = target_user.get('auth_provider', '') or 'email'
    is_banned = 1 if target_user.get('is_banned', False) else 0
    role = target_user.get('role', 'user')
    
    if request.method == 'POST':
        new_bio = request.form.get('bio', bio)
        new_email = request.form.get('email', email) or ''
        new_role = request.form.get('role', role)
        
        # Update user
        updates = []
        update_params = []
        
        if new_bio:
            updates.append("user.bio = ?")
            update_params.append(new_bio)
        if new_email:
            updates.append("user.email = ?")
            update_params.append(new_email)
        if role != target_user.get('role', 'user'):
            updates.append("user.role = ?")
            update_params.append(role)
        
        if is_banned != target_user.get('is_banned', False):
            updates.append("user.is_banned = ?")
            update_params.append(1 if is_banned else 0)
        
        update_params.append(target_user_id)
        
        sql = 'UPDATE user SET ' + ', '.join(updates) + ' WHERE id = ?'
        db.execute(sql, update_params)
        db.commit()
        
        flash(f'User {target_user["username"]} updated successfully.', 'success')
    
    return render_template('admin/user_edit.html', 
                          user=target_user, 
                          bio=bio, 
                          email=email, 
                          role=role,
                          is_banned=is_banned)


@bp.route('/users/<int:user_id>/action', methods=['POST'])
def user_action(user_id):
    """Action endpoint for banning, unbanning, or changing role."""
    db = get_db()
    
    admin_user_id = g.user['id']
    action_type = request.form.get('action')  # ban, unban, change_role
    
    if action_type == 'ban':
        reason = request.form.get('reason', '')
        
        # Self-protection: cannot ban oneself
        if user_id == admin_user_id:
            flash('You cannot ban yourself.', 'danger')
            return redirect(url_for('admin.users'))
        
        db.execute(
            'UPDATE user SET is_banned = 1, ban_reason = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?',
            (reason if reason else None, user_id)
        )
        db.commit()
        flash(f'User {db.execute("SELECT username FROM user WHERE id=?", (user_id,)).fetchone()["username"]} banned.', 'success')
    
    elif action_type == 'unban':
        # Self-protection: cannot unban oneself
        if user_id == admin_user_id:
            flash('You cannot unban yourself. Only the system administrator can do this.', 'danger')
            return redirect(url_for('admin.users'))
        
        db.execute(
            'UPDATE user SET is_banned = 0, ban_reason = NULL, last_active_at = CURRENT_TIMESTAMP WHERE id = ?',
            (user_id,)
        )
        db.commit()
        flash(f'User {db.execute("SELECT username FROM user WHERE id=?", (user_id,)).fetchone()["username"]} unbanned.', 'success')
    
    elif action_type == 'change_role':
        new_role = request.form.get('new_role')
        
        # Self-protection: cannot downgrade admin role
        if user_id == admin_user_id and target_role in ('moderator', 'user'):
            flash('You cannot downgrade your own admin role.', 'danger')
            return redirect(url_for('admin.users'))
        
        db.execute(
            'UPDATE user SET role = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?',
            (new_role, user_id)
        )
        db.commit()
        flash(f'User {db.execute("SELECT username FROM user WHERE id=?", (user_id,)).fetchone()["username"]} role changed to {new_role}.', 'success')
    
    return redirect(url_for('admin.users'))


# ============================================================================
# CONTENT MODERATION - POSTS
# ============================================================================

@bp.route('/content/posts')
def content_posts():
    """Tabbed view: Posts management with search, filter, and moderation actions."""
    db = get_db()
    
    page = max(1, int(request.args.get('page', 1)))
    per_page = POSTS_PER_PAGE
    
    # Filter by status (published, pending, hidden)
    status_filter = request.args.get('status', '')
    
    # Search by title or body
    search_query = request.args.get('q', '').strip()
    
    # Build query
    query = 'SELECT p.id, p.title, p.body, p.tags, p.status, p.created, p.likes, p.dislikes FROM post p JOIN user u ON p.author_id = u.id'
    
    conditions = []
    params = []
    
    if status_filter:
        conditions.append('p.status = ?')
        params.append(status_filter)
    
    if search_query:
        conditions.append('(p.title LIKE ? OR p.body LIKE ?)')
        params.extend([f'%{search_query}%', f'%{search_query}%'])
    
    if conditions:
        query += ' WHERE ' + ' AND '.join(conditions)
    
    # Count for pagination
    count_query = 'SELECT COUNT(*) FROM post p'
    if conditions:
        count_query += ' WHERE ' + ' AND '.join(conditions)
    total_posts = db.execute(count_query, params).fetchone()[0]
    
    # Fetch posts with pagination
    offset = (page - 1) * per_page
    query += f' ORDER BY p.created DESC LIMIT ? OFFSET ?'
    params.extend([per_page, offset])
    
    posts_list = db.execute(query, params).fetchall()
    
    total_pages = max(1, (total_posts + per_page - 1) // per_page)
    
    return render_template(
        'admin/content/posts.html',
        posts=posts_list,
        page=page,
        total_pages=total_pages,
        total_posts=total_posts,
        status_filter=status_filter,
        search_query=search_query,
    )


@bp.route('/content/posts/<int:post_id>/moderate', methods=['POST'])
def post_moderate(post_id):
    """Moderate a specific post (approve/hide/delete)."""
    db = get_db()
    
    action = request.form.get('action')  # approve, hide, delete
    
    # Get current post and author
    post = db.execute('SELECT * FROM post WHERE id = ?', (post_id,)).fetchone()
    if not post:
        abort(404, "Post not found.")
    
    owner_user = db.execute('SELECT * FROM user WHERE id = ?', (post['author_id'],)).fetchone()
    
    # Self-protection: cannot delete own posts via admin panel
    if action == 'delete' and post['author_id'] == g.user['id']:
        flash('You cannot delete your own post from admin panel. Use the regular interface.', 'warning')
        return redirect(url_for('admin.content_posts'))
    
    # Perform moderation action
    if action == 'approve':
        db.execute(
            'UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?',
            ('published', post_id)
        )
        flash(f'Post "{post["title"]}" approved.', 'success')
    
    elif action == 'hide':
        db.execute(
            'UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?',
            ('hidden', post_id)
        )
        flash(f'Post "{post["title"]}" hidden.', 'success')
    
    elif action == 'delete':
        # Soft delete - mark as hidden and remove from active feed
        db.execute(
            'DELETE FROM post WHERE id = ?', (post_id,)
        )
        flash(f'Post "{post["title"]}" permanently deleted.', 'success')
    
    db.commit()
    return redirect(url_for('admin.content_posts'))


@bp.route('/content/posts/<int:post_id>/edit', methods=['GET', 'POST'])
def edit_post(post_id):
    """Edit a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can edit posts.', 'danger')
        return redirect(url_for('admin.content_posts'))
    
    db = get_db()
    post = db.execute('SELECT * FROM post WHERE id = ?', (post_id,)).fetchone()
    
    if not post:
        abort(404, "Post not found.")
    
    if request.method == 'POST':
        title = request.form['title'] or post['title']
        body = request.form.get('body', '')
        tags = request.form.get('tags', '')
        
        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ? WHERE id = ?",
            (title, body, tags, post_id)
        )
        db.commit()
        
        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('admin.content_posts'))
    
    return render_template('blog/update.html', post=post)


@bp.route('/content/posts/<int:post_id>/delete', methods=['GET', 'POST'])
def delete_post(post_id):
    """Delete a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can delete posts.', 'danger')
        return redirect(url_for('admin.content_posts'))
    
    db = get_db()
    
    # Check post ownership
    owner_user = db.execute('SELECT * FROM user WHERE id = ?', (post_id,)).fetchone()
    if not owner_user:
        abort(404, "Post not found.")
    
    # Prevent admin from deleting own posts
    if owner_user['username'] == g.user.get('username'):
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('admin.content_posts'))
    
    db.execute('DELETE FROM post WHERE id = ?', (post_id,))
    db.commit()
    
    flash(f'Post "{owner_user["username"]}"s post deleted successfully!', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/content/posts/<int:post_id>/approve', methods=['POST'])
def approve_post(post_id):
    """Approve a pending post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can approve posts.', 'danger')
        return redirect(url_for('admin.content_posts'))
    
    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('published', post_id)
    )
    db.commit()
    
    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (post_id,)).fetchone()["title"]}" approved.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/content/posts/<int:post_id>/hide', methods=['POST'])
def hide_post(post_id):
    """Hide a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can hide posts.', 'danger')
        return redirect(url_for('admin.content_posts'))
    
    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('hidden', post_id)
    )
    db.commit()
    
    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (post_id,)).fetchone()["title"]}" hidden.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/content/posts/<int:post_id>/update_status', methods=['POST'])
def update_post_status(post_id):
    """Update a post status (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can change post status.', 'danger')
        return redirect(url_for('admin.content_posts'))
    
    db = get_db()
    
    new_status = request.form.get('status') or request.args.get('status')
    
    if not new_status:
        flash('No status provided.', 'warning')
        return redirect(url_for('admin.content_posts'))
    
    valid_statuses = ['published', 'pending', 'hidden']
    if new_status not in valid_statuses:
        flash(f'Invalid status: {new_status}', 'danger')
        return redirect(url_for('admin.content_posts'))
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        (new_status, post_id)
    )
    db.commit()
    
    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (post_id,)).fetchone()["title"]}" status changed to {new_status}.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/content/posts/bulk-delete', methods=['POST'])
def bulk_delete_posts():
    """Bulk delete selected posts."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can perform bulk actions.', 'danger')
        return redirect(url_for('admin.content_posts'))
    
    db = get_db()
    post_ids = request.form.getlist('post_ids')
    
    if not post_ids:
        flash('No posts selected for deletion.', 'warning')
        return redirect(url_for('admin.content_posts'))
    
    # Check ownership before bulk delete
    owners = db.execute(
        'SELECT u.username FROM user u JOIN post p ON p.author_id = u.id WHERE p.id IN (?)',
        (','.join([str(pid) for pid in post_ids]),)
    ).fetchall()
    
    admin_username = g.user.get('username')
    
    # Check if any of the posts belong to the admin
    admin_post_ids = [pid for _, username in owners if username == admin_username]
    if admin_post_ids:
        flash(f'Cannot delete posts owned by yourself. Post IDs: {", ".join(map(str, admin_post_ids))}. Delete them via blog interface.', 'warning')
        return redirect(url_for('admin.content_posts'))
    
    # Perform bulk delete
    placeholders = ','.join(['?'] * len(post_ids))
    db.execute(f'DELETE FROM post WHERE id IN ({placeholders})', post_ids)
    db.commit()
    
    flash(f'{len(post_ids)} posts deleted successfully!', 'success')
    return redirect(url_for('admin.content_posts'))


# ============================================================================
# CONTENT MODERATION - COMMENTS (placeholder structure for future enhancement)
# ============================================================================

@bp.route('/content/comments', methods=['GET'])
def content_comments():
    """Comments management page (future enhancement)."""
    flash('Comments moderation module coming soon. This feature will allow admins to manage and moderate comments on posts.', 'info')
    return redirect(url_for('admin.content_posts'))


# ============================================================================
# ADMIN DASHBOARD - QUICK LINKS TO OTHER PANELS
# ============================================================================

@bp.route('/users')
def users():
    """User directory with search, filters, and actions."""
    db = get_db()
    
    page = max(1, int(request.args.get('page', 1)))
    per_page = POSTS_PER_PAGE
    
    # Search by username or email
    search_query = request.args.get('q', '').strip()
    
    # Filter by role
    role_filter = request.args.get('role', '')
    
    # Filter by status (active/banned)
    status_filter = request.args.get('status', '')  # active, banned
    
    query = 'SELECT u.id, u.username, u.email, u.role, u.auth_provider, u.is_banned, u.last_active_at FROM user u'
    
    conditions = []
    params = []
    
    if search_query:
        conditions.append('u.username LIKE ? OR u.email LIKE ?')
        params.extend([f'%{search_query}%', f'%{search_query}%'])
    
    if role_filter:
        conditions.append('u.role = ?')
        params.append(role_filter)
    
    if status_filter == 'banned':
        conditions.append('u.is_banned = 1')
    elif status_filter == 'active':
        conditions.append('u.is_banned = 0')
    
    if conditions:
        query += ' WHERE ' + ' AND '.join(conditions)
    
    # Count for pagination
    count_query = 'SELECT COUNT(*) FROM user u'
    if conditions:
        count_query += ' WHERE ' + ' AND '.join(conditions)
    total_users = db.execute(count_query, params).fetchone()[0]
    
    offset = (page - 1) * per_page
    query += f' ORDER BY u.username ASC LIMIT ? OFFSET ?'
    params.extend([per_page, offset])
    
    users_list = db.execute(query, params).fetchall()
    
    total_pages = max(1, (total_users + per_page - 1) // per_page)
    
    return render_template(
        'admin/users.html',
        users=users_list,
        page=page,
        total_pages=total_pages,
        total_users=total_users,
        search_query=search_query,
        role_filter=role_filter,
        status_filter=status_filter,
    )


@bp.route('/content/posts')
def content_posts():
    """Posts management with moderation."""
    db = get_db()
    
    page = max(1, int(request.args.get('page', 1)))
    per_page = POSTS_PER_PAGE
    
    status_filter = request.args.get('status', '')
    search_query = request.args.get('q', '').strip()
    
    query = 'SELECT p.id, p.title, p.body, p.tags, p.status, p.created, p.likes, p.dislikes FROM post p JOIN user u ON p.author_id = u.id'
    
    conditions = []
    params = []
    
    if status_filter:
        conditions.append('p.status = ?')
        params.append(status_filter)
    
    if search_query:
        conditions.append('(p.title LIKE ? OR p.body LIKE ?)')
        params.extend([f'%{search_query}%', f'%{search_query}%'])
    
    if conditions:
        query += ' WHERE ' + ' AND '.join(conditions)
    
    count_query = 'SELECT COUNT(*) FROM post p'
    if conditions:
        count_query += ' WHERE ' + 'AND'.join(conditions)
    total_posts = db.execute(count_query, params).fetchone()[0]
    
    offset = (page - 1) * per_page
    query += f' ORDER BY p.created DESC LIMIT ? OFFSET ?'
    params.extend([per_page, offset])
    
    posts_list = db.execute(query, params).fetchall()
    
    total_pages = max(1, (total_posts + per_page - 1) // per_page)
    
    return render_template(
        'admin/content/posts.html',
        posts=posts_list,
        page=page,
        total_pages=total_pages,
        total_posts=total_posts,
        status_filter=status_filter,
        search_query=search_query,
    )


# ============================================================================
# ERROR HANDLING FOR 403
# ============================================================================

@bp.errorhandler(403)
def forbidden(e):
    """Handle 403 Forbidden errors."""
    flash('Access denied.', 'danger')
    return redirect(url_for('auth.login'))