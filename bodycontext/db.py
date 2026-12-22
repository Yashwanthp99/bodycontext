"""Tiny document-store interface: Firestore in production, in memory for tests and local runs.

Paths are tuples alternating collection/document names, e.g. ("users", uid, "meals", meal_id).
Range queries always filter and sort on the "date" field (YYYY-MM-DD strings).
"""
import copy
import threading


class MemoryDB:
    def __init__(self):
        self.docs = {}
        self.lock = threading.RLock()

    def get(self, path):
        with self.lock:
            doc = self.docs.get(tuple(path))
            return copy.deepcopy(doc) if doc is not None else None

    def set(self, path, data, merge=False):
        with self.lock:
            path = tuple(path)
            if merge and path in self.docs:
                self.docs[path].update(copy.deepcopy(data))
            else:
                self.docs[path] = copy.deepcopy(data)

    def delete(self, path):
        with self.lock:
            self.docs.pop(tuple(path), None)

    def query(self, collection, start=None, end=None):
        """[(doc_id, data)] in the collection with start <= date < end, sorted by date."""
        collection = tuple(collection)
        with self.lock:
            found = [(p[-1], copy.deepcopy(d)) for p, d in self.docs.items()
                     if len(p) == len(collection) + 1 and p[:-1] == collection
                     and (start is None or d.get("date", "") >= start) and (end is None or d.get("date", "") < end)]
        return sorted(found, key=lambda x: (x[1].get("date", ""), x[1].get("created_at", ""), x[0]))

    def increment(self, path, field, limit):
        """Atomically add 1 unless the value already reached limit. Returns the new value or None."""
        with self.lock:
            doc = self.docs.setdefault(tuple(path), {})
            if doc.get(field, 0) >= limit:
                return None
            doc[field] = doc.get(field, 0) + 1
            return doc[field]

    def delete_tree(self, path):
        path = tuple(path)
        with self.lock:
            for p in [p for p in self.docs if p[:len(path)] == path]:
                del self.docs[p]


class FirestoreDB:
    def __init__(self, project=None, database="(default)"):
        from google.cloud import firestore
        self.firestore = firestore
        self.client = firestore.Client(project=project, database=database)

    def _doc(self, path):
        return self.client.document("/".join(path))

    def get(self, path):
        snap = self._doc(path).get()
        return snap.to_dict() if snap.exists else None

    def set(self, path, data, merge=False):
        self._doc(path).set(data, merge=merge)

    def delete(self, path):
        self._doc(path).delete()

    def query(self, collection, start=None, end=None):
        from google.cloud.firestore_v1.base_query import FieldFilter
        q = self.client.collection("/".join(collection))
        if start is not None:
            q = q.where(filter=FieldFilter("date", ">=", start))
        if end is not None:
            q = q.where(filter=FieldFilter("date", "<", end))
        if start is not None or end is not None:
            q = q.order_by("date")
        found = [(s.id, s.to_dict()) for s in q.stream()]
        return sorted(found, key=lambda x: (x[1].get("date", ""), x[1].get("created_at", ""), x[0]))

    def increment(self, path, field, limit):
        ref = self._doc(path)

        @self.firestore.transactional
        def bump(transaction):
            snap = ref.get(transaction=transaction)
            value = (snap.to_dict() or {}).get(field, 0) if snap.exists else 0
            if value >= limit:
                return None
            transaction.set(ref, {field: value + 1}, merge=True)
            return value + 1
        return bump(self.client.transaction())

    def delete_tree(self, path):
        self.client.recursive_delete(self._doc(path)) if len(path) % 2 == 0 else \
            self.client.recursive_delete(self.client.collection("/".join(path)))
        self._doc(path).delete() if len(path) % 2 == 0 else None
