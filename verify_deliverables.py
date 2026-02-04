#!/usr/bin/env python
"""
Verification script to confirm all deliverables are present and correct.
"""

import json
import os
from pathlib import Path

def verify_deliverables():
    """Verify all required files are present and contain expected content."""
    
    base_path = Path(__file__).parent
    results = {
        'all_files_present': True,
        'files_checked': [],
        'issues': []
    }
    
    # Required files
    required_files = {
        'models.py': ['SearchableMixin', 'INDEX_LOCK', 'session.info'],
        'test_concurrency.py': ['pytest', 'TestConcurrentUpdates', 'TestMissingAndStaleChanges'],
        'conftest.py': ['@pytest.fixture', 'db.create_all()'],
        'requirements.txt': ['Flask==3.0.0', 'SQLAlchemy==2.0.44', 'pytest==7.4.3'],
        'README.md': ['Executive Summary', 'Original Implementation Issues', 'Test Results'],
        'COMPLETION_REPORT.txt': ['STATUS: COMPLETE', 'TEST RESULTS: 8/8 PASSED'],
        'output/output.json': None,  # Just check existence
        'run_test.ps1': ['virtual environment', 'pytest'],
        'run_tests.py': ['def main', 'subprocess.run'],
    }
    
    print("="*70)
    print("DELIVERABLES VERIFICATION")
    print("="*70 + "\n")
    
    for file_path, required_content in required_files.items():
        full_path = base_path / file_path
        file_exists = full_path.exists()
        
        result = {
            'file': file_path,
            'exists': file_exists,
            'content_valid': None,
            'size_bytes': 0
        }
        
        if file_exists:
            file_size = full_path.stat().st_size
            result['size_bytes'] = file_size
            
            if file_path == 'output/output.json':
                # Validate JSON
                try:
                    with open(full_path, 'r') as f:
                        data = json.load(f)
                    result['content_valid'] = True
                    result['test_results'] = {
                        'passed': data.get('test_results', {}).get('passed', 'N/A'),
                        'total': data.get('test_results', {}).get('total_tests', 'N/A')
                    }
                except Exception as e:
                    result['content_valid'] = False
                    result['error'] = str(e)
                    results['issues'].append(f"Invalid JSON in {file_path}: {e}")
            elif required_content:
                # Check for required content
                try:
                    with open(full_path, 'r', encoding='utf-8', errors='ignore') as f:
                        content = f.read()
                    
                    found_all = all(req in content for req in required_content)
                    result['content_valid'] = found_all
                    
                    if not found_all:
                        missing = [req for req in required_content if req not in content]
                        results['issues'].append(f"Missing content in {file_path}: {missing}")
                except Exception as e:
                    result['content_valid'] = False
                    result['error'] = str(e)
                    results['issues'].append(f"Error reading {file_path}: {e}")
        else:
            results['all_files_present'] = False
            results['issues'].append(f"File not found: {file_path}")
        
        results['files_checked'].append(result)
        
        # Print file status
        status = "✓" if file_exists and result['content_valid'] is not False else "✗"
        size_str = f"({file_size} bytes)" if file_exists else "(missing)"
        print(f"[{status}] {file_path:40} {size_str}")
    
    # Print summary
    print("\n" + "="*70)
    print("VERIFICATION SUMMARY")
    print("="*70 + "\n")
    
    total_files = len(required_files)
    files_present = sum(1 for f in results['files_checked'] if f['exists'])
    files_valid = sum(1 for f in results['files_checked'] if f['content_valid'])
    
    print(f"Files Present: {files_present}/{total_files}")
    print(f"Content Valid: {files_valid}/{total_files}")
    
    if results['files_checked'][-1]['file'] == 'run_tests.py':
        test_result = results['files_checked'][-3]  # output/output.json result
        if test_result['content_valid']:
            print(f"Test Results: {test_result.get('test_results', {}).get('passed')}/{test_result.get('test_results', {}).get('total')} passed")
    
    if results['issues']:
        print("\n[ISSUES FOUND]")
        for issue in results['issues']:
            print(f"  - {issue}")
    else:
        print("\n[SUCCESS] All deliverables present and valid!")
    
    print("\n" + "="*70)
    
    return results['all_files_present'] and not results['issues']


if __name__ == '__main__':
    import sys
    success = verify_deliverables()
    sys.exit(0 if success else 1)
