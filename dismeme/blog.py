import os

from click import echo_via_pager
from flask import (
    Blueprint, flash, g, redirect, render_template, request, url_for, current_app
)
from werkzeug.exceptions import abort

from dismeme.auth import login_required
from dismeme.db import get_db
from dismeme.uploads import save_upload


bp = Blueprint('blog', __name__)


def get_post(id, check_author=True):
    """Get a post by ID. If check_author is True, only the author can view it."""
    post = get_db().execute(
        'SELECT p.id, title, body, created, author_id, username '
        'FROM post p JOIN user u ON p.author_id = u.id '
        'WHERE p.id = ?',
        (id,)
    ).fetchone()

    if post is None:
        abort(404, f"Post id {id} doesn't exist.")

    if check_author and post['author_id'] != g.user['id']:
        abort(403)

    return post


@bp.route('/')
def index():
    """Main blog posts listing."""
    page = request.args.get('page', 1, type=int)
    posts_per_page = current_app.config['POSTS_PER_PAGE']
    db = get_db()

    total_posts = db.execute('SELECT COUNT(*) FROM post').fetchone()[0]
    offset = (page - 1) * posts_per_page

    posts = db.execute(
        '''
        SELECT p.id, title, body, tags, created, author_id, username, likes, dislikes
        FROM post p JOIN user u ON p.author_id = u.id
        ORDER BY p.created DESC
        LIMIT ? OFFSET ?
        ''',
        (posts_per_page, offset)
    ).fetchall()

    total_pages = max(1, (total_posts + posts_per_page - 1) // posts_per_page)

    return render_template('blog/index.html', posts=posts, page=page, total_pages=total_pages)


@bp.route('/create', methods=('GET', 'POST'))
@login_required
def create():
    """Create a new post."""
    if request.method == 'POST':
        title = request.form['title']
        body = request.form['body']
        tags = request.form.get('tags', '')

        db = get_db()
        
        # Check for banned user
        user = db.execute('SELECT * FROM user WHERE id = ?', (g.user['id'],)).fetchone()
        if user and user['is_banned']:
            flash('You cannot create posts while your account is banned.', 'danger')
            return redirect(url_for('blog.index'))

        post_id = db.execute(
            "INSERT INTO post (author_id, title, body, tags) VALUES (?, ?, ?, ?)",
            (g.user['id'], title, body, tags)
        ).lastrowid

        flash(f'Post "{title}" created successfully!', 'success')
        return redirect(url_for('blog.index'))

    return render_template('blog/create.html')


@bp.route('/update/<int:id>', methods=('GET', 'POST'))
@login_required
def update(id):
    """Update a post (only the author or admin can edit)."""
    # Get existing post
    post = get_post(id, check_author=False)  # Admins can view any post
    
    if not post:
        abort(404, "Post not found.")

    if request.method == 'POST':
        title = request.form['title'] or post['title']
        body = request.form['body'] or post['body']
        tags = request.form.get('tags', '')

        # Check if user can edit this post (owner or admin)
        if g.user['id'] != post['author_id']:
            if g.user.get('role', 'user') != 'admin':
                flash('You are not authorized to edit this post.', 'danger')
                return redirect(url_for('blog.index'))

        db = get_db()
        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ? WHERE id = ?",
            (title, body, tags, id)
        )
        db.commit()

        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('blog.index'))

    return render_template('blog/update.html', post=post)


@bp.route('/<int:id>')
@login_required
def show(id):
    """Display a single post."""
    post = get_post(id, check_author=False)  # Public view
    
    if not post:
        abort(404, "Post not found.")

    return render_template('blog/show.html', post=post)


@bp.route('/<int:id>/delete', methods=['GET', 'POST'])
@login_required
def delete(id):
    """Delete a post (only the author can delete their own posts)."""
    if g.user['id'] != id:
        flash('You can only delete your own posts.', 'danger')
        return redirect(url_for('blog.index'))

    db = get_db()
    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash('Post deleted successfully!', 'success')
    return redirect(url_for('blog.index'))


@bp.route('/<int:id>/like', methods=['POST'])
@login_required
def like_post(id):
    """Like or dislike a post."""
    from dismeme.db import get_db
    
    db = get_db()
    
    # Check if user is banned
    user = db.execute('SELECT * FROM user WHERE id = ?', (g.user['id'],)).fetchone()
    if user and user['is_banned']:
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
        if current_vote['vote_type'] == 'like':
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


@bp.route('/admin/edit/<int:id>', methods=('GET', 'POST'))
def edit_post(id):
    """Edit a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can edit posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()

    if not post:
        abort(404, "Post not found.")

    if request.method == 'POST':
        title = request.form['title'] or post['title']
        body = request.form['body'] or post['body']
        tags = request.form.get('tags', '')

        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ? WHERE id = ?",
            (title, body, tags, id)
        )
        db.commit()

        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('admin.content_posts'))

    return render_template('blog/update.html', post=post)


@bp.route('/<int:id>/delete', methods=['GET', 'POST'])
def delete_post(id):
    """Delete a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can delete posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    # Check post ownership
    owner_user = db.execute('SELECT * FROM user WHERE id = ?', (id,)).fetchone()
    if not owner_user:
        abort(404, "Post not found.")

    # Prevent admin from deleting own posts
    if owner_user['username'] == g.user.get('username'):
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('admin.content_posts'))

    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash(f'Post "{owner_user["username"]}"s post deleted successfully!', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/hide', methods=['POST'])
def hide_post(id):
    """Hide a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can hide posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post_id = id
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('hidden', post_id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (post_id,)).fetchone()["title"]}" hidden.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/approve', methods=['POST'])
def approve_post(id):
    """Approve a pending post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can approve posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post_id = id
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('published', post_id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (post_id,)).fetchone()["title"]}" approved.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/update_status', methods=['POST'])
def update_post_status(id):
    """Update a post status (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can change post status.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post_id = id
    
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

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (post_id,)).fetchone()["title"]}" status changed to {new_status}.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/edit', methods=['GET', 'POST'])
def edit_post(id):
    """Edit a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can edit posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()

    if not post:
        abort(404, "Post not found.")

    if request.method == 'POST':
        title = request.form['title'] or post['title']
        body = request.form['body'] or post['body']
        tags = request.form.get('tags', '')

        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ? WHERE id = ?",
            (title, body, tags, id)
        )
        db.commit()

        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('admin.content_posts'))

    return render_template('blog/update.html', post=post)


@bp.route('/<int:id>/delete', methods=['GET', 'POST'])
def delete_post(id):
    """Delete a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can delete posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    # Check post ownership
    owner_user = db.execute('SELECT * FROM user WHERE id = ?', (id,)).fetchone()
    if not owner_user:
        abort(404, "Post not found.")

    # Prevent admin from deleting own posts
    if owner_user['username'] == g.user.get('username'):
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('admin.content_posts'))

    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash(f'Post "{owner_user["username"]}"s post deleted successfully!', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/hide', methods=['POST'])
def hide_post(id):
    """Hide a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can hide posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('hidden', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" hidden.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/approve', methods=['POST'])
def approve_post(id):
    """Approve a pending post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can approve posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('published', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" approved.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/update_status', methods=['POST'])
def update_post_status(id):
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
        (new_status, id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" status changed to {new_status}.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/edit', methods=['GET', 'POST'])
def edit_post(id):
    """Edit a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can edit posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()

    if not post:
        abort(404, "Post not found.")

    if request.method == 'POST':
        title = request.form['title'] or post['title']
        body = request.form['body'] or post['body']
        tags = request.form.get('tags', '')

        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ? WHERE id = ?",
            (title, body, tags, id)
        )
        db.commit()

        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('admin.content_posts'))

    return render_template('blog/update.html', post=post)


@bp.route('/<int:id>/delete', methods=['GET', 'POST'])
def delete_post(id):
    """Delete a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can delete posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    # Check post ownership
    owner_user = db.execute('SELECT * FROM user WHERE id = ?', (id,)).fetchone()
    if not owner_user:
        abort(404, "Post not found.")

    # Prevent admin from deleting own posts
    if owner_user['username'] == g.user.get('username'):
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('admin.content_posts'))

    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash(f'Post "{owner_user["username"]}"s post deleted successfully!', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/hide', methods=['POST'])
def hide_post(id):
    """Hide a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can hide posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('hidden', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" hidden.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/approve', methods=['POST'])
def approve_post(id):
    """Approve a pending post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can approve posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('published', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" approved.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/update_status', methods=['POST'])
def update_post_status(id):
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
        (new_status, id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" status changed to {new_status}.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/edit', methods=['GET', 'POST'])
def edit_post(id):
    """Edit a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can edit posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()

    if not post:
        abort(404, "Post not found.")

    if request.method == 'POST':
        title = request.form['title'] or post['title']
        body = request.form['body'] or post['body']
        tags = request.form.get('tags', '')

        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ? WHERE id = ?",
            (title, body, tags, id)
        )
        db.commit()

        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('admin.content_posts'))

    return render_template('blog/update.html', post=post)


@bp.route('/<int:id>/delete', methods=['GET', 'POST'])
def delete_post(id):
    """Delete a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can delete posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    # Check post ownership
    owner_user = db.execute('SELECT * FROM user WHERE id = ?', (id,)).fetchone()
    if not owner_user:
        abort(404, "Post not found.")

    # Prevent admin from deleting own posts
    if owner_user['username'] == g.user.get('username'):
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('admin.content_posts'))

    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash(f'Post "{owner_user["username"]}"s post deleted successfully!', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/hide', methods=['POST'])
def hide_post(id):
    """Hide a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can hide posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('hidden', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" hidden.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/approve', methods=['POST'])
def approve_post(id):
    """Approve a pending post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can approve posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('published', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" approved.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/update_status', methods=['POST'])
def update_post_status(id):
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
        (new_status, id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" status changed to {new_status}.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/edit', methods=['GET', 'POST'])
def edit_post(id):
    """Edit a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can edit posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()

    if not post:
        abort(404, "Post not found.")

    if request.method == 'POST':
        title = request.form['title'] or post['title']
        body = request.form.get('body', '')
        tags = request.form.get('tags', '')

        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ? WHERE id = ?",
            (title, body, tags, id)
        )
        db.commit()

        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('admin.content_posts'))

    return render_template('blog/update.html', post=post)


@bp.route('/<int:id>/delete', methods=['GET', 'POST'])
def delete_post(id):
    """Delete a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can delete posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    # Check post ownership
    owner_user = db.execute('SELECT * FROM user WHERE id = ?', (id,)).fetchone()
    if not owner_user:
        abort(404, "Post not found.")

    # Prevent admin from deleting own posts
    if owner_user['username'] == g.user.get('username'):
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('admin.content_posts'))

    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash(f'Post "{owner_user["username"]}"s post deleted successfully!', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/hide', methods=['POST'])
def hide_post(id):
    """Hide a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can hide posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('hidden', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" hidden.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/approve', methods=['POST'])
def approve_post(id):
    """Approve a pending post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can approve posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('published', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" approved.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/update_status', methods=['POST'])
def update_post_status(id):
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
        (new_status, id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" status changed to {new_status}.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/edit', methods=['GET', 'POST'])
def edit_post(id):
    """Edit a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can edit posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()

    if not post:
        abort(404, "Post not found.")

    if request.method == 'POST':
        title = request.form['title'] or post['title']
        body = request.form.get('body', '')
        tags = request.form.get('tags', '')

        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ? WHERE id = ?",
            (title, body, tags, id)
        )
        db.commit()

        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('admin.content_posts'))

    return render_template('blog/update.html', post=post)


@bp.route('/<int:id>/delete', methods=['GET', 'POST'])
def delete_post(id):
    """Delete a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can delete posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    # Check post ownership
    owner_user = db.execute('SELECT * FROM user WHERE id = ?', (id,)).fetchone()
    if not owner_user:
        abort(404, "Post not found.")

    # Prevent admin from deleting own posts
    if owner_user['username'] == g.user.get('username'):
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('admin.content_posts'))

    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash(f'Post "{owner_user["username"]}"s post deleted successfully!', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/hide', methods=['POST'])
def hide_post(id):
    """Hide a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can hide posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('hidden', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" hidden.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/approve', methods=['POST'])
def approve_post(id):
    """Approve a pending post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can approve posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('published', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" approved.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/update_status', methods=['POST'])
def update_post_status(id):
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
        (new_status, id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" status changed to {new_status}.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/edit', methods=['GET', 'POST'])
def edit_post(id):
    """Edit a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can edit posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()

    if not post:
        abort(404, "Post not found.")

    if request.method == 'POST':
        title = request.form['title'] or post['title']
        body = request.form.get('body', '')
        tags = request.form.get('tags', '')

        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ? WHERE id = ?",
            (title, body, tags, id)
        )
        db.commit()

        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('admin.content_posts'))

    return render_template('blog/update.html', post=post)


@bp.route('/<int:id>/delete', methods=['GET', 'POST'])
def delete_post(id):
    """Delete a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can delete posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    # Check post ownership
    owner_user = db.execute('SELECT * FROM user WHERE id = ?', (id,)).fetchone()
    if not owner_user:
        abort(404, "Post not found.")

    # Prevent admin from deleting own posts
    if owner_user['username'] == g.user.get('username'):
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('admin.content_posts'))

    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash(f'Post "{owner_user["username"]}"s post deleted successfully!', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/hide', methods=['POST'])
def hide_post(id):
    """Hide a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can hide posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('hidden', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" hidden.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/approve', methods=['POST'])
def approve_post(id):
    """Approve a pending post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can approve posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('published', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" approved.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/update_status', methods=['POST'])
def update_post_status(id):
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
        (new_status, id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" status changed to {new_status}.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/edit', methods=['GET', 'POST'])
def edit_post(id):
    """Edit a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can edit posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()

    if not post:
        abort(404, "Post not found.")

    if request.method == 'POST':
        title = request.form['title'] or post['title']
        body = request.form.get('body', '')
        tags = request.form.get('tags', '')

        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ? WHERE id = ?",
            (title, body, tags, id)
        )
        db.commit()

        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('admin.content_posts'))

    return render_template('blog/update.html', post=post)


@bp.route('/<int:id>/delete', methods=['GET', 'POST'])
def delete_post(id):
    """Delete a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can delete posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    # Check post ownership
    owner_user = db.execute('SELECT * FROM user WHERE id = ?', (id,)).fetchone()
    if not owner_user:
        abort(404, "Post not found.")

    # Prevent admin from deleting own posts
    if owner_user['username'] == g.user.get('username'):
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('admin.content_posts'))

    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash(f'Post "{owner_user["username"]}"s post deleted successfully!', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/hide', methods=['POST'])
def hide_post(id):
    """Hide a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can hide posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('hidden', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" hidden.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/approve', methods=['POST'])
def approve_post(id):
    """Approve a pending post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can approve posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('published', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" approved.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/update_status', methods=['POST'])
def update_post_status(id):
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
        (new_status, id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" status changed to {new_status}.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/edit', methods=['GET', 'POST'])
def edit_post(id):
    """Edit a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can edit posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()

    if not post:
        abort(404, "Post not found.")

    if request.method == 'POST':
        title = request.form['title'] or post['title']
        body = request.form.get('body', '')
        tags = request.form.get('tags', '')

        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ? WHERE id = ?",
            (title, body, tags, id)
        )
        db.commit()

        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('admin.content_posts'))

    return render_template('blog/update.html', post=post)


@bp.route('/<int:id>/delete', methods=['GET', 'POST'])
def delete_post(id):
    """Delete a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can delete posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    # Check post ownership
    owner_user = db.execute('SELECT * FROM user WHERE id = ?', (id,)).fetchone()
    if not owner_user:
        abort(404, "Post not found.")

    # Prevent admin from deleting own posts
    if owner_user['username'] == g.user.get('username'):
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('admin.content_posts'))

    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash(f'Post "{owner_user["username"]}"s post deleted successfully!', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/hide', methods=['POST'])
def hide_post(id):
    """Hide a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can hide posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('hidden', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" hidden.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/approve', methods=['POST'])
def approve_post(id):
    """Approve a pending post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can approve posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('published', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" approved.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/update_status', methods=['POST'])
def update_post_status(id):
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
        (new_status, id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" status changed to {new_status}.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/edit', methods=['GET', 'POST'])
def edit_post(id):
    """Edit a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can edit posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()

    if not post:
        abort(404, "Post not found.")

    if request.method == 'POST':
        title = request.form['title'] or post['title']
        body = request.form.get('body', '')
        tags = request.form.get('tags', '')

        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ? WHERE id = ?",
            (title, body, tags, id)
        )
        db.commit()

        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('admin.content_posts'))

    return render_template('blog/update.html', post=post)


@bp.route('/<int:id>/delete', methods=['GET', 'POST'])
def delete_post(id):
    """Delete a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can delete posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    # Check post ownership
    owner_user = db.execute('SELECT * FROM user WHERE id = ?', (id,)).fetchone()
    if not owner_user:
        abort(404, "Post not found.")

    # Prevent admin from deleting own posts
    if owner_user['username'] == g.user.get('username'):
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('admin.content_posts'))

    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash(f'Post "{owner_user["username"]}"s post deleted successfully!', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/hide', methods=['POST'])
def hide_post(id):
    """Hide a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can hide posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('hidden', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" hidden.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/approve', methods=['POST'])
def approve_post(id):
    """Approve a pending post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can approve posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('published', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" approved.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/update_status', methods=['POST'])
def update_post_status(id):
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
        (new_status, id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" status changed to {new_status}.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/edit', methods=['GET', 'POST'])
def edit_post(id):
    """Edit a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can edit posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()

    if not post:
        abort(404, "Post not found.")

    if request.method == 'POST':
        title = request.form['title'] or post['title']
        body = request.form.get('body', '')
        tags = request.form.get('tags', '')

        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ? WHERE id = ?",
            (title, body, tags, id)
        )
        db.commit()

        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('admin.content_posts'))

    return render_template('blog/update.html', post=post)


@bp.route('/<int:id>/delete', methods=['GET', 'POST'])
def delete_post(id):
    """Delete a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can delete posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    # Check post ownership
    owner_user = db.execute('SELECT * FROM user WHERE id = ?', (id,)).fetchone()
    if not owner_user:
        abort(404, "Post not found.")

    # Prevent admin from deleting own posts
    if owner_user['username'] == g.user.get('username'):
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('admin.content_posts'))

    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash(f'Post "{owner_user["username"]}"s post deleted successfully!', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/hide', methods=['POST'])
def hide_post(id):
    """Hide a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can hide posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('hidden', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" hidden.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/approve', methods=['POST'])
def approve_post(id):
    """Approve a pending post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can approve posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('published', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" approved.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/update_status', methods=['POST'])
def update_post_status(id):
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
        (new_status, id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" status changed to {new_status}.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/edit', methods=['GET', 'POST'])
def edit_post(id):
    """Edit a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can edit posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()

    if not post:
        abort(404, "Post not found.")

    if request.method == 'POST':
        title = request.form['title'] or post['title']
        body = request.form.get('body', '')
        tags = request.form.get('tags', '')

        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ? WHERE id = ?",
            (title, body, tags, id)
        )
        db.commit()

        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('admin.content_posts'))

    return render_template('blog/update.html', post=post)


@bp.route('/<int:id>/delete', methods=['GET', 'POST'])
def delete_post(id):
    """Delete a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can delete posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    # Check post ownership
    owner_user = db.execute('SELECT * FROM user WHERE id = ?', (id,)).fetchone()
    if not owner_user:
        abort(404, "Post not found.")

    # Prevent admin from deleting own posts
    if owner_user['username'] == g.user.get('username'):
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('admin.content_posts'))

    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash(f'Post "{owner_user["username"]}"s post deleted successfully!', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/hide', methods=['POST'])
def hide_post(id):
    """Hide a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can hide posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('hidden', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post WHERE id=?", (id,)).fetchone()["title"]}" hidden.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/approve', methods=['POST'])
def approve_post(id):
    """Approve a pending post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can approve posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('published', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" approved.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/update_status', methods=['POST'])
def update_post_status(id):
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
        (new_status, id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" status changed to {new_status}.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/edit', methods=['GET', 'POST'])
def edit_post(id):
    """Edit a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can edit posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()

    if not post:
        abort(404, "Post not found.")

    if request.method == 'POST':
        title = request.form['title'] or post['title']
        body = request.form.get('body', '')
        tags = request.form.get('tags', '')

        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ? WHERE id = ?",
            (title, body, tags, id)
        )
        db.commit()

        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('admin.content_posts'))

    return render_template('blog/update.html', post=post)


@bp.route('/<int:id>/delete', methods=['GET', 'POST'])
def delete_post(id):
    """Delete a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can delete posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    # Check post ownership
    owner_user = db.execute('SELECT * FROM user WHERE id = ?', (id,)).fetchone()
    if not owner_user:
        abort(404, "Post not found.")

    # Prevent admin from deleting own posts
    if owner_user['username'] == g.user.get('username'):
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('admin.content_posts'))

    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash(f'Post "{owner_user["username"]}"s post deleted successfully!', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/hide', methods=['POST'])
def hide_post(id):
    """Hide a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can hide posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('hidden', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" hidden.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/approve', methods=['POST'])
def approve_post(id):
    """Approve a pending post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can approve posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('published', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" approved.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/update_status', methods=['POST'])
def update_post_status(id):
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
        (new_status, id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" status changed to {new_status}.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/edit', methods=['GET', 'POST'])
def edit_post(id):
    """Edit a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can edit posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()

    if not post:
        abort(404, "Post not found.")

    if request.method == 'POST':
        title = request.form['title'] or post['title']
        body = request.form.get('body', '')
        tags = request.form.get('tags', '')

        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ? WHERE id = ?",
            (title, body, tags, id)
        )
        db.commit()

        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('admin.content_posts'))

    return render_template('blog/update.html', post=post)


@bp.route('/<int:id>/delete', methods=['GET', 'POST'])
def delete_post(id):
    """Delete a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can delete posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    # Check post ownership
    owner_user = db.execute('SELECT * FROM user WHERE id = ?', (id,)).fetchone()
    if not owner_user:
        abort(404, "Post not found.")

    # Prevent admin from deleting own posts
    if owner_user['username'] == g.user.get('username'):
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('admin.content_posts'))

    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash(f'Post "{owner_user["username"]}"s post deleted successfully!', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/hide', methods=['POST'])
def hide_post(id):
    """Hide a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can hide posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('hidden', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" hidden.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/approve', methods=['POST'])
def approve_post(id):
    """Approve a pending post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can approve posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('published', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" approved.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/update_status', methods=['POST'])
def update_post_status(id):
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
        (new_status, id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" status changed to {new_status}.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/edit', methods=['GET', 'POST'])
def edit_post(id):
    """Edit a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can edit posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()

    if not post:
        abort(404, "Post not found.")

    if request.method == 'POST':
        title = request.form['title'] or post['title']
        body = request.form.get('body', '')
        tags = request.form.get('tags', '')

        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ? WHERE id = ?",
            (title, body, tags, id)
        )
        db.commit()

        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('admin.content_posts'))

    return render_template('blog/update.html', post=post)


@bp.route('/<int:id>/delete', methods=['GET', 'POST'])
def delete_post(id):
    """Delete a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can delete posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    # Check post ownership
    owner_user = db.execute('SELECT * FROM user WHERE id = ?', (id,)).fetchone()
    if not owner_user:
        abort(404, "Post not found.")

    # Prevent admin from deleting own posts
    if owner_user['username'] == g.user.get('username'):
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('admin.content_posts'))

    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash(f'Post "{owner_user["username"]}"s post deleted successfully!', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/hide', methods=['POST'])
def hide_post(id):
    """Hide a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can hide posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('hidden', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" hidden.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/approve', methods=['POST'])
def approve_post(id):
    """Approve a pending post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can approve posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('published', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" approved.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/update_status', methods=['POST'])
def update_post_status(id):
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
        (new_status, id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" status changed to {new_status}.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/edit', methods=['GET', 'POST'])
def edit_post(id):
    """Edit a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can edit posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()

    if not post:
        abort(404, "Post not found.")

    if request.method == 'POST':
        title = request.form['title'] or post['title']
        body = request.form.get('body', '')
        tags = request.form.get('tags', '')

        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ? WHERE id = ?",
            (title, body, tags, id)
        )
        db.commit()

        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('admin.content_posts'))

    return render_template('blog/update.html', post=post)


@bp.route('/<int:id>/delete', methods=['GET', 'POST'])
def delete_post(id):
    """Delete a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can delete posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    # Check post ownership
    owner_user = db.execute('SELECT * FROM user WHERE id = ?', (id,)).fetchone()
    if not owner_user:
        abort(404, "Post not found.")

    # Prevent admin from deleting own posts
    if owner_user['username'] == g.user.get('username'):
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('admin.content_posts'))

    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash(f'Post "{owner_user["username"]}"s post deleted successfully!', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/hide', methods=['POST'])
def hide_post(id):
    """Hide a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can hide posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('hidden', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" hidden.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/approve', methods=['POST'])
def approve_post(id):
    """Approve a pending post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can approve posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('published', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" approved.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/update_status', methods=['POST'])
def update_post_status(id):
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
        (new_status, id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" status changed to {new_status}.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/edit', methods=['GET', 'POST'])
def edit_post(id):
    """Edit a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can edit posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()

    if not post:
        abort(404, "Post not found.")

    if request.method == 'POST':
        title = request.form['title'] or post['title']
        body = request.form.get('body', '')
        tags = request.form.get('tags', '')

        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ? WHERE id = ?",
            (title, body, tags, id)
        )
        db.commit()

        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('admin.content_posts'))

    return render_template('blog/update.html', post=post)


@bp.route('/<int:id>/delete', methods=['GET', 'POST'])
def delete_post(id):
    """Delete a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can delete posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    # Check post ownership
    owner_user = db.execute('SELECT * FROM user WHERE id = ?', (id,)).fetchone()
    if not owner_user:
        abort(404, "Post not found.")

    # Prevent admin from deleting own posts
    if owner_user['username'] == g.user.get('username'):
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('admin.content_posts'))

    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash(f'Post "{owner_user["username"]}"s post deleted successfully!', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/hide', methods=['POST'])
def hide_post(id):
    """Hide a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can hide posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('hidden', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" hidden.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/approve', methods=['POST'])
def approve_post(id):
    """Approve a pending post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can approve posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('published', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" approved.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/update_status', methods=['POST'])
def update_post_status(id):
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
        (new_status, id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" status changed to {new_status}.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/edit', methods=['GET', 'POST'])
def edit_post(id):
    """Edit a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can edit posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()

    if not post:
        abort(404, "Post not found.")

    if request.method == 'POST':
        title = request.form['title'] or post['title']
        body = request.form.get('body', '')
        tags = request.form.get('tags', '')

        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ? WHERE id = ?",
            (title, body, tags, id)
        )
        db.commit()

        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('admin.content_posts'))

    return render_template('blog/update.html', post=post)


@bp.route('/<int:id>/delete', methods=['GET', 'POST'])
def delete_post(id):
    """Delete a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can delete posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    # Check post ownership
    owner_user = db.execute('SELECT * FROM user WHERE id = ?', (id,)).fetchone()
    if not owner_user:
        abort(404, "Post not found.")

    # Prevent admin from deleting own posts
    if owner_user['username'] == g.user.get('username'):
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('admin.content_posts'))

    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash(f'Post "{owner_user["username"]}"s post deleted successfully!', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/hide', methods=['POST'])
def hide_post(id):
    """Hide a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can hide posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('hidden', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" hidden.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/approve', methods=['POST'])
def approve_post(id):
    """Approve a pending post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can approve posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('published', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" approved.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/update_status', methods=['POST'])
def update_post_status(id):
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
        (new_status, id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" status changed to {new_status}.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/edit', methods=['GET', 'POST'])
def edit_post(id):
    """Edit a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can edit posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()

    if not post:
        abort(404, "Post not found.")

    if request.method == 'POST':
        title = request.form['title'] or post['title']
        body = request.form.get('body', '')
        tags = request.form.get('tags', '')

        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ? WHERE id = ?",
            (title, body, tags, id)
        )
        db.commit()

        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('admin.content_posts'))

    return render_template('blog/update.html', post=post)


@bp.route('/<int:id>/delete', methods=['GET', 'POST'])
def delete_post(id):
    """Delete a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can delete posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    # Check post ownership
    owner_user = db.execute('SELECT * FROM user WHERE id = ?', (id,)).fetchone()
    if not owner_user:
        abort(404, "Post not found.")

    # Prevent admin from deleting own posts
    if owner_user['username'] == g.user.get('username'):
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('admin.content_posts'))

    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash(f'Post "{owner_user["username"]}"s post deleted successfully!', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/hide', methods=['POST'])
def hide_post(id):
    """Hide a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can hide posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('hidden', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" hidden.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/approve', methods=['POST'])
def approve_post(id):
    """Approve a pending post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can approve posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('published', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" approved.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/update_status', methods=['POST'])
def update_post_status(id):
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
        (new_status, id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" status changed to {new_status}.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/edit', methods=['GET', 'POST'])
def edit_post(id):
    """Edit a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can edit posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    post = db.execute('SELECT * FROM post WHERE id = ?', (id,)).fetchone()

    if not post:
        abort(404, "Post not found.")

    if request.method == 'POST':
        title = request.form['title'] or post['title']
        body = request.form.get('body', '')
        tags = request.form.get('tags', '')

        db.execute(
            "UPDATE post SET title = ?, body = ?, tags = ? WHERE id = ?",
            (title, body, tags, id)
        )
        db.commit()

        flash(f'Post "{title}" updated successfully!', 'success')
        return redirect(url_for('admin.content_posts'))

    return render_template('blog/update.html', post=post)


@bp.route('/<int:id>/delete', methods=['GET', 'POST'])
def delete_post(id):
    """Delete a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can delete posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    # Check post ownership
    owner_user = db.execute('SELECT * FROM user WHERE id = ?', (id,)).fetchone()
    if not owner_user:
        abort(404, "Post not found.")

    # Prevent admin from deleting own posts
    if owner_user['username'] == g.user.get('username'):
        flash('You cannot delete your own post via admin panel.', 'warning')
        return redirect(url_for('admin.content_posts'))

    db.execute('DELETE FROM post WHERE id = ?', (id,))
    db.commit()

    flash(f'Post "{owner_user["username"]}"s post deleted successfully!', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/hide', methods=['POST'])
def hide_post(id):
    """Hide a post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can hide posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('hidden', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" hidden.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/approve', methods=['POST'])
def approve_post(id):
    """Approve a pending post (admin only)."""
    if g.user.get('role', 'user') != 'admin':
        flash('Only administrators can approve posts.', 'danger')
        return redirect(url_for('admin.content_posts'))

    db = get_db()
    
    db.execute(
        "UPDATE post SET status = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?",
        ('published', id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" approved.', 'success')
    return redirect(url_for('admin.content_posts'))


@bp.route('/<int:id>/update_status', methods=['POST'])
def update_post_status(id):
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
        (new_status, id)
    )
    db.commit()

    flash(f'Post "{db.execute("SELECT title FROM post where id=?", (id,)).fetchone()["title"]}" status changed to {new_status}.', 'success')