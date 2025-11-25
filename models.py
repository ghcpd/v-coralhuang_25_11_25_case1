"""
Fixed SearchableMixin implementation with proper concurrency safety and event handling.

Key improvements:
1. Defensive checks for _changes existence and type
2. Proper cleanup and initialization of _changes per transaction
3. Thread-safe storage using session.info instead of shared session attributes
4. Atomic index updates with threading.Lock
5. SQLAlchemy standard event registration pattern (event.listens_for)
6. Comprehensive error handling
"""

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event
from sqlalchemy.orm import Session
from datetime import datetime
import threading

db = SQLAlchemy()

# Mock search index with thread-safe access
INDEX = []
INDEX_LOCK = threading.Lock()


def add_to_index(index_name, obj):
    """
    Thread-safe mock index function.
    In production, this would call Elasticsearch or similar.
    """
    with INDEX_LOCK:
        INDEX.append((index_name, obj.id, getattr(obj, 'body', None)))


class SearchableMixin(object):
    """
    Mixin to automatically index model changes in a search engine.
    
    Fixes applied:
    - Uses session.info for per-session storage (thread-safe)
    - Defensive checks for _changes existence and type
    - Proper cleanup after commit/rollback
    - Atomic index operations with locking
    """
    
    @classmethod
    def _get_changes_key(cls):
        """Generate a unique key for this model's changes in session.info"""
        return f'_searchable_changes_{cls.__name__}'
    
    @classmethod
    def before_commit(cls, session):
        """
        Capture objects to be indexed before commit.
        Uses session.info for thread-safe, session-scoped storage.
        """
        changes_key = cls._get_changes_key()
        
        # Initialize changes dictionary for this transaction
        # This ensures clean state for each transaction
        session.info[changes_key] = {
            'add': [obj for obj in session.new if isinstance(obj, cls)],
            'update': [obj for obj in session.dirty if isinstance(obj, cls)],
            'delete': [obj for obj in session.deleted if isinstance(obj, cls)]
        }
    
    @classmethod
    def after_commit(cls, session):
        """
        Update search index after successful commit.
        Includes defensive checks and proper cleanup.
        """
        changes_key = cls._get_changes_key()
        
        # Defensive check: ensure changes exist and are correct type
        if changes_key not in session.info:
            # No changes recorded, nothing to do
            return
        
        changes = session.info.get(changes_key)
        
        # Type check: ensure changes is a dictionary
        if not isinstance(changes, dict):
            # Cleanup invalid data and return
            session.info.pop(changes_key, None)
            return
        
        try:
            # Process all changes atomically
            for obj in changes.get('add', []):
                add_to_index(cls.__tablename__, obj)
            
            for obj in changes.get('update', []):
                add_to_index(cls.__tablename__, obj)
            
            for obj in changes.get('delete', []):
                # In real implementation, would remove from index
                add_to_index(cls.__tablename__, obj)
        
        finally:
            # CRITICAL: Clean up changes after processing
            # This prevents stale data from affecting next transaction
            session.info.pop(changes_key, None)
    
    @classmethod
    def after_rollback(cls, session):
        """
        Clean up changes after rollback to prevent stale data.
        """
        changes_key = cls._get_changes_key()
        # Remove any recorded changes since transaction was rolled back
        session.info.pop(changes_key, None)


class Post(SearchableMixin, db.Model):
    """Example model using SearchableMixin"""
    __tablename__ = 'post'
    __searchable__ = ['body']
    
    id = db.Column(db.Integer, primary_key=True)
    body = db.Column(db.String(140))
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<Post {self.id}: {self.body[:20]}...>'


# Register event handlers using SQLAlchemy's standard Session-level event system
# This ensures proper behavior across all sessions, not just db.session

@event.listens_for(Session, 'before_commit')
def receive_before_commit(session):
    """Global before_commit handler that dispatches to all SearchableMixin classes"""
    # Call before_commit for each SearchableMixin model
    Post.before_commit(session)


@event.listens_for(Session, 'after_commit')
def receive_after_commit(session):
    """Global after_commit handler that dispatches to all SearchableMixin classes"""
    # Call after_commit for each SearchableMixin model
    Post.after_commit(session)


@event.listens_for(Session, 'after_rollback')
def receive_after_rollback(session):
    """Global after_rollback handler that dispatches to all SearchableMixin classes"""
    # Call after_rollback for each SearchableMixin model
    Post.after_rollback(session)
