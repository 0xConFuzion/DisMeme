# Project Rules & Stack

## Tech Stack
- **Backend:** Python 3, Flask, SQLite / SQLAlchemy, Flask-Admin, Discord OAuth2.
- **Frontend:** Jinja2 templates, HTMX, Tailwind CSS (v3 CDN), DaisyUI (v4 CDN), Alpine.js.
- **Deployment:** Docker / Gunicorn via GitHub auto-deploy to Coolify.

## Coding Conventions
- **Zero Frontend Build Step:** Never create `package.json`, Vite, Webpack, or React/Vue files. Use Tailwind CSS and DaisyUI utility classes directly in Jinja2 HTML templates.
- **HTMX Over Custom JS:** Use HTMX attributes (`hx-get`, `hx-post`, `hx-target`, `hx-swap`) for dynamic UI updates (tag filters, reactions, pagination). When `HX-Request` is in `request.headers`, return partial HTML snippets instead of full pages.
- **Security & Uploads:** Validate all uploaded file extensions, MIME types, and sizes server-side. Protect admin and user-specific routes with proper session/role checks.

## Subagent Delegation Rules
- Delegate documentation lookups for Flask, HTMX, DaisyUI, or Boto3 to `@docs`.
- Delegate database schema checks to `@db` before writing new queries or migrations.
- Delegate UI testing and console error checks on `http://127.0.0.1:5000` to `@browser`.
- Delegate GitHub issues/PR operations to `@github`.
- Delegate security and auth audits on changed code to `@reviewer` before committing.
- Never attempt to spawn nested subagents from inside a subagent.

## Git Workflow
- **Step-by-Step Commits:** After completing and verifying each distinct feature or fix, stage and commit changes using Conventional Commits (`feat:`, `fix:`, `style:`, `refactor:`, `chore:`).
- **Safety Checks Before Commit:** Run `git status` and `git diff --staged` before committing to ensure `.env`, `*.db`, and local upload folders are never staged.
- **Push:** Push to `origin main` after each verified commit.

## Anti-Loop Rules
- Never run `list`, `glob`, or `ls` more than once per session—use the Project Structure above and `read` the exact file you need to edit immediately.
- After reading a file, immediately proceed to editing (`edit`/`write`) or delegating to a subagent without re-checking the directory.

# Project Structure

## Core Application Files
- `run.py` - Main application entry point
- `app.py` - Flask application definition
- `requirements.txt` - Python dependencies
- `.gitignore` - Git ignore patterns
- `README.md` - Project documentation
- `.env` - Environment variables

## Configuration & Database
- `instance/config.py` - Application configuration
- `instance/dismeme.sqlite` - SQLite database file

## Core Modules
- `dismeme/__init__.py` - Package initialization
- `dismeme/auth.py` - Authentication module
- `dismeme/blog.py` - Blog functionality
- `dismeme/models.py` - Data models
- `dismeme/db.py` - Database operations
- `dismeme/admin.py` - Admin panel functionality
- `dismeme/profile.py` - User profile management
- `dismeme/uploads.py` - File upload handling
- `dismeme/schema.sql` - Database schema definition

## Services
- `dismeme/services/media_validator.py` - Media validation service
- `dismeme/services/storage.py` - Storage service

## Templates
- `dismeme/templates/base.html` - Base template
- `dismeme/templates/auth/` - Authentication templates
  - `login.html`
  - `register.html`
- `dismeme/templates/blog/` - Blog templates
  - `index.html`
  - `create.html`
  - `show.html`
  - `update.html`
  - `partials/macros/reactions.html`
- `dismeme/templates/admin/` - Admin panel templates
  - `dashboard.html`
  - `users.html`
  - `user_detail.html`
  - `user_edit.html`
  - `content/posts.html`
  - `content/comments.html`
  - `edit_post.html`

## Static Assets
- `dismeme/static/style.css` - CSS styles
- `dismeme/static/js/reactions.js` - JavaScript functionality


## Documentation & Utilities
- `AGENTS.md` - This file 
- `admin_panel.py` - Admin panel implementation

