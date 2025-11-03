# THE CAR BUDDIES - Garage Management System

A comprehensive web-based garage management system built with Flask for THE CAR BUDDIES automotive repair shop.

## Features

- 🚗 Vehicle and Owner Management
- 📝 Quotation System with PDF Generation
- 🧾 Invoicing and Payment Tracking
- 💰 Partial Payments and Balance Management
- 📧 Email Integration for Quotes and Receipts
- 📱 Progressive Web App (PWA) Support
- 🎨 Dark Theme UI with Responsive Design
- 🔍 Advanced Search Functionality
- 📊 Dashboard with Analytics
- 🛠 Service History Tracking

## Installation

1. Clone the repository
2. Install dependencies: `pip install -r requirements.txt`
3. Set up environment variables in `.env` file
4. Initialize database: `python database/init_db.py`
5. Run the application: `python app.py`

## Environment Variables

Create a `.env` file with the following variables:

```env
SECRET_KEY=your-secret-key-here
DATABASE_URL=sqlite:///database/garage.db
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USER=your-email@gmail.com
EMAIL_PASSWORD=your-app-password
GARAGE_NAME=THE CAR BUDDIES
GARAGE_ADDRESS=661 Baobab Road
GARAGE_PHONE1=0789292789
GARAGE_PHONE2=0772576803
GARAGE_EMAIL=happytayengwa702@gmail.com