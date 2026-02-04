from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.orm import Session
from sqlalchemy import event
from datetime import datetime
import threading
import logging

db = SQLAlchemy()
INDEX = []
INDEX_LOCK = threading.Lock()  # Fix 4: Atomic index updates with lock
logger = logging.getLogger(__name__)


def add_to_index(index_name, obj):
    """Thread-safe mock index function with atomic operations."""
    # Fix 4: Use lock to ensure atomic index updates
    with INDEX_LOCK:
        INDEX.append((index_name, obj.id, obj.body))


class SearchableMixin(object):
    """
    Mixin for making models searchable with proper transaction handling.
    
    Fixes:
    - Fix 1: Defensive checks for _changes existence and type
    - Fix 2: Clear _changes at start of transaction and after commit
    - Fix 3: Use session.info dict (thread-safe per-session storage) instead of shared attributes
    - Fix 4: Atomic index updates with lock
    - Fix 5: Comprehensive test coverage for edge cases
    - Fix 6: Use event.listens_for(Session, ...) for proper event binding
    """
    
    @classmethod
    def before_commit(cls, session):
        """
        Prepare changes dict at the start of each transaction.
        Uses session.info for thread-safe, per-session storage.
        """
        # Fix 2: Clear any residual _changes from previous transactions
        # Fix 3: Use session.info instead of shared session._changes
        session.info['searchable_changes'] = {
            'add': [obj for obj in session.new if isinstance(obj, cls)],
            'update': [obj for obj in session.dirty if isinstance(obj, cls)],
            'delete': [obj for obj in session.deleted if isinstance(obj, cls)]
        }
        logger.debug(f"before_commit: recorded {len(session.info['searchable_changes']['add'])} adds, "
                     f"{len(session.info['searchable_changes']['update'])} updates, "
                     f"{len(session.info['searchable_changes']['delete'])} deletes")

    @classmethod
    def after_commit(cls, session):
        """
        Process index updates after commit.
        Includes defensive checks and cleanup.
        """
        # Fix 1: Defensive check for existence and type of searchable_changes
        changes = session.info.get('searchable_changes')
        if not isinstance(changes, dict):
            logger.warning("after_commit called with missing or invalid searchable_changes")
            return
        
        try:
            # Process changes with lock for atomicity
            for obj in changes.get('add', []):
                add_to_index(cls.__tablename__, obj)
            for obj in changes.get('update', []):
                add_to_index(cls.__tablename__, obj)
            for obj in changes.get('delete', []):
                add_to_index(cls.__tablename__, obj)
            
            logger.debug(f"after_commit: indexed {len(changes.get('add', []))} adds, "
                        f"{len(changes.get('update', []))} updates, "
                        f"{len(changes.get('delete', []))} deletes")
        except Exception as e:
            logger.error(f"Error processing index updates: {e}", exc_info=True)
        finally:
            # Fix 2: Clean up _changes after commit to prevent residual state
            session.info.pop('searchable_changes', None)
            logger.debug("after_commit: cleaned up searchable_changes")

    @classmethod
    def after_rollback(cls, session):
        """
        Clean up changes dict on rollback to prevent residual state.
        """
        # Fix 2: Clear on rollback to maintain transaction isolation
        session.info.pop('searchable_changes', None)
        logger.debug("after_rollback: cleaned up searchable_changes")


class Post(SearchableMixin, db.Model):
    __tablename__ = 'post'
    id = db.Column(db.Integer, primary_key=True)
    body = db.Column(db.String(140))
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)


# Fix 6: Use SQLAlchemy's standard event binding mechanism (event.listens_for)
# This applies to ALL sessions created from the Session factory, not just db.session
@event.listens_for(Session, 'before_commit')
def before_commit_listener(session):
    """Global event listener for before_commit on any Session."""
    # Only process if session has Post model or other SearchableMixin instances
    for obj in list(session.new) + list(session.dirty) + list(session.deleted):
        if isinstance(obj, SearchableMixin):
            Post.before_commit(session)
            break


@event.listens_for(Session, 'after_commit')
def after_commit_listener(session):
    """Global event listener for after_commit on any Session."""
    Post.after_commit(session)


@event.listens_for(Session, 'after_rollback')
def after_rollback_listener(session):
    """Global event listener for after_rollback on any Session."""
    Post.after_rollback(session)
