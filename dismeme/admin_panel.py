"""
Flask-Admin integration for DisMeme.

Provides:
- SecureModelView mixin with role-based access control
- MyAdminIndexView with analytics dashboard
- UserAdminView with role management and ban/unban actions
- PostAdminView with moderation tools (approve/hide/delete)
- TagAdminView for tag management
"""

from flask_admin.contrib.sqla import ModelView, BaseView
from flask_admin import Admin, index_view
from flask_login import current_user
import os
from datetime import datetime, timedelta

from dismeme.models import db, User, Post, Tag, post_tags


def create_admin(app):
    """Create and configure the Flask-Admin instance.

    Args:
        app: The Flask application instance.

    Returns:
        Admin: Configured Flask-Admin instance ready to use.
    """
    
    # --- Custom Mixins ---
    class SecureModelView(ModelView):
        """Base mixin that enforces admin-only access."""
        
        def is_accessible(self, is_admin=None):
            return (
                current_user.is_authenticated 
                and hasattr(current_user, 'role') 
                and current_user.role == 'admin'
            )
        
        def inaccessible_callback(self):
            from flask import redirect, url_for
            flash('Access denied: You must be an administrator.', 'danger')
            return redirect(url_for('auth.login'))

    # --- Analytics Dashboard View ---
    class MyAdminIndexView(BaseView):
        """Custom dashboard view with analytics cards."""
        
        @index_view
        def index(self, **kwargs):
            """Render the analytics dashboard page."""
            
            # KPI Metrics
            total_users = db.execute('SELECT COUNT(*) FROM user').scalar()
            new_users_7d = db.execute(
                'SELECT COUNT(*) FROM user WHERE last_seen >= ?', 
                (datetime.now() - timedelta(days=7),)
            ).scalar()
            
            active_users_24h = db.execute(
                'SELECT COUNT(*) FROM user WHERE last_seen >= ?', 
                (datetime.now() - timedelta(hours=24),)
            ).scalar()
            
            total_posts = db.execute('SELECT COUNT(*) FROM post').scalar()
            pending_posts = db.execute('SELECT COUNT(*) FROM post WHERE status = ?', ('pending',)).scalar()
            hidden_posts = db.execute('SELECT COUNT(*) FROM post WHERE status = ?', ('hidden',)).scalar()
            
            # Recent Activity Feed
            recent_signups = db.execute('''
                SELECT u.username, u.email, u.role, u.last_seen
                FROM user u 
                ORDER BY u.last_seen DESC 
                LIMIT 10
            ''').fetchall()
            
            recent_posts = db.execute('''
                SELECT p.id, p.title, u.username, p.created_at
                FROM post p
                JOIN user u ON p.author_id = u.id
                WHERE p.status = 'published'
                ORDER BY p.created_at DESC 
                LIMIT 10
            ''').fetchall()
            
            # Growth Chart Data (last 30 days)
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

            return self.render_template('admin/dashboard.html',
                                       metrics={
                                            'total_users': total_users,
                                            'new_7d': new_users_7d,
                                            'active_24h': active_users_24h,
                                            'total_posts': total_posts,
                                            'pending_posts': pending_posts,
                                            'hidden_posts': hidden_posts,
                                        },
                                       recent_signups=recent_signups,
                                       recent_posts=recent_posts,
                                       chart_data=daily_data,
                                       )

    # --- User Management View ---
    class UserAdminView(SecureModelView):
        """Flask-Admin view for managing users."""
        
        model = User
        column_list = ['id', 'username', 'discord_id', 'role', 'is_banned', 'last_seen']
        column_searchable_list = ['username', 'discord_id', 'email']
        column_filters = ['role', 'is_banned', 'created_at']
        column_editable_list = ['role', 'is_banned']  # Admins can edit these fields directly
        
        # Prevent creating new users via admin panel (registration is Discord-only)
        can_create = False

        @admin.on_model_change
        def on_user_role_change(modelview, request, args):
            """Prevent admins from downgrading their own role."""
            old_data = request.form.get('old', {})
            new_data = request.form.get('new', {})
            
            if current_user.is_authenticated and modelview.object.id == current_user['id']:
                old_role = old_data.get('role', 'user')
                new_role = new_data.get('role', 'user')
                
                # Admin can't downgrade themselves from admin
                if old_role == 'admin' and new_role in ('moderator', 'user'):
                    flash('You cannot downgrade your own admin role.', 'danger')

        @admin.action(name='unban_selected', description='Unban selected users')
        def unban(self, modelview, request, args):
            """Unban a selected list of users."""
            ids = [a['id'] for a in request.form.getlist('ids')]
            if not ids:
                return
            
            db.execute('UPDATE user SET is_banned = 0 WHERE id IN ?', (','.join(map(str, ids)),))
            flash(f'{len(ids)} users unbanned.', 'success')

        @admin.action(name='ban_selected', description='Ban selected users')
        def ban(self, modelview, request, args):
            """Ban a selected list of users."""
            ids = [a['id'] for a in request.form.getlist('ids')]
            if not ids:
                return
            
            reason = request.form.get('reason', 'Auto-banned by admin panel')
            db.execute(
                'UPDATE user SET is_banned = 1, ban_reason = ? WHERE id IN ?', 
                (reason, ','.join(map(str, ids)))
            )
            flash(f'{len(ids)} users banned.', 'danger')

    # --- Post Moderation View ---
    class PostAdminView(SecureModelView):
        """Flask-Admin view for moderating posts."""
        
        model = Post
        column_list = ['id', 'title', 'author', 'status', 'created_at']
        column_searchable_list = ['title', 'body']
        column_filters = ['status']
        column_editable_list = ['status']  # Quick approve/hide
        
        @admin.action(name='approve_selected', description='Approve selected posts')
        def approve(self, modelview, request, args):
            """Approve a selected list of posts."""
            ids = [a['id'] for a in request.form.getlist('ids')]
            if not ids:
                return
            
            db.execute(
                'UPDATE post SET status = \'published\', last_seen = CURRENT_TIMESTAMP WHERE id IN ?', 
                (','.join(map(str, ids)),)
            )
            flash(f'{len(ids)} posts approved.', 'success')

        @admin.action(name='hide_selected', description='Hide selected posts')
        def hide(self, modelview, request, args):
            """Hide a selected list of posts."""
            ids = [a['id'] for a in request.form.getlist('ids')]
            if not ids:
                return
            
            db.execute(
                'UPDATE post SET status = \'hidden\', last_seen = CURRENT_TIMESTAMP WHERE id IN ?', 
                (','.join(map(str, ids)),)
            )
            flash(f'{len(ids)} posts hidden.', 'info')

        @admin.action(name='delete_selected', description='Delete selected posts')
        def delete(self, modelview, request, args):
            """Delete a selected list of posts."""
            ids = [a['id'] for a in request.form.getlist('ids')]
            if not ids:
                return
            
            db.execute(
                'DELETE FROM post WHERE id IN ?', 
                (','.join(map(str, ids)),)
            )
            flash(f'{len(ids)} posts deleted.', 'danger')

    # --- Tag Management View ---
    class TagAdminView(SecureModelView):
        """Flask-Admin view for managing tags."""
        
        model = Tag
        column_list = ['id', 'name', 'slug']
        column_searchable_list = ['name', 'slug']
        can_create = False  # Tags are created automatically via auto-slug generation

    # --- Register Admin Views ---
    admin_panel = Admin(
        app, 
        name='Site Admin', 
        index_view=MyAdminIndexView(), 
        template_mode='bootstrap4'
    )
    
    admin_panel.add_view(UserAdminView())
    admin_panel.add_view(PostAdminView())
    admin_panel.add_view(TagAdminView())
    
    return admin_panel


# =============================================================================
# Export create_admin for use by app factory
# =============================================================================