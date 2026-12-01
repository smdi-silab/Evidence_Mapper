"""Source adapters (ADR 0014, spec 004).

Each adapter reads one kind of source and returns the same normalized `DocketRecord`. The freeze
step (`acquisition.freeze`) is shared by every adapter. Downstream stages read only frozen data.

- `base`: the adapter protocol and the normalized record models.
- `csv_export`: a Regulations.gov bulk-download CSV plus attachments downloaded by hand.
"""
