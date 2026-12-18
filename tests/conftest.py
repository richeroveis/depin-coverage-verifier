import atexit
import os
import tempfile
import pytest

import gltest.direct.loader as loader
import gltest.direct.vm as vmm
from gltest.direct.sdk_compat import import_address, import_calldata, sync_message_context

_temp_files = []


def _cleanup_temp_files():
    for p in _temp_files:
        try:
            if os.path.exists(p):
                os.unlink(p)
        except Exception:
            pass


atexit.register(_cleanup_temp_files)


def _patched_inject_message_to_fd0(vm):
    try:
        calldata = import_calldata()
        Address = import_address()
    except ImportError:
        return

    sender_addr = Address(vm.sender) if isinstance(vm.sender, bytes) else vm.sender
    contract_addr = Address(vm._contract_address) if isinstance(vm._contract_address, bytes) else vm._contract_address
    origin_addr = Address(vm.origin) if isinstance(vm.origin, bytes) else vm.origin

    message_data = {
        "contract_address": contract_addr,
        "sender_address": sender_addr,
        "origin_address": origin_addr,
        "stack": [],
        "value": vm._value,
        "datetime": vm._datetime,
        "is_init": False,
        "chain_id": vm._chain_id,
        "create2": vm.get_create2_raw(),
        "entry_kind": 0,
        "entry_data": b"",
        "entry_stage_data": None,
    }
    encoded = calldata.encode(message_data)

    fd, path = tempfile.mkstemp()
    _temp_files.append(path)
    try:
        os.write(fd, encoded)
        os.lseek(fd, 0, os.SEEK_SET)
        vm._original_stdin_fd = os.dup(0)
        os.dup2(fd, 0)
    finally:
        os.close(fd)
        try:
            os.unlink(path)
        except PermissionError:
            pass


loader._inject_message_to_fd0 = _patched_inject_message_to_fd0

_orig_refresh = vmm.VMContext._refresh_gl_message


def _patched_refresh_gl_message(self):
    _orig_refresh(self)
    sync_message_context(datetime=self._datetime)


vmm.VMContext._refresh_gl_message = _patched_refresh_gl_message


@pytest.fixture(autouse=True)
def _set_deterministic_baseline_clock(direct_vm):
    direct_vm.warp("2026-11-20T10:00:00Z")
