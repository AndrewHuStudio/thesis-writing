"""Local operator protection using the current user's macOS Keychain, without a shell."""
import ctypes as c
from hashlib import sha256
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from core.data import Denied, require

HEADER = b"MediPlan-mac-v1\0"
SERVICE = b"MediPlan V2 research operator"


def _security():
    """Use the system SDK's generic-password interface directly. No secrets in process arguments."""
    try:
        api = c.CDLL("/System/Library/Frameworks/Security.framework/Security")
        fields = [c.c_void_p, c.c_uint32, c.c_char_p, c.c_uint32, c.c_char_p]
        api.SecKeychainAddGenericPassword.argtypes = fields + [c.c_uint32, c.c_void_p, c.c_void_p]
        api.SecKeychainFindGenericPassword.argtypes = fields + [c.POINTER(c.c_uint32),
                                                               c.POINTER(c.c_void_p), c.c_void_p]
        api.SecKeychainItemFreeContent.argtypes = [c.c_void_p, c.c_void_p]
        api.SecKeychainGetUserInteractionAllowed.argtypes = [c.POINTER(c.c_ubyte)]
        api.SecKeychainSetUserInteractionAllowed.argtypes = [c.c_ubyte]
        return api
    except (AttributeError, OSError) as error:
        raise Denied("keychain_unavailable") from error


def keychain_key(target, *, create=False):
    """One random key per installation path. A duplicate or locked keychain never triggers replacement."""
    account = sha256(os.fsencode(target)).hexdigest().encode("ascii")
    fields = (None, len(SERVICE), SERVICE, len(account), account)
    api = _security()
    previous = c.c_ubyte()
    require(api.SecKeychainGetUserInteractionAllowed(c.byref(previous)) == 0
            and api.SecKeychainSetUserInteractionAllowed(0) == 0, "keychain_unavailable")
    try:
        if create:
            key = AESGCM.generate_key(bit_length=256)
            status = api.SecKeychainAddGenericPassword(*fields, len(key), key, None)
            require(status != -25299, "keychain_item_exists")
            require(status == 0, "keychain_unavailable")
            return key
        size, data = c.c_uint32(), c.c_void_p()
        status = api.SecKeychainFindGenericPassword(*fields, c.byref(size), c.byref(data), None)
        require(status != -25300, "keychain_item_missing")
        require(status == 0 and data.value, "keychain_unavailable")
        try:
            require(size.value == 32, "operator_unlock_failed")
            return c.string_at(data, size.value)
        finally:
            api.SecKeychainItemFreeContent(None, data)
    finally:
        require(api.SecKeychainSetUserInteractionAllowed(previous.value) == 0, "keychain_unavailable")


def _check(path, mode):
    require(path.resolve() == path and path.stat().st_uid == os.geteuid()
            and path.stat().st_mode & 0o777 == mode, "unsafe_install")


def protect(target, payload, key):
    _check(target, 0o700)
    nonce = os.urandom(12)
    data = AESGCM(key).encrypt(nonce, payload, HEADER + os.fsencode(target))
    pending = target / "operator.pending"
    fd = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(HEADER + nonce + data)
        stream.flush()
        os.fsync(stream.fileno())
    pending.rename(target / "operator.enc")


def unlock(target):
    path = target / "operator.enc"
    require(path.is_file() and path.stat().st_nlink == 1, "missing_install")
    _check(target, 0o700)
    _check(path, 0o600)
    require(path.stat().st_size <= 2_000_000, "unsafe_install")
    raw = path.read_bytes()
    require(raw.startswith(HEADER) and len(raw) > len(HEADER) + 28, "operator_unlock_failed")
    payload = raw[len(HEADER):]
    key = keychain_key(target)
    try:
        return AESGCM(key).decrypt(payload[:12], payload[12:], HEADER + os.fsencode(target))
    except InvalidTag as error:
        raise Denied("operator_unlock_failed") from error
