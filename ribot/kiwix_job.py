"""Limit a Kiwix child's committed memory and release it if its owner exits."""

import ctypes
import os
from contextlib import contextmanager
from ctypes import wintypes


class BasicLimits(ctypes.Structure):
    _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64),
                ("flags", wintypes.DWORD), ("min_working_set", ctypes.c_size_t),
                ("max_working_set", ctypes.c_size_t), ("active", wintypes.DWORD),
                ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD),
                ("scheduling", wintypes.DWORD)]


class ExtendedLimits(ctypes.Structure):
    _fields_ = [("basic", BasicLimits), ("io_counters", ctypes.c_uint64 * 6),
                ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
                ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]


@contextmanager
def bounded_job(child):
    if os.name != "nt":
        raise OSError("The bounded archive service requires Windows.")
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.CreateJobObjectW.restype = wintypes.HANDLE
    handle = api.CreateJobObjectW(None, None)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    job = wintypes.HANDLE(handle)
    try:
        limits = ExtendedLimits()
        limits.basic.flags = 0x100 | 0x2000  # PROCESS_MEMORY and KILL_ON_JOB_CLOSE
        limits.process_memory = 512 * 1024**2
        if not api.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            raise ctypes.WinError(ctypes.get_last_error())
        if not api.AssignProcessToJobObject(job, wintypes.HANDLE(int(child._handle))):
            raise ctypes.WinError(ctypes.get_last_error())
        yield
    finally:
        api.CloseHandle(job)

