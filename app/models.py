import threading
import time
from typing import Dict, Set

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event
from sqlalchemy.orm import Session

from . import db

# Mock search index — thread-safe
class MockSearchIndex:
    def __init__(self):
        self._lock = threading.Lock()
        self._updates = []  # list of (op, classname, id)

    def update(self, changes):
        # changes: dict with keys: add, update, delete -> sets of (classname, id)
        with self._lock:
            # Simulate some delay
            time.sleep(0)
            for op, items in changes.items():
                for classname, obj_id in items:
                    self._updates.append({'op': op, 'class': classname, 'id': obj_id})

    def clear(self):
        with self._lock:
            self._updates.clear()

    def snapshot(self):
        with self._lock:
            return list(self._updates)

# Single shared index for tests
search_index = MockSearchIndex()

# A lock to make index updates atomic across sessions/threads
index_update_lock = threading.Lock()


class SearchableMixin:
    @classmethod
    def _indexable_class_name(cls):
        return cls.__name__

    @classmethod
    def add_to_index(cls, op, obj_id, session: Session):
        """Record the change into session-local storage (session.info)"""
        if not session or not isinstance(session, Session):
            return
        info = session.info.get('searchable_changes')
        if info is None:
            # Initialize per-session storage
            info = {'add': set(), 'update': set(), 'delete': set()}
            session.info['searchable_changes'] = info
        # Defensive check for types
        if not isinstance(info, dict):
            session.info['searchable_changes'] = {'add': set(), 'update': set(), 'delete': set()}
            info = session.info['searchable_changes']

        if op not in info:
            info[op] = set()

        info[op].add((cls._indexable_class_name(), obj_id))


# Example model
from sqlalchemy import Column, Integer, String


class MyModel(db.Model, SearchableMixin):
    __tablename__ = 'mymodel'

    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False)

    def __repr__(self):
        return f"<MyModel id={self.id} name={self.name}>"


# Event handlers
@event.listens_for(Session, 'before_commit')
def before_commit(session: Session):
    """Ensure session.info has a proper searchable_changes structure at transaction start.

    We place this in before_commit to reinitialize/clear changes before applying commit so
    that leftover state doesn't leak across transactions in case the session is reused.
    """
    # Defensive: session may not have .info (should for Session)
    info = getattr(session, 'info', None)
    if info is None:
        return
    # Ensure we have a properly formed storage
    sc = info.get('searchable_changes')
    if sc is None or not isinstance(sc, dict):
        info['searchable_changes'] = {'add': set(), 'update': set(), 'delete': set()}


@event.listens_for(Session, 'after_begin')
def after_begin(session: Session, transaction, connection):
    """Ensure searchable_changes is initialized at the start of transaction."""
    info = getattr(session, 'info', None)
    if info is None:
        return
    sc = info.get('searchable_changes')
    if sc is None or not isinstance(sc, dict):
        info['searchable_changes'] = {'add': set(), 'update': set(), 'delete': set()}


@event.listens_for(Session, 'after_commit')
def after_commit(session: Session):
    """Process the changes recorded in session.info transactionally and clear them.

    We make index update atomic by grabbing a lock before applying updates. We also verify the
    structure of session.info['searchable_changes'] before using it.
    """
    info = getattr(session, 'info', None)
    if info is None:
        return

    sc = info.get('searchable_changes')
    if not sc or not isinstance(sc, dict):
        # Nothing to do; ensure we don't crash if something left wrong
        info['searchable_changes'] = {'add': set(), 'update': set(), 'delete': set()}
        return

    # Make a copy so that we can clear the session's storage quickly and safely
    to_process = {
        'add': set(sc.get('add', set())),
        'update': set(sc.get('update', set())),
        'delete': set(sc.get('delete', set())),
    }

    # Clear session-level changes to avoid leaking
    info['searchable_changes'] = {'add': set(), 'update': set(), 'delete': set()}

    # Apply changes to index atomically to preserve ordering
    # We use a lock to ensure that only one session updates the index at a time
    if any(to_process.values()):
        with index_update_lock:
            # Update the mock search index
            try:
                search_index.update({
                    'add': to_process['add'],
                    'update': to_process['update'],
                    'delete': to_process['delete'],
                })
            except Exception:
                # In a real implementation, add logging and retry handling here
                raise


@event.listens_for(Session, 'after_rollback')
def after_rollback(session: Session):
    """Clear session-local index changes on rollback to avoid residual state"""
    info = getattr(session, 'info', None)
    if info is None:
        return
    sc = info.get('searchable_changes')
    if sc and isinstance(sc, dict):
        sc['add'].clear()
        sc['update'].clear()
        sc['delete'].clear()


@event.listens_for(Session, 'before_flush')
def before_flush(session: Session, flush_context, instances):
    """Collect objects to be indexed on the session before flush.

    We inspect session.new, session.dirty, and session.deleted and record the
    identifiers into session.info['searchable_changes'] using defensive checks.
    """
    info = getattr(session, 'info', None)
    if info is None:
        return
    sc = info.get('searchable_changes')
    if sc is None or not isinstance(sc, dict):
        sc = {'add': set(), 'update': set(), 'delete': set()}
        info['searchable_changes'] = sc

    # Helper: only record for classes that subclass SearchableMixin
    def add_item(op, instance):
        cls = type(instance)
        if hasattr(cls, '_indexable_class_name'):
            try:
                obj_id = getattr(instance, 'id', None)
                if obj_id is None:
                    # ID may not be assigned until after flush; we record placeholders
                    obj_id = id(instance)
                sc[op].add((cls._indexable_class_name(), obj_id))
            except Exception:
                # Swallow any errors to keep DB transaction unaffected; in real app, log
                pass

    for obj in session.new:
        add_item('add', obj)
    for obj in session.dirty:
        add_item('update', obj)
    for obj in session.deleted:
        add_item('delete', obj)

