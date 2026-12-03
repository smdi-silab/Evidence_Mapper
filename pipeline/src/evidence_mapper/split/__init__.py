"""Near-duplicate clustering and the development/holdout split (spec 005).

Reads a frozen docket (spec 004) and never writes to it (ADR 0007). Committed outputs hold
IDs, hashes, scores, counts, parameters and page numbers only (SP-01).
"""
