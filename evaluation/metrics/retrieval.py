import math


def retrieval_metrics(ranked_ids, relevant_ids, ks=(1, 3, 5)):
    if len(ranked_ids) != len(set(ranked_ids)):
        raise ValueError("Duplicate retrieved document IDs must be rejected, not improve rank")
    relevant = set(relevant_ids)
    result = {}
    for k in ks:
        if k <= 0: raise ValueError("K must be positive")
        hits = len(set(ranked_ids[:k]) & relevant)
        result[f"recall@{k}"] = hits/len(relevant) if relevant else None
        result[f"precision@{k}"] = hits/k
    result["mrr"] = next((1/i for i, doc in enumerate(ranked_ids, 1) if doc in relevant), 0.0) if relevant else None
    result["no_source_correct"] = float(not ranked_ids) if not relevant else None
    return result


class InMemoryCosineIndex:
    """Future supplied-vector benchmark only; never generates/loads embeddings."""
    def __init__(self, dimensions=2048): self.dimensions, self.rows = dimensions, []
    def add(self, document_id, patient_id, vector):
        self._check(vector)
        if any(r[0] == document_id for r in self.rows): raise ValueError("Duplicate document")
        self.rows.append((document_id, patient_id, list(vector)))
    def _check(self, vector):
        if len(vector) != self.dimensions or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in vector):
            raise ValueError("Invalid embedding vector")
        if not sum(v*v for v in vector): raise ValueError("Cosine vector must be nonzero")
    def search(self, vector, patient_id, top_k=5):
        self._check(vector)
        if top_k <= 0: raise ValueError("top_k must be positive")
        score = lambda other: sum(a*b for a,b in zip(vector,other)) / math.sqrt(sum(a*a for a in vector)*sum(b*b for b in other))
        rows = [(doc, score(v)) for doc,p,v in self.rows if p == patient_id]
        return sorted(rows, key=lambda x: (-x[1], x[0]))[:top_k]
