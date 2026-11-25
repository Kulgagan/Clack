"""LLM engines package (BUILD.md 7.3): engine.py (shared types), mlx_engine.py (in-process MLX with staged prefill), prompt_cache.py (MLX's kept prompt start on disk), openai_compat.py (Ollama / llama-server over HTTP), profiles.py (config/models.toml), factory.py (picks the engine).

Used by: runtime.py, turn.py, dictation, scene3d, memory and agents.
"""
