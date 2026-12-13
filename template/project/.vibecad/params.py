"""`import params` for build123d parts: attribute access to src/params/system.toml.

    import params
    params.board.width_mm
"""
from vibecad import params as _p

_cache = None


def __getattr__(name):
    global _cache
    if _cache is None:
        _cache = _p.load()
    return getattr(_cache, name)
