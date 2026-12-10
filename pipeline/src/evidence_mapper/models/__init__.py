"""Model access for spec 007: one client interface, provider adapters, prices and cost.

Pipeline stages call models only through `ModelClient` (ADR 0005). Adapters hold everything
provider-specific, so the same stage code can later run against a local runtime (D-01).
"""
