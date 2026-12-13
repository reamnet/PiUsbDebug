"""Minimal libusb host operations for an attached receiver."""

import ctypes as c

TIMEOUT = -7
PIPE = -9


class USBError(Exception):
    def __init__(self, operation, code):
        self.code = code
        super().__init__(f"{operation} failed (libusb {code}).")


def checked(operation, result):
    if result < 0:
        raise USBError(operation, result)
    return result


def usb_library():
    lib = c.CDLL("libusb-1.0.so.0")
    ptr, integer, byte, word = c.c_void_p, c.c_int, c.c_ubyte, c.c_uint16
    devlist = c.POINTER(ptr)
    signatures = (
        ("init", integer, c.POINTER(ptr)),
        ("exit", None, ptr),
        ("get_device_list", c.c_ssize_t, ptr, c.POINTER(devlist)),
        ("free_device_list", None, devlist, integer),
        ("get_bus_number", byte, ptr),
        ("get_device_address", byte, ptr),
        ("open", integer, ptr, c.POINTER(ptr)),
        ("close", None, ptr),
        ("set_auto_detach_kernel_driver", integer, ptr, integer),
        ("claim_interface", integer, ptr, integer),
        ("release_interface", integer, ptr, integer),
        ("control_transfer", integer, ptr, byte, byte, word, word, ptr, word, c.c_uint),
        ("interrupt_transfer", integer, ptr, byte, ptr, integer, c.POINTER(integer), c.c_uint),
    )
    for name, result, *arguments in signatures:
        function = getattr(lib, f"libusb_{name}")
        function.restype = result
        function.argtypes = arguments
    return lib


class ReceiverUSB:
    def __init__(self, bus, address):
        self.lib = usb_library()
        self.context = c.c_void_p()
        self.handle = c.c_void_p()
        self.claimed = []
        devices = c.POINTER(c.c_void_p)()
        checked("Initialize USB host access", self.lib.libusb_init(c.byref(self.context)))
        try:
            count = checked("List USB devices", self.lib.libusb_get_device_list(self.context, c.byref(devices)))
            try:
                for i in range(count):
                    device = devices[i]
                    if self.lib.libusb_get_bus_number(device) == bus and self.lib.libusb_get_device_address(device) == address:
                        checked("Open the selected physical receiver", self.lib.libusb_open(device, c.byref(self.handle)))
                        break
                else:
                    raise ValueError("The selected receiver disappeared. Reconnect it before retrying.")
            finally:
                self.lib.libusb_free_device_list(devices, 1)
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def claim(self, interfaces):
        checked("Enable kernel driver reattachment", self.lib.libusb_set_auto_detach_kernel_driver(self.handle, 1))
        for interface in interfaces:
            checked(f"Claim receiver interface {interface}", self.lib.libusb_claim_interface(self.handle, interface))
            self.claimed.append(interface)

    def close(self):
        if self.handle:
            for interface in reversed(self.claimed):
                result = self.lib.libusb_release_interface(self.handle, interface)
                if result < 0 and result != -4:  # Physical removal already detached it.
                    print(f"Release of receiver interface {interface} returned libusb {result}.", flush=True)
            self.lib.libusb_close(self.handle)
            self.handle = None
        self.lib.libusb_exit(self.context)

    def control(self, request_type, request, value, index, data):
        incoming = bool(request_type & 0x80)
        buffer = (c.create_string_buffer(data) if incoming or data
                  else c.create_string_buffer(0))
        length = data if incoming else len(data)
        result = checked("Receiver USB control transfer", self.lib.libusb_control_transfer(
            self.handle, request_type, request, value, index, buffer, length, 500,
        ))
        if incoming:
            return buffer.raw[:result]
        if result != length:
            raise ValueError("The receiver accepted only part of the USB control payload.")
        return b""

    def interrupt_in(self, endpoint, packet_size, timeout_ms=100):
        buffer = c.create_string_buffer(packet_size)
        length = c.c_int()
        result = self.lib.libusb_interrupt_transfer(
            self.handle, endpoint, buffer, packet_size, c.byref(length), timeout_ms,
        )
        if result == TIMEOUT:
            return buffer.raw[:length.value] if length.value else None
        checked(f"Read receiver endpoint {endpoint:02x}", result)
        return buffer.raw[:length.value]
