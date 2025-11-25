import threading
import time
import pytest

import models


def create_post(session, body='Initial post'):
    post = models.Post(body=body)
    session.add(post)
    session.commit()
    return post


def update_post_in_thread(app, post_id, new_body, delay=0):
    # Each thread must push its own app context to ensure session-local
    with app.app_context():
        if delay:
            time.sleep(delay)
        post = models.Post.query.get(post_id)
        post.body = new_body
        models.db.session.add(post)
        models.db.session.commit()
        # remove session to avoid cross-thread reuse
        models.db.session.remove()


def test_concurrent_updates(app):
    models.INDEX.clear()

    with app.app_context():
        post = create_post(models.db.session)
        post_id = int(post.id)

    # Start two threads that update the same post nearly simultaneously
    t1 = threading.Thread(target=update_post_in_thread, args=(app, post_id, 'Thread 1 update', 0.01))
    t2 = threading.Thread(target=update_post_in_thread, args=(app, post_id, 'Thread 2 update', 0))

    t1.start(); t2.start()
    t1.join(); t2.join()

    # Expect both updates to be recorded in the index
    bodies = [entry[2] for entry in models.INDEX]
    assert 'Thread 1 update' in bodies and 'Thread 2 update' in bodies
    assert len([b for b in bodies if 'Thread' in b]) == 2


def test_missing_search_changes_does_not_crash(app):
    models.INDEX.clear()

    with app.app_context():
        # create an object to update
        post = create_post(models.db.session)

        # Manually remove the expected key to simulate a missing state
        # after the before_commit ran but prior to commit finishing
        models.db.session.info.pop('search_changes', None)

        # now update and commit — after_commit should gracefully handle missing key
        post.body = 'Updated despite missing changes'
        models.db.session.add(post)
        models.db.session.commit()

    # Index should include the change and no exception occurred
    assert any('Updated despite missing changes' in entry[2] for entry in models.INDEX)


def test_rollback_cleans_state(app):
    models.INDEX.clear()

    with app.app_context():
        # Start a transaction and then rollback. We inject a fake state to
        # simulate the case where changes were present but the transaction
        # is aborted.
        session = models.db.session
        post = models.Post(body='Should be rolled back')
        session.add(post)
        session.flush()

        # Simulate an in-progress change tracker (the listener sets this
        # during before_commit; for rollback testing we inject it)
        session.info['search_changes'] = {models.Post.__tablename__: {'add': [post], 'update': [], 'delete': []}}

        # After rollback search_changes must be cleared
        session.rollback()
        assert 'search_changes' not in session.info


def test_wrong_type_search_changes_is_handled(app):
    models.INDEX.clear()

    with app.app_context():
        s = models.db.session
        post = models.Post(body='Odd change container')
        s.add(post)

        # Inject an incorrect type into session.info
        s.info['search_changes'] = 'i am a string'

        # commit should not raise; listener should clear the entry defensively
        s.commit()

        assert 'i am a string' not in models.INDEX
        # ensure the session.info no longer contains the malformed entry
        assert 'search_changes' not in s.info


def test_concurrent_session_isolation(app):
    models.INDEX.clear()

    with app.app_context():
        base = create_post(models.db.session, body='Base')
        base_id = int(base.id)

    # Two threads create separate local transactions (and should not share state)
    def worker1():
        with app.app_context():
            p = models.Post.query.get(base_id)
            p.body = 'worker1'
            models.db.session.add(p)
            models.db.session.commit()
            models.db.session.remove()

    def worker2():
        with app.app_context():
            p = models.Post.query.get(base_id)
            p.body = 'worker2'
            models.db.session.add(p)
            models.db.session.commit()
            models.db.session.remove()

    t1 = threading.Thread(target=worker1)
    t2 = threading.Thread(target=worker2)
    t1.start(); t2.start()
    t1.join(); t2.join()

    bodies = [entry[2] for entry in models.INDEX]
    assert 'worker1' in bodies and 'worker2' in bodies
