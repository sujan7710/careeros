"""Background workers package (reserved for Celery + Redis in a later milestone).

Milestone 1 keeps ingestion execution decoupled and lightweight. In Milestone 2+,
periodic polling tasks, PDF archiving, deadline alerts, and daily digests will
be registered here using Celery workers backed by Redis.
"""

