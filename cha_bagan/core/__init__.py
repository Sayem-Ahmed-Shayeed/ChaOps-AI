"""The domain core: pure logic with no I/O.

Rule (enforced by tests/architecture/test_core_imports.py): modules in this package import
only the Python standard library and other modules of this package. Everything from the
outside world comes in through the ports in ports.py.
"""
