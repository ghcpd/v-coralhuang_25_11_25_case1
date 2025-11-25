import threading
import time
import json
from models import app, db, Post, INDEX
from sqlalchemy.exc import SQLAlchemyError

import pytest

@pytest.fixture(scope='function', autouse=True)
def setup_db():
    # Ensure a fresh DB and index for each test and maintain an app context for the whole test
    ctx = app.app_context()
    ctx.push()
    try:
        db.drop_all()
        db.create_all()
        INDEX.clear()
        yield
    finally:
        ctx.pop()


def create_post(body='Initial post'):
    with app.app_context():
        post = Post(body=body)
        db.session.add(post)
        db.session.commit()
        return post.id


def update_post(post_id, new_body, delay=0):
    if delay:
        time.sleep(delay)
    # Ensure each thread has an application context for db/session usage
    with app.app_context():
        post = Post.query.get(post_id)
        post.body = new_body
        db.session.add(post)
        db.session.commit()


def test_concurrent_updates_captured():
    post_id = create_post()

    t1 = threading.Thread(target=update_post, args=(post_id, 'Thread 1 update', 0.01))
    t2 = threading.Thread(target=update_post, args=(post_id, 'Thread 2 update', 0))

    t1.start(); t2.start()
    t1.join(); t2.join()

    # Both updates should be reflected in the index (ordering may vary)
    bodies = [entry[2] for entry in INDEX]
    assert 'Thread 1 update' in bodies and 'Thread 2 update' in bodies
    assert len([b for b in bodies if b.startswith('Thread')]) == 2


def test_missing_changes_no_exceptions():
    # Simulate a session where _changes isn't set (e.g., due to manual session manipulation)
    post_id = create_post()

    # Manually clear session.info to simulate missing _changes
    db.session.info.clear()
    # Commit an update; no error should occur even if our _changes dict is missing
    with app.app_context():
        p = Post.query.get(post_id)
        p.body = 'No changes dict'
        db.session.add(p)
        db.session.commit()

    # Index should still reflect the update because our code builds the changes on before_commit
    bodies = [entry[2] for entry in INDEX]
    assert 'No changes dict' in bodies


def test_leftover_changes_are_cleared_between_transactions():
    p1_id = create_post('p1')
    # Force session.info to a malformed leftover value
    db.session.info['searchable_changes'] = 'leftover'

    # Perform another commit; no exception should be raised and post2 should be indexed correctly
    p2_id = create_post('p2')

    # Validate p1 and p2 present in index
    bodies = [entry[2] for entry in INDEX]
    assert 'p1' in bodies and 'p2' in bodies


def test_rollback_does_not_propagate_changes():
    post_id = create_post('before rollback')
    # Make a change and rollback
    with app.app_context():
        p = Post.query.get(post_id)
        p.body = 'should not be indexed'
        db.session.add(p)
        db.session.flush()
        db.session.rollback()

    # No new index entry for rolled-back change
    bodies = [entry[2] for entry in INDEX]
    assert 'should not be indexed' not in bodies


def test_atomic_index_ordering_with_lock():
    # Ensure that sequential commits are recorded even under concurrency
    post_id = create_post('order test')

    def updater(i, delay):
        # Provide application context inside thread
        update_post(post_id, f'update-{i}', delay)

    threads = [threading.Thread(target=updater, args=(i, i * 0.005)) for i in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # There should be exactly 5 updates recorded in INDEX
    updates = [entry for entry in INDEX if entry[0] == 'post' and entry[1] == post_id]
    # Ensure all five updates are present (ordering is non-deterministic under concurrency)
    expected = {f'update-{i}' for i in range(5)}
    found = {u[2] for u in updates if u[2].startswith('update-')}
    assert expected == found
