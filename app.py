from flask import Flask, render_template, request, jsonify, send_file, session, redirect, url_for, flash
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
import os
from datetime import datetime, timedelta
import pdfkit
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.application import MIMEApplication
from config import Config
import json
from functools import wraps

app = Flask(__name__)
app.config.from_object(Config)

# Login manager setup
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Please log in to access this page.'

class User(UserMixin):
    def __init__(self, id, username, email):
        self.id = id
        self.username = username
        self.email = email

@login_manager.user_loader
def load_user(user_id):
    conn = get_db_connection()
    user = conn.execute('SELECT * FROM user WHERE id = ?', (user_id,)).fetchone()
    conn.close()
    if user:
        return User(user['id'], user['username'], user['email'])
    return None

def get_db_connection():
    conn = sqlite3.connect('database/garage.db')
    conn.row_factory = sqlite3.Row
    return conn

def format_currency(amount):
    if amount is None:
        return "R0.00"
    return f"R{float(amount):,.2f}"

app.jinja_env.filters['currency'] = format_currency

def generate_quote_number():
    conn = get_db_connection()
    count = conn.execute('SELECT COUNT(*) FROM quote').fetchone()[0]
    conn.close()
    return f"QT{datetime.now().strftime('%Y%m')}{count+1:04d}"

def generate_invoice_number():
    conn = get_db_connection()
    count = conn.execute('SELECT COUNT(*) FROM invoice').fetchone()[0]
    conn.close()
    return f"INV{datetime.now().strftime('%Y%m')}{count+1:04d}"

# Routes
@app.route('/')
def splash():
    return render_template('splash.html')

@app.route('/home')
@login_required
def home():
    return render_template('index.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        conn = get_db_connection()
        user = conn.execute('SELECT * FROM user WHERE username = ?', (username,)).fetchone()
        conn.close()
        
        if user and check_password_hash(user['password_hash'], password):
            user_obj = User(user['id'], user['username'], user['email'])
            login_user(user_obj)
            next_page = request.args.get('next')
            return redirect(next_page or url_for('dashboard'))
        else:
            flash('Invalid username or password', 'error')
    
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('splash'))

@app.route('/dashboard')
@login_required
def dashboard():
    conn = get_db_connection()
    
    # Get today's stats
    today = datetime.now().date()
    vehicles_in_shop = conn.execute(
        'SELECT COUNT(*) FROM service_entry WHERE status = "in_shop"'
    ).fetchone()[0]
    
    pending_quotes = conn.execute(
        'SELECT COUNT(*) FROM quote WHERE status = "draft"'
    ).fetchone()[0]
    
    unpaid_invoices = conn.execute(
        'SELECT COUNT(*) FROM invoice WHERE status = "unpaid"'
    ).fetchone()[0]
    
    monthly_revenue = conn.execute('''
        SELECT COALESCE(SUM(amount), 0) FROM payment 
        WHERE strftime('%Y-%m', payment_date) = strftime('%Y-%m', 'now')
    ''').fetchone()[0]
    
    recent_activities = conn.execute('''
        SELECT v.make, v.model, v.registration_number, o.name as owner_name, 
               se.entry_date, se.status, se.id
        FROM service_entry se
        JOIN vehicle v ON se.vehicle_id = v.id
        JOIN owner o ON v.owner_id = o.id
        ORDER BY se.created_at DESC LIMIT 5
    ''').fetchall()
    
    conn.close()
    
    return render_template('dashboard.html',
                         vehicles_in_shop=vehicles_in_shop,
                         pending_quotes=pending_quotes,
                         unpaid_invoices=unpaid_invoices,
                         monthly_revenue=monthly_revenue,
                         recent_activities=recent_activities,
                         format_currency=format_currency)

# API Routes for new features
@app.route('/api/owners/search')
@login_required
def api_owners_search():
    query = request.args.get('q', '')
    if not query:
        return jsonify({'owners': []})
    
    conn = get_db_connection()
    owners = conn.execute('''
        SELECT id, name, phone, email, address 
        FROM owner 
        WHERE name LIKE ? OR phone LIKE ? OR email LIKE ?
        ORDER BY name LIMIT 10
    ''', (f'%{query}%', f'%{query}%', f'%{query}%')).fetchall()
    
    conn.close()
    
    owners_list = [dict(owner) for owner in owners]
    return jsonify({'owners': owners_list})

@app.route('/api/vehicles/check-registration')
@login_required
def api_check_registration():
    reg = request.args.get('reg', '')
    if not reg:
        return jsonify({'exists': False})
    
    conn = get_db_connection()
    vehicle = conn.execute(
        'SELECT id FROM vehicle WHERE registration_number = ?', (reg,)
    ).fetchone()
    conn.close()
    
    return jsonify({'exists': vehicle is not None})

@app.route('/api/vehicles/check-vin')
@login_required
def api_check_vin():
    vin = request.args.get('vin', '')
    if not vin:
        return jsonify({'exists': False})
    
    conn = get_db_connection()
    vehicle = conn.execute(
        'SELECT id FROM vehicle WHERE vin = ?', (vin,)
    ).fetchone()
    conn.close()
    
    return jsonify({'exists': vehicle is not None})

# Vehicle Routes
@app.route('/vehicles')
@login_required
def vehicles():
    conn = get_db_connection()
    vehicles = conn.execute('''
        SELECT v.*, o.name as owner_name, se.status as current_status
        FROM vehicle v
        LEFT JOIN owner o ON v.owner_id = o.id
        LEFT JOIN service_entry se ON v.id = se.vehicle_id AND se.status = "in_shop"
        ORDER BY v.created_at DESC
    ''').fetchall()
    conn.close()
    return render_template('vehicles/vehicles.html', vehicles=vehicles)

@app.route('/vehicles/add', methods=['GET', 'POST'])
@login_required
def add_vehicle():
    if request.method == 'POST':
        # Check if using existing customer or new customer
        owner_id = request.form.get('owner_id')
        owner_name = request.form.get('owner_name')
        owner_phone = request.form.get('owner_phone')
        owner_email = request.form.get('owner_email', '')
        owner_address = request.form.get('owner_address', '')
        
        make = request.form['make']
        model = request.form['model']
        year = request.form.get('year', '')
        registration_number = request.form['registration_number']
        vin = request.form.get('vin', '')
        color = request.form.get('color', '')
        mileage_in = request.form['mileage_in']
        
        conn = get_db_connection()
        
        # If no owner_id provided, create new owner
        if not owner_id:
            # Check if owner with same phone already exists
            existing_owner = conn.execute(
                'SELECT id FROM owner WHERE phone = ?', (owner_phone,)
            ).fetchone()
            
            if existing_owner:
                owner_id = existing_owner['id']
                flash('Customer with this phone number already exists. Vehicle added to existing customer.', 'info')
            else:
                # Create new owner
                cursor = conn.cursor()
                cursor.execute('''
                    INSERT INTO owner (name, email, phone, address)
                    VALUES (?, ?, ?, ?)
                ''', (owner_name, owner_email, owner_phone, owner_address))
                owner_id = cursor.lastrowid
                flash('New customer created successfully!', 'success')
        else:
            # Use existing owner
            owner = conn.execute('SELECT name FROM owner WHERE id = ?', (owner_id,)).fetchone()
            flash(f'Vehicle added to existing customer: {owner["name"]}', 'success')
        
        # Check for duplicate registration number
        existing_reg = conn.execute(
            'SELECT id FROM vehicle WHERE registration_number = ?', (registration_number,)
        ).fetchone()
        
        if existing_reg:
            flash('This registration number already exists! Please use a different one.', 'error')
            conn.close()
            return redirect(url_for('add_vehicle'))
        
        # Check for duplicate VIN if provided
        if vin:
            existing_vin = conn.execute(
                'SELECT id FROM vehicle WHERE vin = ?', (vin,)
            ).fetchone()
            if existing_vin:
                flash('This VIN already exists! Please use a different one.', 'error')
                conn.close()
                return redirect(url_for('add_vehicle'))
        
        # Create vehicle
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO vehicle (owner_id, make, model, year, registration_number, vin, color)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (owner_id, make, model, year, registration_number, vin, color))
        vehicle_id = cursor.lastrowid
        
        # Create service entry
        cursor.execute('''
            INSERT INTO service_entry (vehicle_id, entry_date, mileage_in, status)
            VALUES (?, ?, ?, ?)
        ''', (vehicle_id, datetime.now().date(), mileage_in, 'in_shop'))
        
        conn.commit()
        conn.close()
        
        flash('Vehicle added successfully!', 'success')
        return redirect(url_for('vehicles'))
    
    # Pre-fill customer if provided in URL
    customer_id = request.args.get('customer_id')
    customer_data = None
    if customer_id:
        conn = get_db_connection()
        customer_data = conn.execute('SELECT * FROM owner WHERE id = ?', (customer_id,)).fetchone()
        conn.close()
    
    return render_template('vehicles/add_vehicle.html', customer_data=customer_data)

@app.route('/vehicles/<int:vehicle_id>')
@login_required
def vehicle_detail(vehicle_id):
    conn = get_db_connection()
    vehicle = conn.execute('''
        SELECT v.*, o.name as owner_name, o.phone as owner_phone, 
               o.email as owner_email, o.address as owner_address
        FROM vehicle v
        JOIN owner o ON v.owner_id = o.id
        WHERE v.id = ?
    ''', (vehicle_id,)).fetchone()
    
    service_history = conn.execute('''
        SELECT se.*, q.id as quote_id, q.quote_number, i.invoice_number, i.status as invoice_status
        FROM service_entry se
        LEFT JOIN quote q ON se.id = q.service_entry_id
        LEFT JOIN invoice i ON q.id = i.quote_id
        WHERE se.vehicle_id = ?
        ORDER BY se.entry_date DESC
    ''', (vehicle_id,)).fetchall()
    
    conn.close()
    
    return render_template('vehicles/vehicle_detail.html', 
                         vehicle=vehicle, 
                         service_history=service_history)

@app.route('/vehicles/<int:vehicle_id>/history')
@login_required
def vehicle_history(vehicle_id):
    conn = get_db_connection()
    vehicle = conn.execute('''
        SELECT v.*, o.name as owner_name
        FROM vehicle v
        JOIN owner o ON v.owner_id = o.id
        WHERE v.id = ?
    ''', (vehicle_id,)).fetchone()
    
    service_history = conn.execute('''
        SELECT se.*, q.id as quote_id, q.quote_number, i.invoice_number, 
               i.final_amount as total_cost, i.status as invoice_status
        FROM service_entry se
        LEFT JOIN quote q ON se.id = q.service_entry_id
        LEFT JOIN invoice i ON q.id = i.quote_id
        WHERE se.vehicle_id = ?
        ORDER BY se.entry_date DESC
    ''', (vehicle_id,)).fetchall()
    
    conn.close()
    
    return render_template('vehicles/vehicle_history.html', 
                         vehicle=vehicle, 
                         service_history=service_history)

# Owner Routes
@app.route('/owners')
@login_required
def owners():
    conn = get_db_connection()
    owners = conn.execute('''
        SELECT o.*, COUNT(v.id) as vehicle_count,
               COALESCE(SUM(i.final_amount - COALESCE(p.total_paid, 0)), 0) as total_balance
        FROM owner o
        LEFT JOIN vehicle v ON o.id = v.owner_id
        LEFT JOIN service_entry se ON v.id = se.vehicle_id
        LEFT JOIN quote q ON se.id = q.service_entry_id
        LEFT JOIN invoice i ON q.id = i.quote_id
        LEFT JOIN (
            SELECT invoice_id, SUM(amount) as total_paid 
            FROM payment 
            GROUP BY invoice_id
        ) p ON i.id = p.invoice_id
        GROUP BY o.id
        ORDER BY o.created_at DESC
    ''').fetchall()
    conn.close()
    return render_template('owners/owners.html', owners=owners, format_currency=format_currency)

@app.route('/owners/add', methods=['GET', 'POST'])
@login_required
def add_owner():
    if request.method == 'POST':
        name = request.form['name']
        phone = request.form['phone']
        email = request.form.get('email', '')
        address = request.form.get('address', '')
        
        conn = get_db_connection()
        
        # Check for duplicate phone
        existing_owner = conn.execute(
            'SELECT id FROM owner WHERE phone = ?', (phone,)
        ).fetchone()
        
        if existing_owner:
            flash('Customer with this phone number already exists!', 'error')
            conn.close()
            return redirect(url_for('add_owner'))
        
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO owner (name, phone, email, address)
            VALUES (?, ?, ?, ?)
        ''', (name, phone, email, address))
        conn.commit()
        conn.close()
        
        flash('Customer added successfully!', 'success')
        return redirect(url_for('owners'))
    
    return render_template('owners/add_owner.html')

@app.route('/owners/<int:owner_id>')
@login_required
def owner_detail(owner_id):
    conn = get_db_connection()
    owner = conn.execute('SELECT * FROM owner WHERE id = ?', (owner_id,)).fetchone()
    vehicles = conn.execute('''
        SELECT * FROM vehicle WHERE owner_id = ? ORDER BY created_at DESC
    ''', (owner_id,)).fetchall()
    conn.close()
    
    return render_template('owners/owner_detail.html', owner=owner, vehicles=vehicles)

# Customer Account Route (Detailed View)
@app.route('/customers/<int:customer_id>')
@login_required
def customer_account(customer_id):
    conn = get_db_connection()
    
    # Get customer details
    customer = conn.execute('SELECT * FROM owner WHERE id = ?', (customer_id,)).fetchone()
    
    # Get vehicles with balances
    vehicles = conn.execute('''
        SELECT v.*, 
               COALESCE(SUM(i.final_amount - COALESCE(p.total_paid, 0)), 0) as balance,
               se.status as current_status
        FROM vehicle v
        LEFT JOIN service_entry se ON v.id = se.vehicle_id AND se.status = 'in_shop'
        LEFT JOIN quote q ON se.id = q.service_entry_id
        LEFT JOIN invoice i ON q.id = i.quote_id
        LEFT JOIN (
            SELECT invoice_id, SUM(amount) as total_paid 
            FROM payment 
            GROUP BY invoice_id
        ) p ON i.id = p.invoice_id
        WHERE v.owner_id = ?
        GROUP BY v.id
        ORDER BY v.created_at DESC
    ''', (customer_id,)).fetchall()
    
    # Get recent invoices
    recent_invoices = conn.execute('''
        SELECT i.*, v.make, v.model, v.registration_number,
               COALESCE(SUM(p.amount), 0) as paid_amount,
               (i.final_amount - COALESCE(SUM(p.amount), 0)) as balance
        FROM invoice i
        JOIN quote q ON i.quote_id = q.id
        JOIN service_entry se ON q.service_entry_id = se.id
        JOIN vehicle v ON se.vehicle_id = v.id
        LEFT JOIN payment p ON i.id = p.invoice_id
        WHERE v.owner_id = ?
        GROUP BY i.id
        ORDER BY i.created_at DESC
        LIMIT 10
    ''', (customer_id,)).fetchall()
    
    # Calculate totals
    total_invoices = len(recent_invoices)
    total_paid = sum(invoice['paid_amount'] for invoice in recent_invoices)
    total_balance = sum(invoice['balance'] for invoice in recent_invoices)
    
    conn.close()
    
    return render_template('owners/customer_account.html',
                         customer=customer,
                         vehicles=vehicles,
                         recent_invoices=recent_invoices,
                         total_invoices=total_invoices,
                         total_paid=total_paid,
                         total_balance=total_balance,
                         format_currency=format_currency)

# Send Balance Email
@app.route('/customers/<int:customer_id>/send-balance')
@login_required
def send_balance_email(customer_id):
    conn = get_db_connection()
    
    # Get customer details
    customer = conn.execute('SELECT * FROM owner WHERE id = ?', (customer_id,)).fetchone()
    
    if not customer or not customer['email']:
        flash('Customer not found or no email address provided.', 'error')
        conn.close()
        return redirect(url_for('search'))
    
    # Get vehicles with balances
    vehicles = conn.execute('''
        SELECT v.*, 
               COALESCE(SUM(i.final_amount - COALESCE(p.total_paid, 0)), 0) as balance
        FROM vehicle v
        LEFT JOIN service_entry se ON v.id = se.vehicle_id
        LEFT JOIN quote q ON se.id = q.service_entry_id
        LEFT JOIN invoice i ON q.id = i.quote_id
        LEFT JOIN (
            SELECT invoice_id, SUM(amount) as total_paid 
            FROM payment 
            GROUP BY invoice_id
        ) p ON i.id = p.invoice_id
        WHERE v.owner_id = ?
        GROUP BY v.id
    ''', (customer_id,)).fetchall()
    
    # Get outstanding invoices
    outstanding_invoices = conn.execute('''
        SELECT i.*, v.make, v.model, v.registration_number,
               COALESCE(SUM(p.amount), 0) as paid_amount,
               (i.final_amount - COALESCE(SUM(p.amount), 0)) as balance
        FROM invoice i
        JOIN quote q ON i.quote_id = q.id
        JOIN service_entry se ON q.service_entry_id = se.id
        JOIN vehicle v ON se.vehicle_id = v.id
        LEFT JOIN payment p ON i.id = p.invoice_id
        WHERE v.owner_id = ? AND (i.final_amount - COALESCE(SUM(p.amount), 0)) > 0
        GROUP BY i.id
        HAVING balance > 0
    ''', (customer_id,)).fetchall()
    
    total_balance = sum(vehicle['balance'] for vehicle in vehicles)
    
    # Generate email content
    subject = f"Account Balance Statement - THE CAR BUDDIES"
    
    # Create detailed email body
    email_body = f"""
    <html>
    <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
        <div style="max-width: 600px; margin: 0 auto; padding: 20px; border: 1px solid #ddd; border-radius: 10px;">
            <div style="text-align: center; background: #007bff; color: white; padding: 20px; border-radius: 10px 10px 0 0;">
                <h1 style="margin: 0;">THE CAR BUDDIES</h1>
                <p style="margin: 5px 0;">Account Balance Statement</p>
            </div>
            
            <div style="padding: 20px;">
                <h2>Dear {customer['name']},</h2>
                
                <p>Here is your current account balance statement as of {datetime.now().strftime('%Y-%m-%d')}:</p>
                
                <div style="background: #f8f9fa; padding: 15px; border-radius: 5px; margin: 20px 0;">
                    <h3 style="color: #007bff; margin-top: 0;">Account Summary</h3>
                    <p><strong>Total Outstanding Balance:</strong> <span style="color: #dc3545; font-size: 1.2em;">R{total_balance:,.2f}</span></p>
                    <p><strong>Number of Vehicles:</strong> {len(vehicles)}</p>
                    <p><strong>Outstanding Invoices:</strong> {len(outstanding_invoices)}</p>
                </div>
                
                <h3>Vehicle Details:</h3>
                <table style="width: 100%; border-collapse: collapse; margin: 15px 0;">
                    <thead>
                        <tr style="background: #007bff; color: white;">
                            <th style="padding: 10px; text-align: left; border: 1px solid #ddd;">Vehicle</th>
                            <th style="padding: 10px; text-align: left; border: 1px solid #ddd;">Registration</th>
                            <th style="padding: 10px; text-align: right; border: 1px solid #ddd;">Balance</th>
                        </tr>
                    </thead>
                    <tbody>
    """
    
    for vehicle in vehicles:
        email_body += f"""
                        <tr>
                            <td style="padding: 10px; border: 1px solid #ddd;">{vehicle['make']} {vehicle['model']}</td>
                            <td style="padding: 10px; border: 1px solid #ddd;">{vehicle['registration_number']}</td>
                            <td style="padding: 10px; text-align: right; border: 1px solid #ddd;">R{vehicle['balance']:,.2f}</td>
                        </tr>
        """
    
    email_body += f"""
                    </tbody>
                </table>
                
                {f'''
                <h3>Outstanding Invoices:</h3>
                <table style="width: 100%; border-collapse: collapse; margin: 15px 0;">
                    <thead>
                        <tr style="background: #28a745; color: white;">
                            <th style="padding: 10px; text-align: left; border: 1px solid #ddd;">Invoice #</th>
                            <th style="padding: 10px; text-align: left; border: 1px solid #ddd;">Vehicle</th>
                            <th style="padding: 10px; text-align: right; border: 1px solid #ddd;">Amount Due</th>
                        </tr>
                    </thead>
                    <tbody>
                ''' if outstanding_invoices else ''}
    """
    
    for invoice in outstanding_invoices:
        email_body += f"""
                        <tr>
                            <td style="padding: 10px; border: 1px solid #ddd;">{invoice['invoice_number']}</td>
                            <td style="padding: 10px; border: 1px solid #ddd;">{invoice['make']} {invoice['model']}</td>
                            <td style="padding: 10px; text-align: right; border: 1px solid #ddd;">R{invoice['balance']:,.2f}</td>
                        </tr>
        """
    
    if outstanding_invoices:
        email_body += """
                    </tbody>
                </table>
        """
    
    email_body += f"""
                <div style="background: #fff3cd; padding: 15px; border-radius: 5px; margin: 20px 0;">
                    <h4 style="color: #856404; margin-top: 0;">Payment Instructions</h4>
                    <p>Please make payments to:</p>
                    <p><strong>THE CAR BUDDIES</strong><br>
                    {app.config['GARAGE_ADDRESS']}<br>
                    Phone: {app.config['GARAGE_PHONE1']} / {app.config['GARAGE_PHONE2']}<br>
                    Email: {app.config['GARAGE_EMAIL']}</p>
                    
                    <p><strong>Accepted Payment Methods:</strong> Cash, EcoCash</p>
                </div>
                
                <p>If you have any questions about your account, please don't hesitate to contact us.</p>
                
                <p>Best regards,<br>
                <strong>The Team at THE CAR BUDDIES</strong></p>
                
                <hr style="margin: 30px 0;">
                <p style="text-align: center; color: #666; font-size: 0.9em;">
                    This is an automated message. Please do not reply to this email.
                </p>
            </div>
        </div>
    </body>
    </html>
    """
    
    # Send email
    if send_email(customer['email'], subject, email_body):
        flash(f'Balance statement sent successfully to {customer["email"]}', 'success')
    else:
        flash('Failed to send balance statement. Please check email configuration.', 'error')
    
    conn.close()
    return redirect(url_for('customer_account', customer_id=customer_id))

# Quote Routes with Categories
@app.route('/quotes')
@login_required
def quotes():
    conn = get_db_connection()
    quotes = conn.execute('''
        SELECT q.*, v.make, v.model, v.registration_number, o.name as owner_name
        FROM quote q
        JOIN service_entry se ON q.service_entry_id = se.id
        JOIN vehicle v ON se.vehicle_id = v.id
        JOIN owner o ON v.owner_id = o.id
        ORDER BY q.created_at DESC
    ''').fetchall()
    conn.close()
    return render_template('quotes/quotes.html', quotes=quotes)

@app.route('/quotes/create', methods=['GET', 'POST'])
@login_required
def create_quote():
    if request.method == 'POST':
        vehicle_id = request.form['vehicle_id']
        categories = request.form.getlist('categories[]')
        descriptions = request.form.getlist('descriptions[]')
        parts = request.form.getlist('parts[]')
        labor = request.form.getlist('labor[]')
        quantities = request.form.getlist('quantities[]')
        prices = request.form.getlist('prices[]')
        statuses = request.form.getlist('statuses[]')
        mileage_in = request.form['mileage_in']
        
        conn = get_db_connection()
        
        # Create service entry
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO service_entry (vehicle_id, entry_date, mileage_in, status)
            VALUES (?, ?, ?, ?)
        ''', (vehicle_id, datetime.now().date(), mileage_in, 'in_shop'))
        service_entry_id = cursor.lastrowid
        
        # Create quote
        quote_number = generate_quote_number()
        cursor.execute('''
            INSERT INTO quote (service_entry_id, quote_number, status)
            VALUES (?, ?, ?)
        ''', (service_entry_id, quote_number, 'draft'))
        quote_id = cursor.lastrowid
        
        total_amount = 0
        
        # Add quote items with categories
        for i, category_id in enumerate(categories):
            if category_id and descriptions[i] and prices[i]:
                quantity = int(quantities[i]) if quantities[i] else 1
                unit_price = float(prices[i])
                item_total = unit_price * quantity
                total_amount += item_total
                
                cursor.execute('''
                    INSERT INTO quote_item (quote_id, category_id, description, parts, labor, quantity, unit_price, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ''', (quote_id, category_id, descriptions[i], parts[i], labor[i], quantity, unit_price, statuses[i]))
        
        # Update quote total
        cursor.execute('UPDATE quote SET total_amount = ? WHERE id = ?', (total_amount, quote_id))
        
        conn.commit()
        conn.close()
        
        flash('Quote created successfully!', 'success')
        return redirect(url_for('quote_detail', quote_id=quote_id))
    
    conn = get_db_connection()
    vehicles = conn.execute('''
        SELECT v.id, v.make, v.model, v.registration_number, o.name as owner_name
        FROM vehicle v
        JOIN owner o ON v.owner_id = o.id
        WHERE v.id NOT IN (SELECT vehicle_id FROM service_entry WHERE status = "in_shop")
        OR v.id IN (SELECT vehicle_id FROM service_entry WHERE status = "in_shop" AND id NOT IN (SELECT service_entry_id FROM quote))
    ''').fetchall()
    
    categories = conn.execute('SELECT * FROM service_category ORDER BY name').fetchall()
    conn.close()
    
    return render_template('quotes/create_quote.html', vehicles=vehicles, categories=categories)

@app.route('/quotes/<int:quote_id>')
@login_required
def quote_detail(quote_id):
    conn = get_db_connection()
    quote = conn.execute('''
        SELECT q.*, v.make, v.model, v.registration_number, o.name as owner_name,
               o.phone as owner_phone, o.email as owner_email, se.mileage_in
        FROM quote q
        JOIN service_entry se ON q.service_entry_id = se.id
        JOIN vehicle v ON se.vehicle_id = v.id
        JOIN owner o ON v.owner_id = o.id
        WHERE q.id = ?
    ''', (quote_id,)).fetchone()
    
    items = conn.execute('''
        SELECT qi.*, sc.name as category_name
        FROM quote_item qi
        LEFT JOIN service_category sc ON qi.category_id = sc.id
        WHERE qi.quote_id = ?
        ORDER BY qi.id
    ''', (quote_id,)).fetchall()
    
    conn.close()
    
    return render_template('quotes/quote_detail.html', quote=quote, items=items)

@app.route('/quotes/<int:quote_id>/send', methods=['POST'])
@login_required
def send_quote(quote_id):
    conn = get_db_connection()
    quote = conn.execute('''
        SELECT q.*, v.make, v.model, v.registration_number, o.name as owner_name,
               o.email as owner_email, se.mileage_in
        FROM quote q
        JOIN service_entry se ON q.service_entry_id = se.id
        JOIN vehicle v ON se.vehicle_id = v.id
        JOIN owner o ON v.owner_id = o.id
        WHERE q.id = ?
    ''', (quote_id,)).fetchone()
    
    items = conn.execute('''
        SELECT qi.*, sc.name as category_name
        FROM quote_item qi
        LEFT JOIN service_category sc ON qi.category_id = sc.id
        WHERE qi.quote_id = ?
    ''', (quote_id,)).fetchall()
    
    conn.close()
    
    # Generate PDF
    pdf_content = render_template('quotes/quote_pdf.html', 
                                quote=quote, 
                                items=items,
                                garage_name=app.config['GARAGE_NAME'],
                                garage_address=app.config['GARAGE_ADDRESS'],
                                garage_phone1=app.config['GARAGE_PHONE1'],
                                garage_phone2=app.config['GARAGE_PHONE2'],
                                garage_email=app.config['GARAGE_EMAIL'],
                                format_currency=format_currency)
    
    pdf_path = f'temp/quote_{quote_id}.pdf'
    os.makedirs('temp', exist_ok=True)
    
    try:
        # Configure pdfkit for Windows
        try:
            config = pdfkit.configuration(wkhtmltopdf=r'C:\Program Files\wkhtmltopdf\bin\wkhtmltopdf.exe')
            pdfkit.from_string(pdf_content, pdf_path, configuration=config)
        except:
            # Fallback without configuration
            pdfkit.from_string(pdf_content, pdf_path)
        
        # Send email
        if quote['owner_email'] and send_email(quote['owner_email'], f'Quotation {quote["quote_number"]} - THE CAR BUDDIES', 
                     'Please find your quotation attached.', pdf_path):
            # Update quote status
            conn = get_db_connection()
            conn.execute('UPDATE quote SET status = "sent" WHERE id = ?', (quote_id,))
            conn.commit()
            conn.close()
            
            flash('Quote sent successfully!', 'success')
        else:
            if not quote['owner_email']:
                flash('No email address provided for the customer. Quote saved but not sent.', 'warning')
            else:
                flash('Failed to send quote. Please check email configuration.', 'error')
    except Exception as e:
        flash(f'Error generating PDF: {str(e)}', 'error')
    
    return redirect(url_for('quote_detail', quote_id=quote_id))

# Invoice Routes
@app.route('/invoices')
@login_required
def invoices():
    conn = get_db_connection()
    invoices = conn.execute('''
        SELECT i.*, v.make, v.model, v.registration_number, o.name as owner_name,
               (SELECT COALESCE(SUM(amount), 0) FROM payment WHERE invoice_id = i.id) as paid_amount
        FROM invoice i
        JOIN quote q ON i.quote_id = q.id
        JOIN service_entry se ON q.service_entry_id = se.id
        JOIN vehicle v ON se.vehicle_id = v.id
        JOIN owner o ON v.owner_id = o.id
        ORDER BY i.created_at DESC
    ''').fetchall()
    conn.close()
    return render_template('invoices/invoices.html', invoices=invoices, format_currency=format_currency)

@app.route('/invoices/create/<int:quote_id>', methods=['GET', 'POST'])
@login_required
def create_invoice(quote_id):
    if request.method == 'POST':
        discount = float(request.form.get('discount', 0))
        tax_rate = float(request.form.get('tax_rate', 15))
        
        conn = get_db_connection()
        quote = conn.execute('SELECT total_amount FROM quote WHERE id = ?', (quote_id,)).fetchone()
        
        tax_amount = (quote['total_amount'] - discount) * (tax_rate / 100)
        final_amount = quote['total_amount'] - discount + tax_amount
        
        invoice_number = generate_invoice_number()
        
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO invoice (quote_id, invoice_number, total_amount, discount, tax_amount, final_amount)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (quote_id, invoice_number, quote['total_amount'], discount, tax_amount, final_amount))
        
        invoice_id = cursor.lastrowid
        
        # Update quote status
        cursor.execute('UPDATE quote SET status = "invoiced" WHERE id = ?', (quote_id,))
        
        conn.commit()
        conn.close()
        
        flash('Invoice created successfully!', 'success')
        return redirect(url_for('invoice_detail', invoice_id=invoice_id))
    
    conn = get_db_connection()
    quote = conn.execute('''
        SELECT q.*, v.make, v.model, v.registration_number, o.name as owner_name
        FROM quote q
        JOIN service_entry se ON q.service_entry_id = se.id
        JOIN vehicle v ON se.vehicle_id = v.id
        JOIN owner o ON v.owner_id = o.id
        WHERE q.id = ?
    ''', (quote_id,)).fetchone()
    
    items = conn.execute('''
        SELECT qi.*, sc.name as category_name
        FROM quote_item qi
        LEFT JOIN service_category sc ON qi.category_id = sc.id
        WHERE qi.quote_id = ?
    ''', (quote_id,)).fetchall()
    
    conn.close()
    
    return render_template('invoices/create_invoice.html', quote=quote, items=items)

@app.route('/invoices/<int:invoice_id>')
@login_required
def invoice_detail(invoice_id):
    conn = get_db_connection()
    invoice = conn.execute('''
        SELECT i.*, v.make, v.model, v.registration_number, o.name as owner_name, o.email as owner_email,
               o.phone as owner_phone, q.quote_number
        FROM invoice i
        JOIN quote q ON i.quote_id = q.id
        JOIN service_entry se ON q.service_entry_id = se.id
        JOIN vehicle v ON se.vehicle_id = v.id
        JOIN owner o ON v.owner_id = o.id
        WHERE i.id = ?
    ''', (invoice_id,)).fetchone()
    
    items = conn.execute('''
        SELECT qi.*, sc.name as category_name
        FROM quote_item qi
        LEFT JOIN service_category sc ON qi.category_id = sc.id
        WHERE qi.quote_id = (SELECT quote_id FROM invoice WHERE id = ?)
    ''', (invoice_id,)).fetchall()
    
    payments = conn.execute('''
        SELECT * FROM payment WHERE invoice_id = ? ORDER BY payment_date DESC
    ''', (invoice_id,)).fetchall()
    
    paid_amount = conn.execute(
        'SELECT COALESCE(SUM(amount), 0) FROM payment WHERE invoice_id = ?', (invoice_id,)
    ).fetchone()[0]
    
    conn.close()
    
    return render_template('invoices/invoice_detail.html', 
                         invoice=invoice, 
                         items=items, 
                         payments=payments,
                         paid_amount=paid_amount,
                         format_currency=format_currency)

@app.route('/invoices/<int:invoice_id>/send', methods=['POST'])
@login_required
def send_invoice(invoice_id):
    conn = get_db_connection()
    invoice = conn.execute('''
        SELECT i.*, v.make, v.model, v.registration_number, o.name as owner_name, o.email as owner_email
        FROM invoice i
        JOIN quote q ON i.quote_id = q.id
        JOIN service_entry se ON q.service_entry_id = se.id
        JOIN vehicle v ON se.vehicle_id = v.id
        JOIN owner o ON v.owner_id = o.id
        WHERE i.id = ?
    ''', (invoice_id,)).fetchone()
    
    items = conn.execute('''
        SELECT qi.*, sc.name as category_name
        FROM quote_item qi
        LEFT JOIN service_category sc ON qi.category_id = sc.id
        WHERE qi.quote_id = (SELECT quote_id FROM invoice WHERE id = ?)
    ''', (invoice_id,)).fetchall()
    
    paid_amount = conn.execute(
        'SELECT COALESCE(SUM(amount), 0) FROM payment WHERE invoice_id = ?', (invoice_id,)
    ).fetchone()[0]
    
    conn.close()
    
    # Generate PDF
    pdf_content = render_template('invoices/invoice_pdf.html', 
                                invoice=invoice, 
                                items=items,
                                paid_amount=paid_amount,
                                garage_name=app.config['GARAGE_NAME'],
                                garage_address=app.config['GARAGE_ADDRESS'],
                                garage_phone1=app.config['GARAGE_PHONE1'],
                                garage_phone2=app.config['GARAGE_PHONE2'],
                                garage_email=app.config['GARAGE_EMAIL'],
                                format_currency=format_currency)
    
    pdf_path = f'temp/invoice_{invoice_id}.pdf'
    os.makedirs('temp', exist_ok=True)
    
    try:
        # Configure pdfkit for Windows
        try:
            config = pdfkit.configuration(wkhtmltopdf=r'C:\Program Files\wkhtmltopdf\bin\wkhtmltopdf.exe')
            pdfkit.from_string(pdf_content, pdf_path, configuration=config)
        except:
            # Fallback without configuration
            pdfkit.from_string(pdf_content, pdf_path)
        
        # Send email
        if invoice['owner_email'] and send_email(invoice['owner_email'], f'Invoice {invoice["invoice_number"]} - THE CAR BUDDIES', 
                     'Please find your invoice attached.', pdf_path):
            flash('Invoice sent successfully!', 'success')
        else:
            if not invoice['owner_email']:
                flash('No email address provided for the customer. Invoice saved but not sent.', 'warning')
            else:
                flash('Failed to send invoice. Please check email configuration.', 'error')
    except Exception as e:
        flash(f'Error generating PDF: {str(e)}', 'error')
    
    return redirect(url_for('invoice_detail', invoice_id=invoice_id))

# Payment Routes
@app.route('/payments')
@login_required
def payments():
    conn = get_db_connection()
    payments = conn.execute('''
        SELECT p.*, i.invoice_number, v.make, v.model, v.registration_number, o.name as owner_name
        FROM payment p
        JOIN invoice i ON p.invoice_id = i.id
        JOIN quote q ON i.quote_id = q.id
        JOIN service_entry se ON q.service_entry_id = se.id
        JOIN vehicle v ON se.vehicle_id = v.id
        JOIN owner o ON v.owner_id = o.id
        ORDER BY p.payment_date DESC
    ''').fetchall()
    conn.close()
    return render_template('payments/payments.html', payments=payments, format_currency=format_currency)

@app.route('/payments/record/<int:invoice_id>', methods=['GET', 'POST'])
@login_required
def record_payment(invoice_id):
    if request.method == 'POST':
        amount = float(request.form['amount'])
        payment_method = request.form['payment_method']
        reference = request.form.get('reference', '')
        
        conn = get_db_connection()
        invoice = conn.execute('SELECT final_amount FROM invoice WHERE id = ?', (invoice_id,)).fetchone()
        paid_amount = conn.execute(
            'SELECT COALESCE(SUM(amount), 0) FROM payment WHERE invoice_id = ?', (invoice_id,)
        ).fetchone()[0]
        
        remaining_balance = invoice['final_amount'] - paid_amount
        
        if amount > remaining_balance:
            flash('Payment amount exceeds remaining balance!', 'error')
            return redirect(url_for('record_payment', invoice_id=invoice_id))
        
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO payment (invoice_id, amount, payment_method, reference)
            VALUES (?, ?, ?, ?)
        ''', (invoice_id, amount, payment_method, reference))
        
        # Update invoice status if fully paid
        new_paid_amount = paid_amount + amount
        if new_paid_amount >= invoice['final_amount']:
            cursor.execute('UPDATE invoice SET status = "paid" WHERE id = ?', (invoice_id,))
        else:
            cursor.execute('UPDATE invoice SET status = "partial" WHERE id = ?', (invoice_id,))
        
        conn.commit()
        conn.close()
        
        flash('Payment recorded successfully!', 'success')
        return redirect(url_for('invoice_detail', invoice_id=invoice_id))
    
    conn = get_db_connection()
    invoice = conn.execute('''
        SELECT i.*, v.make, v.model, v.registration_number, o.name as owner_name, o.email as owner_email
        FROM invoice i
        JOIN quote q ON i.quote_id = q.id
        JOIN service_entry se ON q.service_entry_id = se.id
        JOIN vehicle v ON se.vehicle_id = v.id
        JOIN owner o ON v.owner_id = o.id
        WHERE i.id = ?
    ''', (invoice_id,)).fetchone()
    
    paid_amount = conn.execute(
        'SELECT COALESCE(SUM(amount), 0) FROM payment WHERE invoice_id = ?', (invoice_id,)
    ).fetchone()[0]
    
    conn.close()
    
    return render_template('payments/record_payment.html', 
                         invoice=invoice, 
                         paid_amount=paid_amount,
                         format_currency=format_currency)

@app.route('/payments/<int:payment_id>/receipt')
@login_required
def payment_receipt(payment_id):
    conn = get_db_connection()
    payment = conn.execute('''
        SELECT p.*, i.invoice_number, i.final_amount, v.make, v.model, v.registration_number,
               o.name as owner_name, o.phone as owner_phone, o.email as owner_email
        FROM payment p
        JOIN invoice i ON p.invoice_id = i.id
        JOIN quote q ON i.quote_id = q.id
        JOIN service_entry se ON q.service_entry_id = se.id
        JOIN vehicle v ON se.vehicle_id = v.id
        JOIN owner o ON v.owner_id = o.id
        WHERE p.id = ?
    ''', (payment_id,)).fetchone()
    
    paid_amount = conn.execute('''
        SELECT COALESCE(SUM(amount), 0) FROM payment 
        WHERE invoice_id = ? AND payment_date <= ?
    ''', (payment['invoice_id'], payment['payment_date'])).fetchone()[0]
    
    conn.close()
    
    # Generate PDF receipt
    pdf_content = render_template('payments/receipt_pdf.html', 
                                payment=payment,
                                invoice={'invoice_number': payment['invoice_number'], 'final_amount': payment['final_amount']},
                                paid_amount=paid_amount,
                                garage_name=app.config['GARAGE_NAME'],
                                garage_address=app.config['GARAGE_ADDRESS'],
                                garage_phone1=app.config['GARAGE_PHONE1'],
                                garage_phone2=app.config['GARAGE_PHONE2'],
                                garage_email=app.config['GARAGE_EMAIL'],
                                format_currency=format_currency)
    
    pdf_path = f'temp/receipt_{payment_id}.pdf'
    
    try:
        # Configure pdfkit for Windows
        try:
            config = pdfkit.configuration(wkhtmltopdf=r'C:\Program Files\wkhtmltopdf\bin\wkhtmltopdf.exe')
            pdfkit.from_string(pdf_content, pdf_path, configuration=config)
        except:
            # Fallback without configuration
            pdfkit.from_string(pdf_content, pdf_path)
        
        return send_file(pdf_path, as_attachment=True, download_name=f'receipt_{payment_id}.pdf')
    except Exception as e:
        flash(f'Error generating receipt: {str(e)}', 'error')
        return redirect(url_for('payments'))

# Add this route after the existing payment_receipt route
@app.route('/payments/<int:payment_id>/send-receipt', methods=['POST'])
@login_required
def send_receipt_email(payment_id):
    """Send payment receipt to client via email"""
    conn = get_db_connection()
    
    # Get payment details
    payment = conn.execute('''
        SELECT p.*, i.invoice_number, i.final_amount, v.make, v.model, v.registration_number,
               o.name as owner_name, o.phone as owner_phone, o.email as owner_email
        FROM payment p
        JOIN invoice i ON p.invoice_id = i.id
        JOIN quote q ON i.quote_id = q.id
        JOIN service_entry se ON q.service_entry_id = se.id
        JOIN vehicle v ON se.vehicle_id = v.id
        JOIN owner o ON v.owner_id = o.id
        WHERE p.id = ?
    ''', (payment_id,)).fetchone()
    
    if not payment or not payment['owner_email']:
        flash('Payment not found or no email address provided for the customer.', 'error')
        conn.close()
        return redirect(url_for('payments'))
    
    paid_amount = conn.execute('''
        SELECT COALESCE(SUM(amount), 0) FROM payment 
        WHERE invoice_id = ? AND payment_date <= ?
    ''', (payment['invoice_id'], payment['payment_date'])).fetchone()[0]
    
    conn.close()
    
    # Generate PDF receipt
    pdf_content = render_template('payments/receipt_pdf.html', 
                                payment=payment,
                                invoice={'invoice_number': payment['invoice_number'], 'final_amount': payment['final_amount']},
                                paid_amount=paid_amount,
                                garage_name=app.config['GARAGE_NAME'],
                                garage_address=app.config['GARAGE_ADDRESS'],
                                garage_phone1=app.config['GARAGE_PHONE1'],
                                garage_phone2=app.config['GARAGE_PHONE2'],
                                garage_email=app.config['GARAGE_EMAIL'],
                                format_currency=format_currency)
    
    pdf_path = f'temp/receipt_{payment_id}.pdf'
    
    try:
        # Configure pdfkit for Windows
        try:
            config = pdfkit.configuration(wkhtmltopdf=r'C:\Program Files\wkhtmltopdf\bin\wkhtmltopdf.exe')
            pdfkit.from_string(pdf_content, pdf_path, configuration=config)
        except:
            # Fallback without configuration
            pdfkit.from_string(pdf_content, pdf_path)
        
        # Create email content
        subject = f"Payment Receipt - THE CAR BUDDIES"
        email_body = f"""
        <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
            <div style="max-width: 600px; margin: 0 auto; padding: 20px; border: 1px solid #ddd; border-radius: 10px;">
                <div style="text-align: center; background: #28a745; color: white; padding: 20px; border-radius: 10px 10px 0 0;">
                    <h1 style="margin: 0;">THE CAR BUDDIES</h1>
                    <p style="margin: 5px 0;">Payment Receipt Confirmation</p>
                </div>
                
                <div style="padding: 20px;">
                    <h2>Dear {payment['owner_name']},</h2>
                    
                    <p>Thank you for your payment! We have successfully processed your payment and attached your receipt.</p>
                    
                    <div style="background: #f8f9fa; padding: 15px; border-radius: 5px; margin: 20px 0;">
                        <h3 style="color: #28a745; margin-top: 0;">Payment Details</h3>
                        <p><strong>Receipt Date:</strong> {payment['payment_date'][:10]}</p>
                        <p><strong>Invoice Number:</strong> {payment['invoice_number']}</p>
                        <p><strong>Vehicle:</strong> {payment['make']} {payment['model']} ({payment['registration_number']})</p>
                        <p><strong>Amount Paid:</strong> <span style="color: #28a745; font-size: 1.2em;">R{payment['amount']:,.2f}</span></p>
                        <p><strong>Payment Method:</strong> {payment['payment_method'].title()}</p>
                        {f'<p><strong>Reference:</strong> {payment["reference"]}</p>' if payment['reference'] else ''}
                    </div>
                    
                    <p>Your payment has been recorded in our system. Please keep this receipt for your records.</p>
                    
                    <div style="background: #fff3cd; padding: 15px; border-radius: 5px; margin: 20px 0;">
                        <h4 style="color: #856404; margin-top: 0;">Next Steps</h4>
                        <p>• Your vehicle will be ready for collection as discussed</p>
                        <p>• Please bring this receipt when collecting your vehicle</p>
                        <p>• Contact us if you have any questions about your service</p>
                    </div>
                    
                    <p>We appreciate your business and look forward to serving you again!</p>
                    
                    <p>Best regards,<br>
                    <strong>The Team at THE CAR BUDDIES</strong></p>
                    
                    <hr style="margin: 30px 0;">
                    <p style="text-align: center; color: #666; font-size: 0.9em;">
                        THE CAR BUDDIES<br>
                        {app.config['GARAGE_ADDRESS']}<br>
                        Tel: {app.config['GARAGE_PHONE1']} / {app.config['GARAGE_PHONE2']}<br>
                        Email: {app.config['GARAGE_EMAIL']}
                    </p>
                </div>
            </div>
        </body>
        </html>
        """
        
        # Send email with receipt attachment
        if send_email(payment['owner_email'], subject, email_body, pdf_path):
            flash(f'Payment receipt sent successfully to {payment["owner_email"]}', 'success')
        else:
            flash('Failed to send receipt email. Please check email configuration.', 'error')
            
    except Exception as e:
        flash(f'Error generating receipt: {str(e)}', 'error')
    
    return redirect(url_for('payments'))

# Report Routes
@app.route('/reports')
@login_required
def reports():
    conn = get_db_connection()
    
    # Get stats
    stats = {
        'total_vehicles': conn.execute('SELECT COUNT(*) FROM vehicle').fetchone()[0],
        'total_owners': conn.execute('SELECT COUNT(*) FROM owner').fetchone()[0],
        'quotes_this_month': conn.execute('''
            SELECT COUNT(*) FROM quote 
            WHERE strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now')
        ''').fetchone()[0],
        'revenue_this_month': conn.execute('''
            SELECT COALESCE(SUM(amount), 0) FROM payment 
            WHERE strftime('%Y-%m', payment_date) = strftime('%Y-%m', 'now')
        ''').fetchone()[0],
        'outstanding_balance': conn.execute('''
            SELECT COALESCE(SUM(i.final_amount - COALESCE(SUM(p.amount), 0)), 0)
            FROM invoice i
            LEFT JOIN payment p ON i.id = p.invoice_id
            GROUP BY i.id
            HAVING i.final_amount > COALESCE(SUM(p.amount), 0)
        ''').fetchone()[0] or 0,
        'vehicles_in_shop': conn.execute('SELECT COUNT(*) FROM service_entry WHERE status = "in_shop"').fetchone()[0],
        'pending_quotes': conn.execute('SELECT COUNT(*) FROM quote WHERE status = "draft"').fetchone()[0]
    }
    
    # Get recent activities
    recent_activities = conn.execute('''
        SELECT 
            'payment' as type,
            p.payment_date as date,
            'Payment received' as description,
            v.make || ' ' || v.model as vehicle,
            v.registration_number as registration,
            o.name as owner,
            p.amount as amount,
            'completed' as status
        FROM payment p
        JOIN invoice i ON p.invoice_id = i.id
        JOIN quote q ON i.quote_id = q.id
        JOIN service_entry se ON q.service_entry_id = se.id
        JOIN vehicle v ON se.vehicle_id = v.id
        JOIN owner o ON v.owner_id = o.id
        UNION ALL
        SELECT 
            'quote' as type,
            q.created_at as date,
            'New quote created' as description,
            v.make || ' ' || v.model as vehicle,
            v.registration_number as registration,
            o.name as owner,
            q.total_amount as amount,
            q.status as status
        FROM quote q
        JOIN service_entry se ON q.service_entry_id = se.id
        JOIN vehicle v ON se.vehicle_id = v.id
        JOIN owner o ON v.owner_id = o.id
        ORDER BY date DESC LIMIT 10
    ''').fetchall()
    
    conn.close()
    
    return render_template('reports/reports.html', 
                         stats=stats, 
                         recent_activities=recent_activities,
                         format_currency=format_currency)

# Enhanced Search - FIXED VERSION
@app.route('/search')
@login_required
def search():
    query = request.args.get('q', '')
    if not query:
        # Get stats for empty search
        conn = get_db_connection()
        stats = {
            'total_customers': conn.execute('SELECT COUNT(*) FROM owner').fetchone()[0],
            'total_vehicles': conn.execute('SELECT COUNT(*) FROM vehicle').fetchone()[0],
            'active_jobs': conn.execute('SELECT COUNT(*) FROM service_entry WHERE status = "in_shop"').fetchone()[0],
            'total_balance': conn.execute('''
                SELECT COALESCE(SUM(balance), 0) FROM (
                    SELECT (i.final_amount - COALESCE(SUM(p.amount), 0)) as balance
                    FROM invoice i
                    LEFT JOIN payment p ON i.id = p.invoice_id
                    GROUP BY i.id
                    HAVING balance > 0
                )
            ''').fetchone()[0] or 0
        }
        conn.close()
        return render_template('reports/search_results.html', results=[], query='', stats=stats)
    
    conn = get_db_connection()
    
       # Enhanced search with balances
    results = conn.execute('''
        -- Search vehicles
        SELECT 'vehicle' as type, v.id, v.make, v.model, v.registration_number, 
               o.name as owner_name, o.phone as owner_phone, o.email as owner_email,
               o.created_at, 0 as vehicle_count, 0 as total_balance
        FROM vehicle v
        JOIN owner o ON v.owner_id = o.id
        WHERE v.registration_number LIKE ? OR v.make LIKE ? OR v.model LIKE ? OR o.name LIKE ? OR o.phone LIKE ?
        
        UNION
        
        -- Search owners with balances
        SELECT 'owner' as type, o.id, '' as make, '' as model, '' as registration_number, 
               o.name as owner_name, o.phone, o.email, o.created_at,
               COUNT(DISTINCT v.id) as vehicle_count,
               COALESCE(SUM(i.final_amount - COALESCE(p.total_paid, 0)), 0) as total_balance
        FROM owner o
        LEFT JOIN vehicle v ON o.id = v.owner_id
        LEFT JOIN service_entry se ON v.id = se.vehicle_id
        LEFT JOIN quote q ON se.id = q.service_entry_id
        LEFT JOIN invoice i ON q.id = i.quote_id
        LEFT JOIN (
            SELECT invoice_id, SUM(amount) as total_paid 
            FROM payment 
            GROUP BY invoice_id
        ) p ON i.id = p.invoice_id
        WHERE o.name LIKE ? OR o.phone LIKE ? OR o.email LIKE ?
        GROUP BY o.id
    ''', (f'%{query}%', f'%{query}%', f'%{query}%', f'%{query}%', f'%{query}%',
          f'%{query}%', f'%{query}%', f'%{query}%')).fetchall()
    
    # Get stats
    stats = {
        'total_customers': conn.execute('SELECT COUNT(*) FROM owner').fetchone()[0],
        'total_vehicles': conn.execute('SELECT COUNT(*) FROM vehicle').fetchone()[0],
        'active_jobs': conn.execute('SELECT COUNT(*) FROM service_entry WHERE status = "in_shop"').fetchone()[0],
        'total_balance': conn.execute('''
            SELECT COALESCE(SUM(balance), 0) FROM (
                SELECT (i.final_amount - COALESCE(SUM(p.amount), 0)) as balance
                FROM invoice i
                LEFT JOIN payment p ON i.id = p.invoice_id
                GROUP BY i.id
                HAVING balance > 0
            )
        ''').fetchone()[0] or 0
    }
    
    conn.close()
    
    return render_template('reports/search_results.html', results=results, query=query, stats=stats)

# System Health and Test
@app.route('/health')
def health_check():
    try:
        conn = get_db_connection()
        conn.execute('SELECT 1')
        conn.close()
        return jsonify({'status': 'healthy', 'database': 'connected'})
    except Exception as e:
        return jsonify({'status': 'unhealthy', 'error': str(e)}), 500

@app.route('/test-email', methods=['POST'])
@login_required
def test_email():
    """Test email functionality"""
    try:
        recipient = app.config['GARAGE_EMAIL']
        subject = "Test Email from Garage Management System"
        body = """
        <html>
        <body>
            <h2>Test Email - THE CAR BUDDIES</h2>
            <p>This is a test email to verify that the email system is working correctly.</p>
            <p><strong>System Status:</strong> Operational</p>
            <p><strong>Time:</strong> {}</p>
            <br>
            <p>If you received this email, the system is properly configured.</p>
        </body>
        </html>
        """.format(datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
        
        if send_email(recipient, subject, body):
            flash('Test email sent successfully!', 'success')
        else:
            flash('Failed to send test email. Check email configuration.', 'error')
    except Exception as e:
        flash(f'Error sending test email: {str(e)}', 'error')
    
    return redirect(url_for('dashboard'))

def send_email(recipient, subject, body, attachment_path=None):
    """Send email using SMTP"""
    try:
        # Check if email is configured
        if not app.config['MAIL_USERNAME'] or not app.config['MAIL_PASSWORD']:
            print("Email not configured - check .env file")
            return False
            
        msg = MIMEMultipart()
        msg['From'] = app.config['MAIL_USERNAME']
        msg['To'] = recipient
        msg['Subject'] = subject
        
        msg.attach(MIMEText(body, 'html'))
        
        if attachment_path and os.path.exists(attachment_path):
            with open(attachment_path, 'rb') as f:
                attach = MIMEApplication(f.read(), _subtype='pdf')
                attach.add_header('Content-Disposition', 'attachment', 
                                filename=os.path.basename(attachment_path))
                msg.attach(attach)
        
        server = smtplib.SMTP(app.config['MAIL_SERVER'], app.config['MAIL_PORT'])
        server.starttls()
        server.login(app.config['MAIL_USERNAME'], app.config['MAIL_PASSWORD'])
        server.send_message(msg)
        server.quit()
        
        print(f"Email sent successfully to {recipient}")
        return True
    except Exception as e:
        print(f"Email error: {e}")
        return False

def create_app():
    # Initialize database if it doesn't exist
    if not os.path.exists('database/garage.db'):
        from database.init_db import init_database
        init_database()
    return app

if __name__ == '__main__':
    app = create_app()
    app.run(debug=False, host='0.0.0.0', port=5000)