"""Retrieval knobs: every top-k, cutoff and fetch size lives here, nowhere else."""

TOP_K = 3  # sources handed to the model (parents for parent_child, chunks for fixed)
CUTOFF = 0.40  # cosine similarity; below this a chunk is dropped. If none pass -> "not found", no model call
FETCH_K = 10  # candidates pulled from Chroma before cutoff / collapsing children into parents
DEDUPE_JACCARD = 0.80  # two chunks sharing >= 80% of their words count as duplicates
