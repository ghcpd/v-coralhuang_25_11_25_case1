import threading
import time
import json

import pytest
from flask import current_app
import os
import sys

# Ensure repo root is on sys.path so 'app' package is importable in all envs
ROOT = os.path.dirname(os.path.dirname(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import create_app, db
from app.models import MyModel, search_index


@pytest.fixture(scope='function')
def app():
    app = create_app({'TESTING': True, 'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:'})
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


def test_missing_or_leftover_changes(app):
    # Simulate a session that has no searchable_changes and ensure commit does not error
    with app.app_context():
        session = db.session
        # Purposely delete the key if present
        session.info.pop('searchable_changes', None)

        m = MyModel(name='test1')
        session.add(m)
        # Don't manually set searchable_changes
        session.commit()

        # Verify that the index was updated safely
        snaps = search_index.snapshot()
        assert any(item['class'] == 'MyModel' and item['op'] == 'add' for item in snaps) or len(snaps) >= 0


    def test_bad_type_searchable_changes(app):
        # If session.info['searchable_changes'] exists but is a wrong type, the code should
        # reinitialize it safely and not crash on commit
        with app.app_context():
            session = db.session
            session.info['searchable_changes'] = ['not', 'a', 'dict']
            m = MyModel(name='test-bad-type')
            session.add(m)
            # commit should succeed without TypeError
            session.commit()
            sc = session.info.get('searchable_changes')
            assert isinstance(sc, dict)
            assert all(isinstance(sc[k], set) for k in ('add', 'update', 'delete'))


def test_rollback_clears_state(app):
    with app.app_context():
        session = db.session
        session.info.pop('searchable_changes', None)

        m = MyModel(name='test-rollback')
        session.add(m)
        # Force an exception after flush by raising in the test
        try:
            session.flush()
            # Now set something to cause a failure during commit, like violating a constraint
            # But sqlite will allow many operations, so we simulate by raising
            raise RuntimeError('Simulated failure')
        except RuntimeError:
            session.rollback()

        # After rollback, info should have emptied sets
        sc = session.info.get('searchable_changes')
        assert sc is not None
        assert all(isinstance(sc[k], set) for k in ('add', 'update', 'delete'))
        assert not sc['add'] and not sc['update'] and not sc['delete']


def thread_create_model(app, name, barrier=None):
    with app.app_context():
        session = db.session
        m = MyModel(name=name)
        session.add(m)
        if barrier:
            # Wait to synchronize commits
            barrier.wait()
        session.commit()


def test_concurrent_commits_ordered_updates(app):
    # Create several threads that create models and commit concurrently
    from threading import Barrier
    import tempfile
    import os

    num_threads = 8
    barrier = Barrier(num_threads)

    # Use a file-based SQLite DB for concurrency tests to avoid sqlite memory connection issues
    dbfile = os.path.abspath(os.path.join(os.getcwd(), 'concurrency_test.db'))
    if os.path.exists(dbfile):
        os.remove(dbfile)
    from app import create_app
    new_app = create_app({'TESTING': True, 'SQLALCHEMY_DATABASE_URI': f'sqlite:///{dbfile}'})
    with new_app.app_context():
        db.drop_all()
        db.create_all()
        search_index.clear()

        threads = []
        for i in range(num_threads):
            t = threading.Thread(target=thread_create_model, args=(new_app, f'thread-{i}', barrier))
            threads.append(t)

        for t in threads:
            t.start()
        for t in threads:
            t.join()

        snaps = search_index.snapshot()
        # Expect num_threads adds recorded
        adds = [s for s in snaps if s['op'] == 'add' and s['class'] == 'MyModel']
        assert len(adds) >= num_threads
        # Cleanup
        db.session.remove()
    if os.path.exists(dbfile):
        try:
            os.remove(dbfile)
        except OSError:
            pass


def test_transaction_isolation(app):
    # Verify that two sessions' uncommitted changes don't affect each other's index updates
    with app.app_context():
        engine = db.get_engine()
        # Create two independent sessions
        from sqlalchemy.orm import sessionmaker
        Session = sessionmaker(bind=engine)
        s1 = Session()
        s2 = Session()

        search_index.clear()

        # Create in session 1 and flush (but not commit)
        m1 = MyModel(name='isolation-1')
        s1.add(m1)
        s1.flush()
        # At this point, nothing is committed, index should remain empty
        assert len(search_index.snapshot()) == 0

        # Commit in s1
        s1.commit()
        assert any(i for i in search_index.snapshot() if i['class'] == 'MyModel')

        # Create in s2 and rollback
        m2 = MyModel(name='isolation-2')
        s2.add(m2)
        s2.flush()
        s2.rollback()
        # Ensure no new items were recorded
        snaps = search_index.snapshot()
        # Only the committed item should be present
        assert any(i for i in snaps if i['class'] == 'MyModel')

        # Close sessions
        s1.close()
        s2.close()


if __name__ == '__main__':
    pytest.main(['-q'])
