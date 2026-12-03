#!/usr/bin/env python3

import os
import sys

# Add the project root to Python path so imports work properly  
sys.path.insert(0, '/vm/bionic')

from dismeme import create_app

def main():
    app = create_app()
    print("Starting Flask application on port 5000...")
    app.run(host='0.0.0.0', port=5000, debug=True)

if __name__ == '__main__':
    main()