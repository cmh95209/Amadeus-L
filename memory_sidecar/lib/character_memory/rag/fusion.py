"""Shared weighted RRF and confidence scoring for hybrid backends."""
from collections.abc import Hashable
from .base import Hit
from ..memory import recall_policy

def fuse(queries, candidates, k, rrf_k, min_dense_similarity, result_key, document):
    # Reciprocal Rank Fusion over result groups, weight-scaled. Normal
    # documents form one group per positional node. A memory may stamp
    # several index keys with the same `_result_id`; those keys then rank
    # as one result and cannot consume several top-k slots.
    scores: dict[Hashable, float] = {}
    representative: dict[Hashable, int] = {}
    sim_by_result: dict[Hashable, float] = {}
    lexical_by_result: dict[Hashable, float] = {}
    confidence_by_result: dict[Hashable, float] = {}
    confidence_failure: dict[Hashable, float] = {}
    max_query_weight = max((weight for _, weight in queries), default=0.0)
    use_max = str(getattr(recall_policy, "QUERY_COMBINE", "max")).lower() == "max"

    for (_, weight), (bm25_hits, dense_hits) in zip(queries, candidates):
        best_lexical = max((lexical for _, _, lexical in bm25_hits), default=0.0)
        q_lex_conf: dict[Hashable, float] = {}
        q_dense_conf: dict[Hashable, float] = {}
        for pos, rank, lexical in bm25_hits:
            key = result_key(pos)
            scores[key] = scores.get(key, 0.0) + weight / (rrf_k + rank + 1)
            representative.setdefault(key, pos)
            lexical_by_result[key] = max(
                lexical_by_result.get(key, 0.0), lexical
            )
            if best_lexical > 0.0:
                c = recall_policy.lexical_confidence(lexical, best_lexical)
                if c > q_lex_conf.get(key, 0.0):
                    q_lex_conf[key] = c
        for pos, rank, sim in dense_hits:
            key = result_key(pos)
            scores[key] = scores.get(key, 0.0) + weight / (rrf_k + rank + 1)
            representative.setdefault(key, pos)
            if sim > sim_by_result.get(key, -1.0):
                sim_by_result[key] = sim
            c = recall_policy.dense_confidence(sim, min_dense_similarity)
            if c > q_dense_conf.get(key, 0.0):
                q_dense_conf[key] = c

        if max_query_weight > 0.0:
            w_scale = max(0.0, min(1.0, float(weight) / max_query_weight))
            alone_cap = float(getattr(recall_policy, "BM25_MAX_ALONE_CONF", 0.45))
            for key in set(q_lex_conf) | set(q_dense_conf):
                lc = q_lex_conf.get(key, 0.0)
                dc = q_dense_conf.get(key, 0.0)
                if dc <= 0.0 and lc > alone_cap:
                    # Uncorroborated BM25 (often stop-word overlap in long prompts)
                    # cannot claim full 1.0 relevance on its own.
                    lc = alone_cap
                # Within ONE query, BM25 + dense reinforce via probabilistic OR.
                q_conf = (1.0 - (1.0 - lc) * (1.0 - dc)) * w_scale
                if use_max:
                    if q_conf > confidence_by_result.get(key, 0.0):
                        confidence_by_result[key] = q_conf
                else:
                    confidence_failure[key] = confidence_failure.get(key, 1.0) * (1.0 - q_conf)

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)[:k]
    # Preserve rank-only RRF as the ordering score and expose it separately
    # from confidence-based relevance. Calibrated lexical and dense signals
    # prevent weak baseline similarity or multi-query windows from saturating
    # unrelated memories to 1.0.
    max_rrf = sum(weight for _, weight in queries) * (
        2.0 / (rrf_k + 1)
    )
    hits: list[Hit] = []
    for key, score in ranked:
        pos = representative[key]
        text, source, metadata = document(pos)
        meta = dict(metadata)
        meta["similarity"] = sim_by_result.get(key, 0.0)
        meta["dense_similarity"] = sim_by_result.get(key, 0.0)
        meta["bm25_score"] = lexical_by_result.get(key, 0.0)
        meta["rrf_relevance"] = (
            max(0.0, min(1.0, float(score) / max_rrf))
            if max_rrf > 0.0
            else 0.0
        )
        raw_rel = (
            confidence_by_result.get(key, 0.0)
            if use_max
            else 1.0 - confidence_failure.get(key, 1.0)
        )
        meta["normalized_relevance"] = max(0.0, min(1.0, float(raw_rel)))
        hits.append(
            Hit(text=text, score=score, source=source, metadata=meta)
        )
    return hits

