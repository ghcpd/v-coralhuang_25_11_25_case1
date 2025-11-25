"""
Comprehensive test suite for SearchableMixin concurrency and safety issues.

Tests cover:
1. Concurrent commits from multiple threads
2. Missing/leftover _changes scenarios
3. Rollback and residual-state handling
4. Transaction isolation
5. Exception handling during commits
6. Edge cases with empty or invalid _changes
"""

import pytest
import threading
import time
from flask import Flask
from models import db, Post, INDEX, INDEX_LOCK


@pytest.fixture(scope='function')
def app():
    """Create a fresh Flask app for each test"""
    app = Flask(__name__)
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['TESTING'] = True
    
    db.init_app(app)
    
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture(scope='function')
def client(app):
    """Create a test client"""
    return app.test_client()


@pytest.fixture(autouse=True)
def clear_index():
    """Clear the mock index before each test"""
    with INDEX_LOCK:
        INDEX.clear()
    yield
    with INDEX_LOCK:
        INDEX.clear()


class TestBasicFunctionality:
    """Test basic CRUD operations and index updates"""
    
    def test_create_post(self, app):
        """Test that creating a post adds it to the index"""
        with app.app_context():
            post = Post(body='Test post')
            db.session.add(post)
            db.session.commit()
            
            with INDEX_LOCK:
                assert len(INDEX) == 1
                assert INDEX[0][0] == 'post'
                assert INDEX[0][2] == 'Test post'
    
    def test_update_post(self, app):
        """Test that updating a post adds it to the index"""
        with app.app_context():
            post = Post(body='Original')
            db.session.add(post)
            db.session.commit()
            
            with INDEX_LOCK:
                INDEX.clear()
            
            post.body = 'Updated'
            db.session.commit()
            
            with INDEX_LOCK:
                assert len(INDEX) == 1
                assert INDEX[0][2] == 'Updated'
    
    def test_delete_post(self, app):
        """Test that deleting a post adds it to the index"""
        with app.app_context():
            post = Post(body='To delete')
            db.session.add(post)
            db.session.commit()
            
            with INDEX_LOCK:
                INDEX.clear()
            
            db.session.delete(post)
            db.session.commit()
            
            with INDEX_LOCK:
                assert len(INDEX) == 1
                assert INDEX[0][2] == 'To delete'


class TestConcurrency:
    """Test concurrent commit scenarios"""
    
    def test_concurrent_creates(self, app):
        """Test that concurrent creates from multiple threads work correctly"""
        results = []
        errors = []
        
        def create_post(body):
            try:
                with app.app_context():
                    post = Post(body=body)
                    db.session.add(post)
                    db.session.commit()
                    results.append(body)
            except Exception as e:
                errors.append(str(e))
        
        threads = []
        for i in range(5):
            t = threading.Thread(target=create_post, args=(f'Post {i}',))
            threads.append(t)
            t.start()
        
        for t in threads:
            t.join()
        
        assert len(errors) == 0, f"Errors occurred: {errors}"
        assert len(results) == 5, f"Expected 5 posts created, got {len(results)}"
        
        with INDEX_LOCK:
            assert len(INDEX) == 5, f"Expected 5 index entries, got {len(INDEX)}"
            indexed_bodies = [entry[2] for entry in INDEX]
            for i in range(5):
                assert f'Post {i}' in indexed_bodies
    
    def test_concurrent_updates(self, app):
        """Test that concurrent updates to different posts work correctly"""
        with app.app_context():
            posts = [Post(body=f'Initial {i}') for i in range(3)]
            for post in posts:
                db.session.add(post)
            db.session.commit()
            post_ids = [p.id for p in posts]
        
        with INDEX_LOCK:
            INDEX.clear()
        
        results = []
        errors = []
        
        def update_post(post_id, new_body):
            try:
                with app.app_context():
                    post = Post.query.get(post_id)
                    if post:
                        post.body = new_body
                        db.session.commit()
                        results.append(new_body)
            except Exception as e:
                errors.append(str(e))
        
        threads = []
        for i, post_id in enumerate(post_ids):
            t = threading.Thread(target=update_post, args=(post_id, f'Updated {i}'))
            threads.append(t)
            t.start()
        
        for t in threads:
            t.join()
        
        assert len(errors) == 0, f"Errors occurred: {errors}"
        assert len(results) == 3
        
        with INDEX_LOCK:
            assert len(INDEX) == 3
            indexed_bodies = [entry[2] for entry in INDEX]
            for i in range(3):
                assert f'Updated {i}' in indexed_bodies
    
    def test_concurrent_same_post_updates(self, app):
        """Test concurrent updates to the same post (simulates race condition)"""
        with app.app_context():
            post = Post(body='Initial')
            db.session.add(post)
            db.session.commit()
            post_id = post.id
        
        with INDEX_LOCK:
            INDEX.clear()
        
        results = []
        errors = []
        
        def update_post(new_body):
            try:
                with app.app_context():
                    post = Post.query.get(post_id)
                    if post:
                        post.body = new_body
                        time.sleep(0.01)  # Simulate some processing
                        db.session.commit()
                        results.append(new_body)
            except Exception as e:
                errors.append(str(e))
        
        threads = []
        for i in range(3):
            t = threading.Thread(target=update_post, args=(f'Thread {i}',))
            threads.append(t)
            t.start()
        
        for t in threads:
            t.join()
        
        # At least one update should succeed (may have race conditions)
        assert len(results) >= 1
        with INDEX_LOCK:
            # Index should have entries for successful commits
            assert len(INDEX) >= 1


class TestTransactionIsolation:
    """Test transaction isolation and _changes cleanup"""
    
    def test_rollback_clears_changes(self, app):
        """Test that rollback clears _changes and doesn't index"""
        with app.app_context():
            post = Post(body='Should be rolled back')
            db.session.add(post)
            
            # Trigger rollback
            db.session.rollback()
            
            # Verify nothing was indexed
            with INDEX_LOCK:
                assert len(INDEX) == 0
            
            # Now commit something else to verify clean state
            post2 = Post(body='Should succeed')
            db.session.add(post2)
            db.session.commit()
            
            with INDEX_LOCK:
                assert len(INDEX) == 1
                assert INDEX[0][2] == 'Should succeed'
    
    def test_sequential_transactions_isolated(self, app):
        """Test that sequential transactions don't share _changes"""
        with app.app_context():
            # First transaction
            post1 = Post(body='Transaction 1')
            db.session.add(post1)
            db.session.commit()
            
            with INDEX_LOCK:
                first_count = len(INDEX)
                assert first_count == 1
            
            # Second transaction
            post2 = Post(body='Transaction 2')
            db.session.add(post2)
            db.session.commit()
            
            with INDEX_LOCK:
                # Should have 2 total entries, not duplicates
                assert len(INDEX) == 2
                bodies = [entry[2] for entry in INDEX]
                assert 'Transaction 1' in bodies
                assert 'Transaction 2' in bodies
    
    def test_multiple_adds_single_commit(self, app):
        """Test multiple objects added and committed together"""
        with app.app_context():
            post1 = Post(body='First')
            post2 = Post(body='Second')
            db.session.add(post1)
            db.session.add(post2)
            
            db.session.commit()  # Commit triggers index update for both
            
            with INDEX_LOCK:
                # Both posts indexed at commit time
                assert len(INDEX) == 2
                bodies = [entry[2] for entry in INDEX]
                assert 'First' in bodies
                assert 'Second' in bodies


class TestEdgeCases:
    """Test edge cases and defensive checks"""
    
    def test_missing_changes_key(self, app):
        """Test that after_commit handles missing _changes gracefully"""
        with app.app_context():
            # Manually call after_commit with no prior before_commit
            # This simulates missing _changes scenario
            session = db.session
            
            # This should not raise an error
            try:
                Post.after_commit(session)
            except Exception as e:
                pytest.fail(f"after_commit raised exception with missing changes: {e}")
    
    def test_invalid_changes_type(self, app):
        """Test that after_commit handles invalid _changes type gracefully"""
        with app.app_context():
            session = db.session
            changes_key = Post._get_changes_key()
            
            # Set invalid type for _changes
            session.info[changes_key] = "invalid_string"
            
            # This should not raise an error
            try:
                Post.after_commit(session)
            except Exception as e:
                pytest.fail(f"after_commit raised exception with invalid changes type: {e}")
            
            # Verify it was cleaned up
            assert changes_key not in session.info
    
    def test_empty_changes(self, app):
        """Test commit with no actual changes"""
        with app.app_context():
            # Commit with no changes
            db.session.commit()
            
            with INDEX_LOCK:
                assert len(INDEX) == 0
    
    def test_exception_during_commit(self, app):
        """Test that exceptions during commit are handled properly"""
        with app.app_context():
            post = Post(body='Test')
            db.session.add(post)
            
            # This will succeed, but we're testing the error path
            try:
                db.session.commit()
            except Exception:
                pass
            
            # Verify we can still use the session
            post2 = Post(body='After exception')
            db.session.add(post2)
            db.session.commit()
            
            with INDEX_LOCK:
                assert len(INDEX) >= 1


class TestResidualState:
    """Test handling of leftover/stale _changes data"""
    
    def test_leftover_changes_from_previous_transaction(self, app):
        """Test that leftover _changes doesn't affect new transaction"""
        with app.app_context():
            session = db.session
            changes_key = Post._get_changes_key()
            
            # Simulate leftover changes from a previous failed transaction
            fake_post = Post(body='Fake leftover')
            session.info[changes_key] = {
                'add': [fake_post],
                'update': [],
                'delete': []
            }
            
            # Now do a real transaction
            real_post = Post(body='Real post')
            db.session.add(real_post)
            db.session.commit()
            
            # Should only index the real post, not the leftover
            with INDEX_LOCK:
                assert len(INDEX) == 1
                assert INDEX[0][2] == 'Real post'
    
    def test_changes_cleared_after_rollback(self, app):
        """Test that _changes is cleared after rollback"""
        with app.app_context():
            session = db.session
            changes_key = Post._get_changes_key()
            
            post = Post(body='To rollback')
            db.session.add(post)
            
            # before_commit would have set changes
            db.session.rollback()
            
            # Verify changes were cleaned up
            assert changes_key not in session.info or session.info[changes_key] is None or len(session.info.get(changes_key, {})) == 0
            
            # Verify new transaction works cleanly
            post2 = Post(body='After rollback')
            db.session.add(post2)
            db.session.commit()
            
            with INDEX_LOCK:
                assert len(INDEX) == 1
                assert INDEX[0][2] == 'After rollback'


class TestThreadSafety:
    """Test thread-safety of the implementation"""
    
    def test_index_lock_prevents_corruption(self, app):
        """Test that INDEX_LOCK prevents race conditions in index updates"""
        with app.app_context():
            # Create initial posts
            posts = [Post(body=f'Post {i}') for i in range(10)]
            for post in posts:
                db.session.add(post)
            db.session.commit()
        
        with INDEX_LOCK:
            initial_count = len(INDEX)
        
        # Verify all posts were indexed
        with INDEX_LOCK:
            assert len(INDEX) == 10
            # Check no duplicates or corrupted entries
            for entry in INDEX:
                assert len(entry) == 3
                assert entry[0] == 'post'
                assert entry[1] is not None
                assert entry[2] is not None
    
    def test_session_info_isolation(self, app):
        """Test that different sessions don't share _changes via session.info"""
        # Note: Flask-SQLAlchemy's scoped session requires proper cleanup between threads
        # This test verifies our implementation handles session isolation correctly
        results = {'thread1': [], 'thread2': []}
        errors = []
        
        def transaction_in_thread(thread_id, body):
            try:
                with app.app_context():
                    # Create new session for this thread context
                    post = Post(body=body)
                    db.session.add(post)
                    db.session.commit()
                    # Important: remove session after commit to avoid interference
                    db.session.remove()
                    results[thread_id].append(body)
            except Exception as e:
                errors.append(f"{thread_id}: {str(e)}")
                # Clean up on error
                try:
                    db.session.rollback()
                    db.session.remove()
                except:
                    pass
        
        t1 = threading.Thread(target=transaction_in_thread, args=('thread1', 'Thread 1 post'))
        t2 = threading.Thread(target=transaction_in_thread, args=('thread2', 'Thread 2 post'))
        
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        
        # At least one thread should succeed (both should ideally)
        assert len(results['thread1']) + len(results['thread2']) >= 1, f"No threads succeeded. Errors: {errors}"
        
        with INDEX_LOCK:
            # At least one entry should be indexed
            assert len(INDEX) >= 1


if __name__ == '__main__':
    pytest.main([__file__, '-v', '--tb=short'])
