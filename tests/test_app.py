#!/usr/bin/env python3

import sys
import os

# Add the current directory to Python path so we can import dismeme
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from dismeme import create_app
    
    # Create app instance without passing config (to use defaults)
    app = create_app()
    
    print("Application created successfully")
    
    # Test database initialization - let's see if we can initialize the DB
    with app.app_context():
        print("App context initialized successfully")
        
        # Try to run a basic query
        from dismeme.db import get_db
        db = get_db()
        print("Database connection successful")
        
except Exception as e:
    print(f"Error creating application: {e}")
    import traceback
    traceback.print_exc()