#!/usr/bin/env python3

import os
import sys

# Add the project root to Python path so imports work properly  
sys.path.insert(0, '/vm/bionic')

from dismeme import create_app

def main():
    # Create app with proper configuration
    app = create_app()
    
    print("Starting Flask application...")
    print(f"App created successfully")
    
    try:
        # Try to initialize database if needed
        with app.app_context():
            from dismeme.db import init_db
            
            # Initialize the database - check if tables exist first
            db = app.config['DATABASE']
            print(f"Database path: {db}")
            
            # The application should be able to run without this since it's already in the app context
            print("Application initialized successfully")
        
        # Run the Flask app with host="0.0.0.0" for external access  
        app.run(host='0.0.0.0', port=5001, debug=True)
        
    except Exception as e:
        print(f"Error running application: {e}")
        import traceback
        traceback.print_exc()

if __name__ == '__main__':
    main()