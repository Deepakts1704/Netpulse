# NetPulse

A small modular FastAPI application with in-memory device storage.

Start the development server from the project root:

```bash
python -m uvicorn app.main:app --reload
```

## Runtime and persistence

Uvicorn is the ASGI server, and FastAPI is the ASGI application. ASGI supports async endpoints such as the simulated probe. This small lab's async probe currently performs a synchronous SQLAlchemy lookup, which can block the event loop; production code should use a synchronous `def` route for synchronous database work or an async database driver. Older WSGI applications use a synchronous interface rather than ASGI's native async model.

Device and alert data is stored in `netpulse.db` and persists across server restarts.

Log redaction is a last-resort safety net for specific top-level fields. Do not log whole request bodies, personal data, or nested sensitive structures.
# Netpulse
# Netpulse
