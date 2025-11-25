from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
import threading
from sqlalchemy import event
from sqlalchemy.orm import Session

db = SQLAlchemy()

# Mock index and a lock to make updates atomic and thread-safe
INDEX = []
INDEX_LOCK = threading.Lock()


def add_to_index(index_name, obj):
    """Thread-safe append to a mock index. This acts as a small,
    atomic replacement for an external indexer (e.g. Elasticsearch).
    """
    # Ensure atomicity across threads
    with INDEX_LOCK:
        INDEX.append((index_name, obj.id, obj.body))


class SearchableMixin(object):
    """A corrected SearchableMixin that stores transaction-local
    index-change state on the SQLAlchemy Session.info mapping instead
    of attaching attributes to shared session objects.

    Behavior:
    - Uses Session.info['search_changes'] to keep per-transaction state.
    - Defensively checks types/existence before reading state.
    - After commit it applies index updates atomically and clears
      the per-session state.
    """

    @staticmethod
    def _collect_changes(session):
        """Create or reinitialize per-session change tracking.

        We keep a mapping from tablename -> {'add': [], 'update': [], 'delete': []}
        so multiple classes can be tracked in the same transaction.
        """
        session.info['search_changes'] = {}

        for obj in session.new:
            cls = type(obj)
            if issubclass(cls, SearchableMixin):
                session.info['search_changes'].setdefault(cls.__tablename__, {'add': [], 'update': [], 'delete': []})
                session.info['search_changes'][cls.__tablename__]['add'].append(obj)

        for obj in session.dirty:
            cls = type(obj)
            if issubclass(cls, SearchableMixin):
                session.info['search_changes'].setdefault(cls.__tablename__, {'add': [], 'update': [], 'delete': []})
                session.info['search_changes'][cls.__tablename__]['update'].append(obj)

        for obj in session.deleted:
            cls = type(obj)
            if issubclass(cls, SearchableMixin):
                session.info['search_changes'].setdefault(cls.__tablename__, {'add': [], 'update': [], 'delete': []})
                session.info['search_changes'][cls.__tablename__]['delete'].append(obj)


@event.listens_for(Session, 'before_commit')
def _before_commit(session):
    """Collect searchable changes at the start of commit and store them on
    the session.info mapping. This avoids attaching attributes to a shared
    global session and ensures the lifecycle is scoped to this transaction.
    """
    # Reinitialize/clear previous state to avoid stale entries
    SearchableMixin._collect_changes(session)


@event.listens_for(Session, 'after_commit')
def _after_commit(session):
    """Apply any recorded changes to the mock index atomically.

    We defensively check that search_changes exists and is the expected
    type before iterating. After applying changes, we always clear the
    mapping so no residual data remains between transactions.
    """
    changes = session.info.get('search_changes')

    # Defensive checks
    if not changes or not isinstance(changes, dict):
        # Nothing to do (safely return) — avoids AttributeError/TypeError
        session.info.pop('search_changes', None)
        return

    # Apply index updates in a single critical section to ensure ordering
    with INDEX_LOCK:
        for tablename, buckets in changes.items():
            # buckets should be dict-like; defensively access keys
            add_list = buckets.get('add') or []
            update_list = buckets.get('update') or []
            delete_list = buckets.get('delete') or []

            for obj in add_list:
                INDEX.append((tablename, obj.id, obj.body))
            for obj in update_list:
                INDEX.append((tablename, obj.id, obj.body))
            for obj in delete_list:
                INDEX.append((tablename, obj.id, obj.body))

    # Clean up to ensure no residual state leaks into later transactions
    session.info.pop('search_changes', None)


@event.listens_for(Session, 'after_rollback')
def _after_rollback(session):
    """Guarantee cleanup after rollbacks to avoid leftover state."""
    session.info.pop('search_changes', None)


class Post(SearchableMixin, db.Model):
    __tablename__ = 'post'
    id = db.Column(db.Integer, primary_key=True)
    body = db.Column(db.String(140))
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
