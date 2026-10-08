"""Basic tests for the scienta_mtrx_unlock package."""


from scienta_mtrx_unlock import __all__
from scienta_mtrx_unlock.__main__ import hello


def test_package_imports() -> None:
    """Test that the package can be imported."""
    assert isinstance(__all__, list)

def test_hello_function() -> None:
    """Test the hello function."""
    result = hello()
    assert isinstance(result, str)
    assert "scienta_mtrx_unlock" in result

