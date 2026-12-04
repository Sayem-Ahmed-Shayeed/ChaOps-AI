"""Keys of the live facts the worker shares with every API copy, in the store's platform_state table. Owner: Tomal."""

HEARTBEAT_KEY = "worker_heartbeat"  # written every 2 s by the worker
LLM_BREAKER_KEY = "llm_breaker"  # the AI circuit breaker, saved after every analysis
