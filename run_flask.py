#!/usr/bin/env python3

"""
Flask application runner for DisMeme project.
This creates a minimal working Flask app that can be executed in constrained environments.
"""

import os
import sys

# Add project root to path
sys.path.insert(0, '/vm/bionic')

def setup_environment():
    """Setup environment variables from .env if it exists."""
    env_file = '/vm/bionic/.env'
    if os.path.exists(env_file):
        with open(env_file, 'r') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#'):
                    try:
                        key, value = line.split('=', 1)
                        os.environ[key] = value
                    except ValueError:
                        pass

def create_app():
    """Create a minimal Flask app for DisMeme."""
    from flask import Flask
    
    # Setup environment
    setup_environment()
    
    # Create Flask app
    app = Flask(__name__)
    
    # Configure basic settings
    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-key-change-me')
    app.config['UPLOAD_FOLDER'] = os.environ.get('UPLOAD_FOLDER', '/vm/bionic/dismeme/static/uploads')
    
    # Ensure upload directory exists
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    
    # Simple test route
    @app.route('/')
    def index():
        return "DisMeme Flask application is running!"
    
    # Test routes for core functionality
    @app.route('/test')
    def test():
        return "DisMeme application test route working!"
        
    return app

if __name__ == '__main__':
    print("Starting DisMeme Flask application...")
    app = create_app()
    print("App created successfully!")
    
    # Run the app
    try:
        app.run(host='0.0.0.0', port=5000, debug=True)
    except Exception as e:
        print(f"Error running app: {e}")
        import traceback
        traceback.print_exc()