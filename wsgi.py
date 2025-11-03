import sys
import os

# Add your project directory to the Python path
path = '/home/yourusername/garage-management-system'
if path not in sys.path:
    sys.path.insert(0, path)

# Set environment variables
os.environ['FLASK_ENV'] = 'production'

# Import your application
from app import app as application

# Optional: Initialize database on first run
if not os.path.exists('database/garage.db'):
    from database.init_db import init_database
    init_database()