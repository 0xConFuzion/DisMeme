#!/usr/bin/env python3

"""
Direct Flask server startup for DisMeme application.
This bypasses some of the import issues in constrained environments.
"""

import os
import sys
from flask import Flask, send_from_directory

# Add project path to Python path
sys.path.insert(0, '/vm/bionic')

def create_app():
    """Create and configure a Flask app instance."""
    
    # Create Flask app
    app = Flask(__name__, instance_relative_config=True)
    
    # Set configuration from environment variables or defaults
    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-key-change-me')
    app.config['DATABASE_URL'] = os.environ.get('DATABASE_URL', 'sqlite:///dismeme.db')
    app.config['UPLOAD_FOLDER'] = '/vm/bionic/dismeme/static/uploads'
    
    # Ensure upload directory exists
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    
    # Add route for serving uploaded files
    @app.route('/uploads/<name>')
    def download_file(name):
        return send_from_directory(app.config["UPLOAD_FOLDER"], name)
    
    # Import and register blueprints (manually)
    try:
        from dismeme import auth, blog, admin, profile
        
        app.register_blueprint(auth.bp)
        app.register_blueprint(blog.bp)
        app.register_blueprint(admin.bp)
        app.register_blueprint(profile.bp)
        
        print("Blueprints registered successfully")
        
    except Exception as e:
        print(f"Error registering blueprints: {e}")
        # Create minimal blueprint structure for testing
        from flask import Blueprint
        bp = Blueprint('test', __name__)
        @bp.route('/')
        def test():
            return "DisMeme app is running!"
        app.register_blueprint(bp)
    
    # Initialize database (try to create if not exists)
    try:
        from dismeme.db import init_app
        init_app(app)
        print("Database initialized successfully")
    except Exception as e:
        print(f"Database initialization error: {e}")
    
    return app

if __name__ == '__main__':
    print("Starting DisMeme Flask server...")
    try:
        app = create_app()
        print("Flask app created successfully!")
        
        # Run the app
        print("Running on http://0.0.0.0:5000")
        app.run(host='0.0.0.0', port=5000, debug=True)
        
    except Exception as e:
        print(f"Error starting server: {e}")
        import traceback
        traceback.print_exc()