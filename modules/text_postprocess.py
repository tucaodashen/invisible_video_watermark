from collections import Counter
from datasketch import MinHash, MinHashLSH


def group_text(strings, threshold=0.5, min_samples=1):
    """Exact matching for short values. Hash each distinct longer string once."""
    counts = Counter(s for s in strings if isinstance(s, str) and s.strip())
    lsh = MinHashLSH(threshold=threshold, num_perm=128)
    groups = []
    for text, n in counts.most_common():
        normalized = text.casefold()
        matches = []
        if len(text) >= 3:
            signature = MinHash(num_perm=128)
            for i in range(len(normalized) - 2):
                signature.update(normalized[i : i + 3].encode("utf-8"))
            matches = lsh.query(signature)
            if not matches:
                lsh.insert(len(groups), signature)
        if matches:
            groups[min(matches)].extend([text] * n)
        else:
            groups.append([text] * n)
    return [group for group in groups if len(group) >= min_samples]
