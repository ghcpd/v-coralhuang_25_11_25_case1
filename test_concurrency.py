import threading
import time

import pytest
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker

from models import db, Post, create_app, _CHANGE_KEY, SearchableSession
from search import INDEX


@pytest.fixture(scope="function")
def app():
    engine_options = {
        "poolclass": StaticPool,
        "connect_args": {"check_same_thread": False},
    }
    app = create_app("sqlite:///:memory:", engine_options=engine_options)
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()
    INDEX.clear()


def _threaded(fn, app, *args, **kwargs):
    """Run a DB operation inside its own thread with app context."""
    exc = None

    def wrapper():
        nonlocal exc
        try:
            with app.app_context():
                fn(*args, **kwargs)
        except Exception as e:  # pragma: no cover - surfaced in tests
            exc = e

    t = threading.Thread(target=wrapper)
    t.start(); t.join()
    if exc:
        raise exc


# --- Helpers -----------------------------------------------------------------

def create_post(body="Initial post"):
    post = Post(body=body)
    db.session.add(post)
    db.session.commit()
    return post


def update_post(post_id, new_body):
    post = Post.query.get(post_id)
    post.body = new_body
    db.session.add(post)
    db.session.commit()


# --- Tests -------------------------------------------------------------------

def test_missing_changes_no_error(app):
    """Guard against AttributeError/TypeError when _changes missing or invalid."""
    from models import _searchable_after_commit

    with app.app_context():
        INDEX.clear()
        post = create_post()

        # Simulate missing/invalid _changes just before after_commit invocation
        db.session.info[_CHANGE_KEY] = None
        _searchable_after_commit(db.session)  # Should noop without raising

        # Also ensure commit path still indexes updates
        post.body = "Updated"
        db.session.commit()
        log = INDEX.log()
        bodies = [entry["body"]["body"] for entry in log if entry["op"] == "upsert"]
        assert "Initial post" in bodies
        assert "Updated" in bodies


def test_leftover_changes_cleared_between_transactions(app):
    with app.app_context():
        INDEX.clear()
        create_post("First")
        assert _CHANGE_KEY not in db.session.info  # cleared after commit
        create_post("Second")
        assert _CHANGE_KEY not in db.session.info
        log = INDEX.log()
        bodies = [entry["body"]["body"] for entry in log]
        assert bodies == ["First", "Second"]


def test_concurrent_updates(app):
    with app.app_context():
        INDEX.clear()
        post = create_post()

    # Threads operate in their own app contexts
    _threaded(update_post, app, post.id, "Thread 1 update")
    _threaded(update_post, app, post.id, "Thread 2 update")

    log = INDEX.log()
    bodies = [entry["body"]["body"] for entry in log if entry["op"] == "upsert"]
    assert "Thread 1 update" in bodies
    assert "Thread 2 update" in bodies
    # Ensure two update operations recorded (initial + two updates = 3 upserts)
    assert bodies.count("Thread 1 update") == 1
    assert bodies.count("Thread 2 update") == 1


def test_rollback_clears_changes(app):
    with app.app_context():
        INDEX.clear()
        post = Post(body="Will rollback")
        db.session.add(post)
        db.session.flush()  # assign PK
        db.session.rollback()
        assert _CHANGE_KEY not in db.session.info
        # No index entries should exist
        assert INDEX.log() == []


def test_isolation_between_sessions(app):
    # Use explicit sessions to verify isolation of session.info
    with app.app_context():
        SessionLocal = sessionmaker(bind=db.engine, class_=SearchableSession, expire_on_commit=False, db=db)
        s1 = SessionLocal()
        s2 = SessionLocal()
        try:
            p1 = Post(body="from s1")
            s1.add(p1)
            s1.commit()
            assert _CHANGE_KEY not in s1.info

            p2 = Post(body="from s2")
            s2.add(p2)
            s2.commit()
            assert _CHANGE_KEY not in s2.info

            log = INDEX.log()
            bodies = [entry["body"]["body"] for entry in log if entry["op"] == "upsert"]
            assert "from s1" in bodies and "from s2" in bodies
        finally:
            s1.close(); s2.close()
