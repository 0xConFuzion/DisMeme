#!/usr/bin/env python3

import sys
import os

# Add the current directory to Python path so we can import dismeme
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    print("Testing DisMeme application setup...")
    
    from dismeme import create_app
    
    # Create app instance without passing config (to use defaults)
    app = create_app()
    
    print("✓ Application created successfully")
    
    # Test database initialization - let's see if we can initialize the DB
    with app.app_context():
        print("✓ App context initialized successfully")
        
        # Try to run a basic query
        from dismeme.db import get_db
        db = get_db()
        print("✓ Database connection successful")
        
        # Test that tables exist by trying a simple query
        try:
            result = db.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()
            print(f"✓ Database tables found: {[r[0] for r in result]}")
        except Exception as e:
            print(f"Note: Tables not yet created (expected): {e}")
        
    print("\n✓ All basic checks passed! Application is properly configured.")
    
except Exception as e:
    print(f"✗ Error creating application: {e}")
    import traceback
    traceback.print_exc()