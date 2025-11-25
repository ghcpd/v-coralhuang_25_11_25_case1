from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event
from sqlalchemy.orm import Session
from datetime import datetime
import threading

# Simple app factory to keep database config self-contained for tests
app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Global objects
db = SQLAlchemy(app)

# Mock search index (acts as a simplified ES-like index for tests)
INDEX = []

_index_lock = threading.Lock()  # lock to simulate atomic index operations


def add_to_index(index_name, obj):
    # Ensure index updates are atomic and ordered via lock
    with _index_lock:
        INDEX.append((index_name, obj.id, obj.body))


class SearchableMixin(object):
    """Mixin that collects changes within a SQLAlchemy Session and commits them
    to an external index in a transactionally safe and session-scoped way.

    Key changes compared to buggy version:
    - Uses session.info (session-scoped, threadsafe) to store _changes.
    - Clears/initializes _changes at start of transaction.
    - Performs defensive type checks before using _changes.
    - Uses SQLAlchemy's event system at Session-level.
    - Index updates are protected by a lock to simulate atomicity and ordering.
    """

    @classmethod
    def before_commit(cls, session: Session):
        # Initialize a session-scoped dictionary for this transaction; ensure isolation
        if 'searchable_changes' not in session.info or not isinstance(session.info['searchable_changes'], dict):
            session.info['searchable_changes'] = {}

        # Reinitialize per-transaction to avoid leftover state across commits
        session.info['searchable_changes'][cls.__tablename__] = {
            'add': [obj for obj in session.new if isinstance(obj, cls)],
            'update': [obj for obj in session.dirty if isinstance(obj, cls)],
            'delete': [obj for obj in session.deleted if isinstance(obj, cls)]
        }

    @classmethod
    def after_commit(cls, session: Session):
        # Defensively check for presence and structure of searchable_changes
        changes = session.info.get('searchable_changes')
        if not isinstance(changes, dict):
            # Nothing to index
            return

        table_changes = changes.get(cls.__tablename__)
        if not isinstance(table_changes, dict):
            return

        # Apply index updates with atomic lock
        add_list = table_changes.get('add', []) or []
        update_list = table_changes.get('update', []) or []
        delete_list = table_changes.get('delete', []) or []

        for obj in add_list + update_list + delete_list:
            # Ensure object has expected attributes
            if hasattr(obj, 'id') and hasattr(obj, 'body'):
                add_to_index(cls.__tablename__, obj)

        # Clean up session-scoped state after applying changes
        try:
            del session.info['searchable_changes'][cls.__tablename__]
        except Exception:
            # best-effort cleanup; don't raise in after_commit
            pass


class Post(SearchableMixin, db.Model):
    __tablename__ = 'post'
    id = db.Column(db.Integer, primary_key=True)
    body = db.Column(db.String(140))
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)


# Session-level event listeners that apply to all sessions
@event.listens_for(Session, 'before_commit')
def _search_before_commit(session):
    # Iterate all mapped subclasses of SearchableMixin; here we only have Post
    Post.before_commit(session)


@event.listens_for(Session, 'after_commit')
def _search_after_commit(session):
    Post.after_commit(session)
