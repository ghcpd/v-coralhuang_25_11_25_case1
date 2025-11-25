"""
Pytest configuration and fixtures for test suite.
Sets up Flask app, database, and test environment.
"""

import pytest
import os
import tempfile
from flask import Flask
from models import db, Post


@pytest.fixture(scope='session')
def app():
    """Create and configure a test Flask application."""
    # Create app
    app = Flask(__name__)
    
    # Use in-memory SQLite for testing
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['TESTING'] = True
    
    # Initialize database
    db.init_app(app)
    
    with app.app_context():
        # Create all tables
        db.create_all()
        yield app
        # Cleanup
        db.session.remove()
        db.drop_all()


@pytest.fixture(scope='function')
def client(app):
    """Create a test client for the app."""
    return app.test_client()


@pytest.fixture(autouse=True)
def reset_db(app):
    """Reset database before each test."""
    with app.app_context():
        yield
        # Clear all data
        for table in reversed(db.metadata.sorted_tables):
            db.session.execute(table.delete())
        db.session.commit()


@pytest.fixture
def app_context(app):
    """Provide application context for tests."""
    with app.app_context():
        yield app
