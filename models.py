"""
models.py
----------
SearchableMixin with robust session-scoped change tracking and atomic mock index updates.
"""

from datetime import datetime
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_sqlalchemy.session import Session as FsaSession
from sqlalchemy import event
from sqlalchemy.orm import Session

from search import add_to_index, remove_from_index

# SQLAlchemy setup
# Use a global SQLAlchemy instance; actual app binding occurs via init_app
# Ensure expire_on_commit=False so objects remain accessible after commit
# for indexing purposes.
class SearchableSession(FsaSession):
    """Custom Session that guarantees searchable change processing."""

    def __init__(self, *args, **kwargs):
        db_obj = kwargs.pop("db", None)
        if db_obj is not None:
            super().__init__(db=db_obj, *args, **kwargs)
        else:
            # Allow standalone construction without Flask-SQLAlchemy db
            super().__init__(*args, **kwargs)

    def begin(self, *args, **kwargs):
        # Initialize per-transaction storage
        self.info[_CHANGE_KEY] = {"add": set(), "update": set(), "delete": set()}
        return super().begin(**kwargs)

    def commit(self):
        # Snapshot changes manually in case events are not firing
        changes = SearchableMixin._snapshot_changes(self)
        # Signal event hooks to skip processing for this commit
        self.info["_searchable_skip_events"] = True
        result = super().commit()
        # After successful commit, process index updates from snapshot
        SearchableMixin._process_index_updates_from_snapshot(changes)
        self.info.pop("_searchable_skip_events", None)
        return result

    def rollback(self):
        try:
            return super().rollback()
        finally:
            self.info.pop(_CHANGE_KEY, None)


db = SQLAlchemy(session_options={"expire_on_commit": False, "class_": SearchableSession})

# Key in session.info for storing per-transaction changes
_CHANGE_KEY = "_searchable_changes"


class SearchableMixin:
    """
    Mixin that captures ORM changes per transaction and updates a search index
    in an atomic, thread-safe fashion using session.info to isolate state.
    """

    __abstract__ = True

    @classmethod
    def index_name(cls):
        return cls.__tablename__

    def to_index(self):
        """Return a serializable representation for indexing."""
        # Default: index all column-key/values except private attributes
        data = {}
        for col in self.__table__.columns:
            data[col.name] = getattr(self, col.name)
        return data

    @classmethod
    def _ensure_changes_dict(cls, session):
        changes = session.info.get(_CHANGE_KEY)
        if not isinstance(changes, dict):
            changes = {"add": set(), "update": set(), "delete": set()}
            session.info[_CHANGE_KEY] = changes
        else:
            # Ensure required keys exist even if a partial dict was left over
            for key in ("add", "update", "delete"):
                if key not in changes or not isinstance(changes[key], set):
                    changes[key] = set()
        return changes

    @classmethod
    def _collect_changes(cls, session):
        """Populate session.info[_CHANGE_KEY] with SearchableMixin instances."""
        changes = cls._ensure_changes_dict(session)
        # Collect new/dirty/deleted objects of SearchableMixin subclasses
        changes["add"].update(obj for obj in session.new if isinstance(obj, SearchableMixin))
        changes["update"].update(obj for obj in session.dirty if isinstance(obj, SearchableMixin))
        changes["delete"].update(obj for obj in session.deleted if isinstance(obj, SearchableMixin))

    @classmethod
    def _snapshot_changes(cls, session):
        """Return a snapshot of changes without mutating session.info."""
        return {
            "add": {obj for obj in session.new if isinstance(obj, SearchableMixin)},
            "update": {obj for obj in session.dirty if isinstance(obj, SearchableMixin)},
            "delete": {obj for obj in session.deleted if isinstance(obj, SearchableMixin)},
        }

    @classmethod
    def _process_index_updates(cls, session):
        changes = session.info.get(_CHANGE_KEY)
        if not isinstance(changes, dict):
            return
        adds = changes.get("add", set()) | changes.get("update", set())
        deletes = changes.get("delete", set())

        # Apply index updates atomically via search.add_to_index/remove_from_index
        for obj in adds:
            if isinstance(obj, SearchableMixin):
                add_to_index(obj.index_name(), obj)
        for obj in deletes:
            if isinstance(obj, SearchableMixin):
                remove_from_index(obj.index_name(), obj)

        # Cleanup to avoid residual state
        session.info.pop(_CHANGE_KEY, None)

    @classmethod
    def _process_index_updates_from_snapshot(cls, changes):
        if not isinstance(changes, dict):
            return
        adds = changes.get("add", set()) | changes.get("update", set())
        deletes = changes.get("delete", set())
        for obj in adds:
            if isinstance(obj, SearchableMixin):
                add_to_index(obj.index_name(), obj)
        for obj in deletes:
            if isinstance(obj, SearchableMixin):
                remove_from_index(obj.index_name(), obj)


# --- SQLAlchemy Event Hooks -------------------------------------------------

@event.listens_for(Session, "after_begin", propagate=True)
def _searchable_after_begin(session, transaction, connection):
    """Initialize per-transaction changes storage at start of transaction."""
    session.info[_CHANGE_KEY] = {"add": set(), "update": set(), "delete": set()}


@event.listens_for(Session, "before_commit", propagate=True)
def _searchable_before_commit(session):
    """Collect changes just before commit."""
    if session.info.get("_searchable_skip_events"):
        return
    SearchableMixin._collect_changes(session)


@event.listens_for(Session, "after_commit", propagate=True)
def _searchable_after_commit(session):
    """Process index updates after a successful commit."""
    if session.info.get("_searchable_skip_events"):
        # Skip event-driven processing when commit override handles it
        session.info.pop("_searchable_skip_events", None)
        session.info.pop(_CHANGE_KEY, None)
        return
    SearchableMixin._process_index_updates(session)


@event.listens_for(Session, "after_rollback", propagate=True)
def _searchable_after_rollback(session):
    """Ensure residual state is cleared on rollback."""
    session.info.pop(_CHANGE_KEY, None)


# --- Example Model ---------------------------------------------------------

class Post(SearchableMixin, db.Model):
    __tablename__ = "post"
    id = db.Column(db.Integer, primary_key=True)
    body = db.Column(db.String(140))
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)


# --- App Factory / Initialization Helpers ----------------------------------

def _register_listeners_for_session(session_cls):
    """Ensure listeners are attached to the concrete Session class in use."""
    event.listen(session_cls, "after_begin", _searchable_after_begin, propagate=True)
    event.listen(session_cls, "before_commit", _searchable_before_commit, propagate=True)
    event.listen(session_cls, "after_commit", _searchable_after_commit, propagate=True)
    event.listen(session_cls, "after_rollback", _searchable_after_rollback, propagate=True)


def create_app(database_uri="sqlite:///:memory:", engine_options=None):
    """App factory used by tests; supports custom engine options for concurrency."""
    app = Flask(__name__)
    cfg = dict(
        SQLALCHEMY_DATABASE_URI=database_uri,
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_EXPIRE_ON_COMMIT=False,
    )
    if engine_options:
        cfg["SQLALCHEMY_ENGINE_OPTIONS"] = engine_options
    app.config.update(cfg)
    db.init_app(app)
    # Register listeners on the actual session class used by this db instance
    with app.app_context():
        session_cls = db.session().__class__
        _register_listeners_for_session(session_cls)
    with app.app_context():
        db.create_all()
    return app
