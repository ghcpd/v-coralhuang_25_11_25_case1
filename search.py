"""
search.py
---------
Thread-safe mock search index with atomic updates and operation log.
"""

import threading
import time
from copy import deepcopy


class MockSearchIndex:
    def __init__(self):
        self._lock = threading.RLock()
        self._indices = {}  # {index_name: {id: body}}
        self._log = []      # [{seq, ts, op, index, id, body}]
        self._seq = 0

    def upsert(self, index_name, obj):
        with self._lock:
            self._seq += 1
            body = obj.to_index()
            self._indices.setdefault(index_name, {})[obj.id] = body
            entry = {
                "seq": self._seq,
                "ts": time.time(),
                "op": "upsert",
                "index": index_name,
                "id": obj.id,
                "body": body,
            }
            self._log.append(entry)
            return entry

    def delete(self, index_name, obj):
        with self._lock:
            self._seq += 1
            idx = self._indices.setdefault(index_name, {})
            idx.pop(obj.id, None)
            entry = {
                "seq": self._seq,
                "ts": time.time(),
                "op": "delete",
                "index": index_name,
                "id": obj.id,
                "body": None,
            }
            self._log.append(entry)
            return entry

    def get(self, index_name, obj_id):
        with self._lock:
            return deepcopy(self._indices.get(index_name, {}).get(obj_id))

    def all_entries(self, index_name=None):
        with self._lock:
            if index_name is None:
                return deepcopy(self._indices)
            return deepcopy(self._indices.get(index_name, {}))

    def log(self):
        with self._lock:
            return deepcopy(self._log)

    def clear(self):
        with self._lock:
            self._indices.clear()
            self._log.clear()
            self._seq = 0


# Global mock index instance
INDEX = MockSearchIndex()


def add_to_index(index_name, obj):
    return INDEX.upsert(index_name, obj)


def remove_from_index(index_name, obj):
    return INDEX.delete(index_name, obj)
