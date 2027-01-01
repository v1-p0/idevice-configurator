# ABOUTME: Creates files on Windows that only their owner, the administrators and the system can use.
# ABOUTME: Windows ignores the mode of os.open. Python gives folders with the mode 0700 the same permissions.
import ctypes
import os
import sys
from pathlib import Path

if sys.platform == "win32":
    import msvcrt
    from ctypes import wintypes

    # Protected from the permissions of the folder. Full access for the system, the administrators and the owner.
    PERMISSIONS = "D:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;FA;;;OW)"
    REVISION = 1
    GENERIC_WRITE = 0x40000000
    CREATE_NEW = 1
    NORMAL = 0x80

    class SecurityAttributes(ctypes.Structure):
        _fields_ = (
            ("nLength", wintypes.DWORD),
            ("lpSecurityDescriptor", wintypes.LPVOID),
            ("bInheritHandle", wintypes.BOOL),
        )

    def create(path: Path) -> int:
        """A descriptor for writing to a new file. The permissions are there from the start."""
        security = ctypes.WinDLL("advapi32", use_last_error=True)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        convert = security.ConvertStringSecurityDescriptorToSecurityDescriptorW
        convert.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.LPVOID), wintypes.LPVOID)
        convert.restype = wintypes.BOOL
        kernel.LocalFree.argtypes = (wintypes.HLOCAL,)
        kernel.LocalFree.restype = wintypes.HLOCAL
        kernel.CreateFileW.argtypes = (
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.POINTER(SecurityAttributes),
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        )
        kernel.CreateFileW.restype = wintypes.HANDLE

        descriptor = wintypes.LPVOID()
        if not convert(PERMISSIONS, REVISION, ctypes.byref(descriptor), None):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            attributes = SecurityAttributes(ctypes.sizeof(SecurityAttributes), descriptor, False)
            handle = kernel.CreateFileW(str(path), GENERIC_WRITE, 0, ctypes.byref(attributes), CREATE_NEW, NORMAL, None)
            code = ctypes.get_last_error()
        finally:
            kernel.LocalFree(descriptor)
        if handle == wintypes.HANDLE(-1).value:
            raise OSError(None, ctypes.FormatError(code).strip(), str(path), code)
        return msvcrt.open_osfhandle(handle, os.O_WRONLY | os.O_BINARY)
