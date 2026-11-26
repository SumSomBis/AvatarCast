"""AvatarCast Studio."""
# Use the operating system's certificate store (Windows/macOS) for HTTPS. On campus or office networks that
# inspect HTTPS, Python's own certificate list rejects the connection and the natural voices silently fail.
try:
    import truststore

    truststore.inject_into_ssl()
except Exception:
    pass
