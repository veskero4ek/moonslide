import ctypes
import os
import uuid
from contextlib import contextmanager
from ctypes import wintypes as w


class GUID(ctypes.Structure):
    _fields_ = [("bytes", ctypes.c_ubyte * 16)]

    @classmethod
    def parse(cls, value):
        return cls.from_buffer_copy(uuid.UUID(value).bytes_le)


class FileStandardInfo(ctypes.Structure):
    _fields_ = [("allocation", ctypes.c_longlong), ("length", ctypes.c_longlong),
                ("links", w.DWORD), ("pending", ctypes.c_byte), ("directory", ctypes.c_byte)]


class FileBasicInfo(ctypes.Structure):
    _fields_ = [("created", ctypes.c_longlong), ("accessed", ctypes.c_longlong),
                ("written", ctypes.c_longlong), ("changed", ctypes.c_longlong), ("attributes", w.DWORD)]


class RecycleBinInfo(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("bytes", ctypes.c_longlong), ("items", ctypes.c_longlong)]


FILE_READ_ATTRIBUTES = 0x80
DELETE = 0x10000
SHARE_READ_WRITE = 3
SHARE_DELETE = 4
OPEN_REPARSE_POINT = 0x00200000
BACKUP_SEMANTICS = 0x02000000
INVALID_HANDLE = ctypes.c_void_p(-1).value
RECYCLE_ON_DELETE = 0x00080000
NO_COPY_HOOKS = 0x00800000
STOP_ON_ERROR = 0x00100000
NO_ERROR_UI = 0x0400
NO_CONNECTED_ITEMS = 0x2000
NO_RECURSION = 0x1000
FILES_ONLY = 0x0080
SILENT = 0x0004


def api(library, name, result, *parameters):
    function = getattr(ctypes.WinDLL(library, use_last_error=True), name)
    function.argtypes = parameters
    function.restype = result
    return function


def succeeded(result):
    if result < 0:
        raise OSError(f"Windows Shell error 0x{result & 0xFFFFFFFF:08X}")


def known_folder(folder_id):
    location = ctypes.c_void_p()
    get_folder = api("shell32", "SHGetKnownFolderPath", ctypes.c_long,
                     ctypes.POINTER(GUID), w.DWORD, w.HANDLE, ctypes.POINTER(ctypes.c_void_p))
    try:
        succeeded(get_folder(ctypes.byref(GUID.parse(folder_id)), 0, None, ctypes.byref(location)))
        return ctypes.wstring_at(location)
    finally:
        api("ole32", "CoTaskMemFree", None, ctypes.c_void_p)(location)


def windows_directory():
    buffer = ctypes.create_unicode_buffer(32768)
    length = api("kernel32", "GetWindowsDirectoryW", w.UINT, w.LPWSTR, w.UINT)(buffer, len(buffer))
    if not 0 < length < len(buffer):
        raise ctypes.WinError(ctypes.get_last_error())
    return buffer.value


def windows_path(path):
    return "\\\\?\\" + path


class GuardedFiles:
    def __init__(self):
        self.create = api("kernel32", "CreateFileW", w.HANDLE, w.LPCWSTR, w.DWORD,
                          w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE)
        self.close = api("kernel32", "CloseHandle", w.BOOL, w.HANDLE)
        self.info = api("kernel32", "GetFileInformationByHandleEx", w.BOOL,
                        w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD)
        self.set_info = api("kernel32", "SetFileInformationByHandle", w.BOOL,
                            w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD)
        self.final_path = api("kernel32", "GetFinalPathNameByHandleW", w.DWORD,
                              w.HANDLE, w.LPWSTR, w.DWORD, w.DWORD)

    @contextmanager
    def open(self, path, access, share, directory=False):
        flags = OPEN_REPARSE_POINT | (BACKUP_SEMANTICS if directory else 0)
        handle = self.create(windows_path(path), access, share, None, 3, flags, None)
        if handle == INVALID_HANDLE:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            yield handle
        finally:
            self.close(handle)

    def query(self, handle, kind, structure):
        data = structure()
        if not self.info(handle, kind, ctypes.byref(data), ctypes.sizeof(data)):
            raise ctypes.WinError(ctypes.get_last_error())
        return data

    def matches_path(self, handle, path):
        buffer = ctypes.create_unicode_buffer(32768)
        length = self.final_path(handle, buffer, len(buffer), 0)
        if not 0 < length < len(buffer):
            raise ctypes.WinError(ctypes.get_last_error())
        return os.path.normcase(buffer.value.rstrip("\\")) == os.path.normcase(windows_path(path).rstrip("\\"))

    def delete(self, handle):
        pending = ctypes.c_ubyte(1)
        if not self.set_info(handle, 4, ctypes.byref(pending), ctypes.sizeof(pending)):
            raise ctypes.WinError(ctypes.get_last_error())


def com_call(instance, index, return_type, types=(), values=()):
    vtable = ctypes.cast(instance, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    method = ctypes.WINFUNCTYPE(return_type, ctypes.c_void_p, *types)(vtable[index])
    return method(instance, *values)


class WindowsRecycler:
    """Use the Windows recycle-only operation, with errors returned to the caller."""

    def __enter__(self):
        self.uninitialize = api("ole32", "CoUninitialize", None)
        initialize = api("ole32", "CoInitializeEx", ctypes.c_long, ctypes.c_void_p, w.DWORD)
        succeeded(initialize(None, 0x2 | 0x4))
        return self

    def __exit__(self, *exc):
        self.uninitialize()

    def recycle(self, path, validate):
        operation = ctypes.c_void_p()
        item = ctypes.c_void_p()
        create = api("ole32", "CoCreateInstance", ctypes.c_long, ctypes.POINTER(GUID), ctypes.c_void_p,
                     w.DWORD, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))
        shell_item = api("shell32", "SHCreateItemFromParsingName", ctypes.c_long,
                         w.LPCWSTR, ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))
        clsid = GUID.parse("3ad05575-8857-4850-9277-11b85bdb8e09")
        file_operation = GUID.parse("947aab5f-0a5c-4c13-b4d6-4bf7836fc9f8")
        shell_item_id = GUID.parse("43826d1e-e718-42ee-bc55-a1e261c37bfe")
        try:
            succeeded(create(ctypes.byref(clsid), None, 1, ctypes.byref(file_operation), ctypes.byref(operation)))
            succeeded(shell_item(path, None, ctypes.byref(shell_item_id), ctypes.byref(item)))
            flags = (RECYCLE_ON_DELETE | NO_COPY_HOOKS | STOP_ON_ERROR | NO_ERROR_UI
                     | NO_CONNECTED_ITEMS | NO_RECURSION | FILES_ONLY | SILENT)
            succeeded(com_call(operation, 5, ctypes.c_long, (w.DWORD,), (flags,)))  # SetOperationFlags
            succeeded(com_call(operation, 18, ctypes.c_long, (ctypes.c_void_p, ctypes.c_void_p),
                               (item, None)))  # DeleteItem, queue only.
            validate()
            succeeded(com_call(operation, 21, ctypes.c_long))  # PerformOperations
            aborted = w.BOOL()
            succeeded(com_call(operation, 22, ctypes.c_long, (ctypes.POINTER(w.BOOL),), (ctypes.byref(aborted),)))
            if aborted.value:
                raise OSError("Windows skipped the file or cancelled recycling.")
        finally:
            if item.value:
                com_call(item, 2, w.ULONG)
            if operation.value:
                com_call(operation, 2, w.ULONG)


def query_bin():
    data = RecycleBinInfo()
    data.size = ctypes.sizeof(data)
    query = api("shell32", "SHQueryRecycleBinW", ctypes.c_long, w.LPCWSTR, ctypes.POINTER(RecycleBinInfo))
    succeeded(query(None, ctypes.byref(data)))
    return data.items, data.bytes


def empty_bin(owner):
    empty = api("shell32", "SHEmptyRecycleBinW", ctypes.c_long, w.HWND, w.LPCWSTR, w.DWORD)
    # Preserve Windows' own confirmation and progress/cancellation UI.
    succeeded(empty(owner, None, 4))
