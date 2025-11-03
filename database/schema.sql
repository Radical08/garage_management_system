-- User table for authentication
CREATE TABLE IF NOT EXISTS user (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    email TEXT,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Owners table
CREATE TABLE IF NOT EXISTS owner (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT,
    phone TEXT NOT NULL UNIQUE,
    address TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Vehicles table
CREATE TABLE IF NOT EXISTS vehicle (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL,
    make TEXT NOT NULL,
    model TEXT NOT NULL,
    year INTEGER,
    registration_number TEXT UNIQUE NOT NULL,
    vin TEXT UNIQUE,
    color TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (owner_id) REFERENCES owner (id)
);

-- Service categories table
CREATE TABLE IF NOT EXISTS service_category (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT
);

-- Service entries table
CREATE TABLE IF NOT EXISTS service_entry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_id INTEGER NOT NULL,
    entry_date DATE NOT NULL,
    mileage_in INTEGER NOT NULL,
    mileage_out INTEGER,
    status TEXT DEFAULT 'in_shop',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (vehicle_id) REFERENCES vehicle (id)
);

-- Quote table
CREATE TABLE IF NOT EXISTS quote (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    service_entry_id INTEGER NOT NULL,
    quote_number TEXT UNIQUE NOT NULL,
    status TEXT DEFAULT 'draft',
    total_amount DECIMAL(10,2) DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (service_entry_id) REFERENCES service_entry (id)
);

-- Quote items table with categories
CREATE TABLE IF NOT EXISTS quote_item (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    quote_id INTEGER NOT NULL,
    category_id INTEGER,
    description TEXT NOT NULL,
    parts TEXT,
    labor TEXT,
    quantity INTEGER DEFAULT 1,
    unit_price DECIMAL(10,2) NOT NULL,
    status TEXT DEFAULT 'pending',
    is_completed BOOLEAN DEFAULT FALSE,
    FOREIGN KEY (quote_id) REFERENCES quote (id),
    FOREIGN KEY (category_id) REFERENCES service_category (id)
);

-- Invoice table
CREATE TABLE IF NOT EXISTS invoice (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    quote_id INTEGER NOT NULL,
    invoice_number TEXT UNIQUE NOT NULL,
    total_amount DECIMAL(10,2) NOT NULL,
    discount DECIMAL(10,2) DEFAULT 0,
    tax_amount DECIMAL(10,2) DEFAULT 0,
    final_amount DECIMAL(10,2) NOT NULL,
    status TEXT DEFAULT 'unpaid',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (quote_id) REFERENCES quote (id)
);

-- Payment table
CREATE TABLE IF NOT EXISTS payment (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_id INTEGER NOT NULL,
    amount DECIMAL(10,2) NOT NULL,
    payment_method TEXT NOT NULL,
    payment_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    reference TEXT,
    FOREIGN KEY (invoice_id) REFERENCES invoice (id)
);

-- Insert default service categories
INSERT OR IGNORE INTO service_category (name, description) VALUES
('Suspension', 'Suspension system repairs and maintenance'),
('Engine', 'Engine repairs and maintenance'),
('Brakes', 'Brake system repairs'),
('Transmission', 'Transmission system repairs'),
('Electrical', 'Electrical system repairs'),
('Body Work', 'Body repairs and painting'),
('Air Conditioning', 'AC system repairs'),
('General Maintenance', 'Routine maintenance services'),
('Diagnostics', 'Vehicle diagnostic services'),
('Custom Services', 'Custom repair services');

-- Insert default user with new credentials
INSERT OR IGNORE INTO user (username, password_hash, email, is_active) 
VALUES ('car buddies', 'pbkdf2:sha256:260000$K9rBcGd9pJjXwA3Z$hashed_password', 'happytayengwa702@gmail.com', 1);