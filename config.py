import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'dev-secret-key-change-in-production'
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or 'sqlite:///database/garage.db'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    # Email Configuration
    MAIL_SERVER = os.environ.get('EMAIL_HOST', 'smtp.gmail.com')
    MAIL_PORT = int(os.environ.get('EMAIL_PORT', 587))
    MAIL_USE_TLS = True
    MAIL_USERNAME = os.environ.get('EMAIL_USER')
    MAIL_PASSWORD = os.environ.get('EMAIL_PASSWORD')
    
    # Garage Details
    GARAGE_NAME = os.environ.get('GARAGE_NAME', 'THE CAR BUDDIES')
    GARAGE_ADDRESS = os.environ.get('GARAGE_ADDRESS', '661 Baobab Road')
    GARAGE_PHONE1 = os.environ.get('GARAGE_PHONE1', '0789292789')
    GARAGE_PHONE2 = os.environ.get('GARAGE_PHONE2', '0772576803')
    GARAGE_EMAIL = os.environ.get('GARAGE_EMAIL', 'happytayengwa702@gmail.com')

class ProductionConfig(Config):
    DEBUG = False
    TESTING = False

class DevelopmentConfig(Config):
    DEBUG = True
    DEVELOPMENT = True

class TestingConfig(Config):
    TESTING = True