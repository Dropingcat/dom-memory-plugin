"""DOM memory plugin for Hermes.

The host loads this package and calls :func:`register` with its plugin
context.  The registered ``pre_llm_call`` callback is the only runtime entry
point; it builds the DOM context and returns it as ``{"context": ...}``.
"""
from .plugin import inject_dom_context, register

__all__ = ["inject_dom_context", "register"]
