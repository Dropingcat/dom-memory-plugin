"""Hook modules for the Hermes DOM memory plugin.

* ``plan_hook``            — plan file / plan text -> DOM plan memory.
* ``plan_check_hook``      — per-prompt duty cycle (autostart, inbox, brief).
* ``llm_context``          — ``pre_llm_call`` context builder.
* ``gate_router``          — tau-gate, L7, permission manager.
* ``skill_queue_producer`` — brief step -> ``select_step`` queue block.
* ``feedback_record``      — JSONL feedback log.
* ``observability``        — per-turn JSONL snapshots.
"""
