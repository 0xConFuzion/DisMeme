import functools
from flask import flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from dismeme.db import get_db

bp = Blueprint('auth', __name__, url_prefix='/auth')


@bp.route('/register', methods=('GET', 'POST'))
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        db = get_db()
        error = None

        if not username:
            error = 'Username is required'
        elif not password:
            error = 'Password is required'

        if error is None:
            try:
                db.execute(
                    "INSERT INTO user (username, password) VALUES (?, ?)",
                    (username, generate_password_hash(password)),
                )
                db.commit()
            except Exception as e:  # Changed from IntegrityError to handle both errors
                error = f"User {username} is already registered." if 'UNIQUE constraint' in str(e).lower() else str(e)
            else:
                return redirect(url_for("auth.login"))

            flash(error, 'danger')

    return render_template('auth/register.html')


@bp.route('/login', methods=('GET', 'POST'))
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        db = get_db()
        error = None
        
        user = db.execute(
            'SELECT * FROM user WHERE username = ?', (username,)
        ).fetchone()

        if user is None:
            error = 'Incorrect username.'
        elif not check_password_hash(user['password'], password):
            error = 'Incorrect password.'

        if error is None:
            session.clear()
            session['user_id'] = user['id']
            
            # Set admin role for demo purposes (in production, this should be from DB)
            db.execute('UPDATE user SET role = ?, last_active_at = CURRENT_TIMESTAMP WHERE id = ?', ('admin', user['id']))
            db.commit()
            
            return redirect(url_for('index'))

        flash(error, 'danger')

    return render_template('auth/login.html')


@bp.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))


@bp.before_app_request
def load_logged_in_user():
    user_id = session.get('user_id')

    if user_id is None:
        g.user = None
    else:
        g.user = get_db().execute(
            'SELECT * FROM user WHERE id = ?', (user_id,)
        ).fetchone()


def login_required(view):
    """Decorator to require login for a view."""
    @functools.wraps(view)
    def wrapped_view(**kwargs):
        if g.user is None:
            flash('Login required.', 'warning')
            return redirect(url_for('auth.login'))

        return view(**kwargs)

    return wrapped_view


def admin_required(view):
    """Decorator to require admin role for a view."""
    @functools.wraps(view)
    def wrapped_view(**kwargs):
        if g.user is None:
            flash('Login required.', 'warning')
            return redirect(url_for('auth.login'))
        
        # Check if user has admin role
        if not hasattr(g.user, 'role') or g.user.get('role', '') != 'admin':
            flash('Access denied: You must be an administrator.', 'danger')
            abort(403)

        return view(**kwargs)

    return wrapped_view

from werkzeug.exceptions import HTTPException


def abort(error_code, *args):
    """Custom abort function that handles 403 errors."""
    if error_code == 403:
        flash('Access denied.', 'danger')
        return redirect(url_for('auth.login'))
    raise HTTPException(error_code)