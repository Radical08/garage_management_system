import sqlite3
import os
from werkzeug.security import generate_password_hash

def init_database():
    """Initialize the database with schema and default data"""
    # Get the current directory
    current_dir = os.path.dirname(os.path.abspath(__file__))
    db_path = os.path.join(current_dir, 'garage.db')
    
    # Create database directory if it doesn't exist
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # Read and execute schema - use absolute path
    schema_path = os.path.join(current_dir, 'schema.sql')
    
    if not os.path.exists(schema_path):
        raise FileNotFoundError(f"Schema file not found at: {schema_path}")
    
    with open(schema_path, 'r', encoding='utf-8') as f:
        schema = f.read()
        cursor.executescript(schema)
    
    # Insert default user with new credentials
    # Username: car buddies, Password: chambara
    default_password = generate_password_hash('chambara')
    cursor.execute('''
        INSERT OR REPLACE INTO user (username, password_hash, email, is_active)
        VALUES (?, ?, ?, ?)
    ''', ('car buddies', default_password, 'happytayengwa702@gmail.com', 1))
    
    conn.commit()
    conn.close()
    print(f"Database initialized successfully at: {db_path}")
    print("Default login: username='car buddies', password='chambara'")
    print("Service categories added: Suspension, Engine, Brakes, Transmission, Electrical, Body Work, Air Conditioning, General Maintenance, Diagnostics, Custom Services")

if __name__ == '__main__':
    init_database()