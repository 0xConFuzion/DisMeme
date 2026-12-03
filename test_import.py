#!/usr/bin/env python3

import sys
import os

# Add project path
sys.path.insert(0, '/vm/bionic')

try:
    # Try to directly import from dismeme.__init__
    from dismeme.__init__ import create_app
    
    print("Successfully imported create_app from dismeme.__init__")
    
    # Create the app
    app = create_app()
    print("App created successfully!")
    
except Exception as e:
    print(f"Error: {e}")
    import traceback
    traceback.print_exc()