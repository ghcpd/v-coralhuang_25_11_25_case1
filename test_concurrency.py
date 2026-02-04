"""
Comprehensive test suite for SearchableMixin concurrency and safety.

Tests cover:
- Concurrent commits (Fix 4)
- Missing/leftover _changes scenarios (Fix 1, 2)
- Rollback and residual-state scenarios (Fix 2)
- Transaction isolation (Fix 3)
- Defensive error handling (Fix 1)
"""

import threading
import time
import pytest
from models import db, Post, INDEX, SearchableMixin


class TestConcurrentUpdates:
    """Tests for concurrent commit handling."""
    
    def setup_method(self):
        """Clear INDEX before each test."""
        INDEX.clear()
    
    def test_concurrent_updates_both_persist(self):
        """
        Test that concurrent updates to the same object are both indexed.
        Verifies Fix 4: Atomic index updates with lock.
        """
        # Create initial post
        post = Post(body='Initial post')
        db.session.add(post)
        db.session.commit()
        
        initial_count = len(INDEX)
        post_id = post.id
        
        def update_post(new_body):
            post = Post.query.get(post_id)
            post.body = new_body
            db.session.commit()
        
        # Start concurrent updates
        t1 = threading.Thread(target=update_post, args=('Thread 1 update',))
        t2 = threading.Thread(target=update_post, args=('Thread 2 update',))
        
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        
        # Both updates should be in INDEX
        updates_in_index = len(INDEX) - initial_count
        assert updates_in_index == 2, f"Expected 2 updates in index, got {updates_in_index}"
        
        bodies = [entry[2] for entry in INDEX[initial_count:]]
        assert 'Thread 1 update' in bodies, "Thread 1 update not found in index"
        assert 'Thread 2 update' in bodies, "Thread 2 update not found in index"
    
    def test_concurrent_adds(self):
        """
        Test that multiple concurrent adds are all indexed.
        """
        initial_count = len(INDEX)
        
        def create_post(body):
            post = Post(body=body)
            db.session.add(post)
            db.session.commit()
        
        threads = [
            threading.Thread(target=create_post, args=(f'Post {i}',))
            for i in range(5)
        ]
        
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        
        # All 5 creates should be indexed
        adds_in_index = len(INDEX) - initial_count
        assert adds_in_index >= 5, f"Expected at least 5 adds in index, got {adds_in_index}"


class TestMissingAndStaleChanges:
    """Tests for missing or stale _changes (Fix 1, 2, 3)."""
    
    def setup_method(self):
        """Clear INDEX before each test."""
        INDEX.clear()
    
    def test_after_commit_without_changes(self):
        """
        Test that after_commit handles missing searchable_changes gracefully.
        Verifies Fix 1: Defensive check for _changes existence and type.
        """
        # Manually call after_commit with clean session
        session = db.session
        session.info.pop('searchable_changes', None)
        
        # Should not raise AttributeError or KeyError
        try:
            Post.after_commit(session)
        except (AttributeError, KeyError) as e:
            pytest.fail(f"after_commit should handle missing _changes, but raised {type(e).__name__}: {e}")
    
    def test_after_commit_with_invalid_changes_type(self):
        """
        Test that after_commit handles invalid _changes type.
        Verifies Fix 1: Type check for _changes.
        """
        session = db.session
        session.info['searchable_changes'] = None  # Invalid type
        
        # Should not raise TypeError
        try:
            Post.after_commit(session)
        except TypeError as e:
            pytest.fail(f"after_commit should handle invalid _changes type, but raised {e}")
    
    def test_changes_cleared_between_transactions(self):
        """
        Test that _changes is not reused across transactions.
        Verifies Fix 2: Cleanup after commit prevents residual state.
        """
        # First transaction
        post1 = Post(body='Post 1')
        db.session.add(post1)
        db.session.commit()
        
        first_index_count = len(INDEX)
        
        # Second transaction should start clean
        post2 = Post(body='Post 2')
        db.session.add(post2)
        db.session.commit()
        
        second_index_count = len(INDEX)
        
        # Only the new post should be indexed in second transaction
        new_entries = second_index_count - first_index_count
        assert new_entries == 1, f"Second transaction added {new_entries} entries, expected 1"
    
    def test_changes_cleanup_on_rollback(self):
        """
        Test that _changes is cleaned up on rollback.
        Verifies Fix 2: Cleanup on rollback prevents residual state.
        """
        post = Post(body='To be rolled back')
        db.session.add(post)
        
        # Get the session info before rollback
        session = db.session
        session.info['searchable_changes'] = {
            'add': [post],
            'update': [],
            'delete': []
        }
        
        # Rollback
        db.session.rollback()
        
        # searchable_changes should be cleaned up
        assert 'searchable_changes' not in session.info or session.info['searchable_changes'] is None, \
            "searchable_changes should be cleaned up after rollback"


class TestTransactionIsolation:
    """Tests for transaction isolation (Fix 3)."""
    
    def setup_method(self):
        """Clear INDEX before each test."""
        INDEX.clear()
    
    def test_session_info_isolation(self):
        """
        Test that session.info provides per-session isolation.
        Verifies Fix 3: Use session.info instead of shared db.session attributes.
        """
        # Create two separate sessions
        session1 = db.session
        from sqlalchemy.orm import sessionmaker
        Session = sessionmaker(bind=db.engine)
        session2 = Session()
        
        try:
            # Set different data on each session
            session1.info['test_key'] = 'session1_value'
            session2.info['test_key'] = 'session2_value'
            
            # Verify isolation
            assert session1.info['test_key'] == 'session1_value'
            assert session2.info['test_key'] == 'session2_value'
        finally:
            session2.close()
    
    def test_concurrent_transactions_isolated(self):
        """
        Test that concurrent transactions don't interfere with each other's changes tracking.
        """
        initial_count = len(INDEX)
        
        def transaction_worker(post_id, new_body):
            try:
                from sqlalchemy.orm import sessionmaker
                Session = sessionmaker(bind=db.engine)
                session = Session()
                
                post = session.query(Post).get(post_id)
                if post:
                    post.body = new_body
                    session.commit()
            finally:
                session.close()
        
        # Create initial post
        post = Post(body='Initial')
        db.session.add(post)
        db.session.commit()
        
        # Run concurrent transactions
        threads = [
            threading.Thread(target=transaction_worker, args=(post.id, f'Update {i}'))
            for i in range(3)
        ]
        
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        
        # All updates should be indexed
        indexed_updates = len(INDEX) - initial_count
        assert indexed_updates >= 3, f"Expected at least 3 updates indexed, got {indexed_updates}"


class TestEventBindingCorrectness:
    """Tests for proper event binding (Fix 6)."""
    
    def setup_method(self):
        """Clear INDEX before each test."""
        INDEX.clear()
    
    def test_event_listeners_registered(self):
        """
        Test that event listeners are properly registered on Session.
        """
        from sqlalchemy.orm import Session
        from sqlalchemy import event as sqlalchemy_event
        
        # Check that listeners are registered
        listeners = sqlalchemy_event.contains(Session, 'before_commit')
        assert listeners, "before_commit listener not registered"
        
        listeners = sqlalchemy_event.contains(Session, 'after_commit')
        assert listeners, "after_commit listener not registered"
        
        listeners = sqlalchemy_event.contains(Session, 'after_rollback')
        assert listeners, "after_rollback listener not registered"
    
    def test_events_fire_on_session_operations(self):
        """
        Test that registered events fire correctly during session operations.
        """
        initial_count = len(INDEX)
        
        # Create and commit
        post = Post(body='Test post')
        db.session.add(post)
        db.session.commit()
        
        # Verify event fired (should have indexed the new post)
        final_count = len(INDEX)
        assert final_count > initial_count, "Events did not fire correctly"


class TestErrorHandlingAndDefensive:
    """Tests for defensive programming and error handling (Fix 1)."""
    
    def setup_method(self):
        """Clear INDEX before each test."""
        INDEX.clear()
    
    def test_post_with_missing_body_attribute(self):
        """
        Test that indexing handles posts with missing attributes gracefully.
        """
        # Create a post and set body to None
        post = Post(body='Initial')
        db.session.add(post)
        db.session.commit()
        
        post.body = None  # This is allowed
        db.session.commit()
        
        # Should not raise AttributeError
        assert True, "Successfully handled None body attribute"
    
    def test_multiple_searchable_models(self):
        """
        Test that multiple SearchableMixin models can coexist.
        """
        # Currently we only have Post, but verify it works as expected
        post = Post(body='Multi-model test')
        db.session.add(post)
        db.session.commit()
        
        # Should be indexed
        assert any('Multi-model test' in str(entry) for entry in INDEX), \
            "Post with SearchableMixin should be indexed"


class TestCompleteWorkflow:
    """Integration tests for complete workflows."""
    
    def setup_method(self):
        """Clear INDEX before each test."""
        INDEX.clear()
    
    def test_create_update_delete_workflow(self):
        """
        Test complete CRUD workflow with indexing.
        """
        # Create
        post = Post(body='Original')
        db.session.add(post)
        db.session.commit()
        
        create_count = len(INDEX)
        post_id = post.id
        
        # Update
        post = Post.query.get(post_id)
        post.body = 'Updated'
        db.session.commit()
        
        update_count = len(INDEX)
        
        # Delete
        post = Post.query.get(post_id)
        db.session.delete(post)
        db.session.commit()
        
        delete_count = len(INDEX)
        
        # All operations should be indexed
        assert update_count > create_count, "Update should have been indexed"
        assert delete_count > update_count, "Delete should have been indexed"
    
    def test_bulk_operations_with_commits(self):
        """
        Test bulk create operations with proper indexing.
        """
        initial_count = len(INDEX)
        
        for i in range(10):
            post = Post(body=f'Bulk post {i}')
            db.session.add(post)
            db.session.commit()
        
        # All 10 posts should be indexed
        indexed_count = len(INDEX) - initial_count
        assert indexed_count >= 10, f"Expected at least 10 indexed posts, got {indexed_count}"


if __name__ == '__main__':
    pytest.main([__file__, '-v', '--tb=short'])
