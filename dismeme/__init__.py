import os

from flask import Flask, send_from_directory

UPLOAD_FOLDER = os.path.join(os.getcwd(), 'dismeme/static/uploads/')

def create_app(test_config=None):
    # Create and configure the app
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY='dev',
        DATABASE=os.path.join(app.instance_path, 'flaskr.sqlite'),
        UPLOAD_FOLDER=UPLOAD_FOLDER,
    )

    if test_config is None:
        # Load the instance config, if it exists, when not testing
        app.config.from_pyfile('config.py', silent=True)
    else:
        # Load the test config if passed in
        app.config.from_mapping(test_config)

    # Ensure the instance folder exists
    try:
        os.makedirs(app.instance_path)
    except OSError:
        pass

    @app.route('/uploads/<name>')
    def download_file(name):
        return send_from_directory(app.config["UPLOAD_FOLDER"], name)

    # Import and register models first
    from . import db
    from .models import register_models
    
    # Register models but defer table creation to app context
    register_models(app, init_tables=False)

    from . import auth
    app.register_blueprint(auth.bp)

    from . import blog
    app.register_blueprint(blog.bp)

    from . import admin
    app.register_blueprint(admin.bp)

    from . import profile
    app.register_blueprint(profile.bp)

    # Initialize database
    db.init_app(app)

    return app
