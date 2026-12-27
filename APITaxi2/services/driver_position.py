"""Coordinate concurrent devices on the vehicle row, never on a client status."""
from flask import current_app, request


def owner_key(taxi_id):
    return f'rezo:gps-owner:{taxi_id}'


def current_device():
    return request.headers.get('X-Rezo-Driver-Device') or None


def owns_position(taxi_id):
    owner = current_app.redis.get(owner_key(taxi_id))
    if owner is None:
        return None
    return current_device() == (owner.decode() if isinstance(owner, bytes) else owner)
