"""Host ProtectedStorage providers for Windows and Linux.
No key export/discovery, no ambient HTTP credentials, no plaintext fallback.
The deployment must still protect ledger access and declare retention/principal.
"""
import ctypes
import hashlib
import hmac
import stat
import sys
import os
from ctypes import wintypes

class WindowsUserProtection:
    authenticated_encryption = True

    def journal_checksum(self, packet):
        return hashlib.sha256(packet).digest()  # Existing DPAPI journal format.

    def __init__(self):
        if os.name != 'nt':
            raise RuntimeError('protected_storage_unavailable: supply a host key service')
        self.crypt = ctypes.WinDLL('crypt32', use_last_error=True)
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.kernel.LocalFree.argtypes = [ctypes.c_void_p]
        self.kernel.LocalFree.restype = ctypes.c_void_p
        class Blob(ctypes.Structure):
            _fields_ = [('size', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_ubyte))]
        self.Blob = Blob
        for name in ('CryptProtectData', 'CryptUnprotectData'):
            fn = getattr(self.crypt, name)
            fn.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.POINTER(Blob),
                           ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
            fn.restype = wintypes.BOOL

    def _transform(self, data, aad, protect):
        if not isinstance(data, bytes) or not isinstance(aad, bytes): raise TypeError('bytes required')
        source = ctypes.create_string_buffer(data)
        entropy = ctypes.create_string_buffer(aad)
        inp = self.Blob(len(data), ctypes.cast(source, ctypes.POINTER(ctypes.c_ubyte)))
        ent = self.Blob(len(aad), ctypes.cast(entropy, ctypes.POINTER(ctypes.c_ubyte)))
        out = self.Blob()
        fn = self.crypt.CryptProtectData if protect else self.crypt.CryptUnprotectData
        if not fn(ctypes.byref(inp), None, ctypes.byref(ent), None, None, 1, ctypes.byref(out)):
            # Only a safe numeric error boundary; no secret exception payload.
            raise OSError('protected_storage_failed')
        try: return ctypes.string_at(out.data, out.size)
        finally: self.kernel.LocalFree(out.data)

    def seal(self, data, associated_data): return self._transform(data, associated_data, True)
    def open(self, data, associated_data): return self._transform(data, associated_data, False)


class LinuxKeyProtection:
    """One deployment-owned master key per ledger, independent encryption and MAC keys."""
    authenticated_encryption = True

    def __init__(self, path):
        if sys.platform != 'linux' or not isinstance(path, str) or not os.path.isabs(path):
            raise ValueError('linux_key_configuration')
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY)
        try:
            meta = os.fstat(fd)
            if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.geteuid()
                    or stat.S_IMODE(meta.st_mode) not in (0o400, 0o600)
                    or meta.st_nlink != 1 or meta.st_size != 32):
                raise ValueError('linux_key_file')
            key = os.read(fd, 33)
            if len(key) != 32:
                raise ValueError('linux_key_size')
        finally:
            os.close(fd)
        material = HKDF(algorithm=hashes.SHA256(), length=64, salt=None,
                        info=b'alula-service-call/2/linux-aesgcm/v1').derive(key)
        self.cipher = AESGCM(material[:32])
        self._mac_key = material[32:]

    def seal(self, data, associated_data):
        nonce = os.urandom(12)
        return nonce + self.cipher.encrypt(nonce, data, associated_data)

    def open(self, data, associated_data):
        from cryptography.exceptions import InvalidTag
        if len(data) < 28:
            raise OSError('protected_storage_invalid')
        try:
            return self.cipher.decrypt(data[:12], data[12:], associated_data)
        except InvalidTag:
            raise OSError('protected_storage_invalid') from None

    def journal_checksum(self, packet):
        return hmac.digest(self._mac_key, packet, 'sha256')


def select_protection(config):
    if isinstance(config, dict):
        if config == {'provider': 'windows-dpapi'}:
            return WindowsUserProtection()
        if set(config) == {'provider', 'key_path'} and config['provider'] == 'linux-aesgcm':
            return LinuxKeyProtection(config['key_path'])
    raise ValueError('protected_storage_configuration')
