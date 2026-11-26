"""Windows host ProtectedStorage implementation using user-scoped DPAPI.
No key export/discovery, no ambient HTTP credentials, no plaintext fallback.
The deployment must still protect ledger access and declare retention/principal.
"""
import ctypes
import os
from ctypes import wintypes

class WindowsUserProtection:
    authenticated_encryption = True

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
