# ABOUTME: The error type for problems the user can act on, and the texts that both user interfaces show for errors.
# ABOUTME: REPORTED lists the exceptions that are problems with the device or the files, not bugs in this tool.
import sqlite3
import sys

# Only the exception is used. This module parses no XML.
# nosemgrep: python.lang.security.use-defused-xml.use-defused-xml
from xml.parsers.expat import ExpatError

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.x509 import InvalidVersion
from pymobiledevice3.exceptions import (
    ConnectionFailedError,
    ConnectionFailedToUsbmuxdError,
    ConnectionTerminatedError,
    PyMobileDevice3Exception,
)


class SupervisorError(Exception):
    """A problem described in words the user can act on."""


class UnreachableError(SupervisorError):
    """The device does not answer on the network, for example because it is locked and asleep."""


class MissingDataError(SupervisorError):
    """The backup does not have this kind of data."""


class DamagedFileError(SupervisorError):
    """The backup lists a file that cannot be read from it."""


# What the libraries raise for damaged files. The code that reads such a file turns them into a SupervisorError.
DAMAGED_PLIST = (ValueError, ExpatError, LookupError, OverflowError, AttributeError, TypeError, RecursionError)
DAMAGED_CERTIFICATE = (ValueError, InvalidVersion, UnsupportedAlgorithm)
REPORTED = (SupervisorError, PyMobileDevice3Exception, OSError, sqlite3.Error)
# What work on a device without a cable raises if the device falls asleep or leaves the network.
LOST = (UnreachableError, ConnectionTerminatedError, ConnectionFailedError, ConnectionError, TimeoutError)


def describe(error: BaseException) -> str:
    if isinstance(error, ConnectionFailedToUsbmuxdError):
        if sys.platform == "win32":
            return (
                "Cannot reach the service usbmuxd of Apple. "
                "Install the app Apple Devices from the Microsoft Store, open it and accept its license."
            )
        return "Cannot reach usbmuxd. It runs only while a device is attached. Connect one by USB, or install usbmuxd."
    if isinstance(error, sqlite3.Error):
        return f"A database in the backup is damaged or has an unknown format: {error}"
    return str(error) or type(error).__name__
