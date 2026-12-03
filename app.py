#!/usr/bin/env python3

import os
import sys

# Add the project root to Python path so imports work properly  
sys.path.insert(0, '/vm/bionic')

from dismeme import create_app

if __name__ == '__main__':
    # Create app with proper configuration
    app = create_app()
    
    print("Starting Flask application...")
    print(f"App created successfully")
    
    try:
        # Run the Flask app with host="0.0.0.0" for external access  
        app.run(host='0.0.0.0', port=5000, debug=True)
        
    except Exception as e:
        print(f"Error running application: {e}")
        import traceback
        traceback.print_exc()