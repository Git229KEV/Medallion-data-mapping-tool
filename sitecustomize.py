"""
Site customization patch for Python 3.10.0 standard library bug bpo-45385.
Fixes IndexError: tuple index out of range in dis._get_const_info when analyzing
packages compiled with newer bytecode / match-case patterns.
"""

import dis
import sys

if sys.version_info[:3] == (3, 10, 0):
    _orig_get_const_info = dis._get_const_info

    def _safe_get_const_info(const_index, const_list):
        argval = const_index
        if const_list is not None and 0 <= const_index < len(const_list):
            argval = const_list[const_index]
        return argval, repr(argval)

    dis._get_const_info = _safe_get_const_info
