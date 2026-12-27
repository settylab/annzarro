"""The decoders of variable-length texts, bytes and lists: a chunk too short for its items is refused before it is decoded.

A sound chunk is decoded by numcodecs as always. Arrays of Python objects are not read.

numcodecs hands these out for zarr format 2 (zarr 2 and 3); zarr 3 keeps its own two for format 3.
"""
import numcodecs
import zarr
from numcodecs.compat import ensure_contiguous_ndarray

from .user_error import own


class _Looked:
    def decode(self, buf, out=None):
        data = ensure_contiguous_ndarray(buf).view("u1")
        if 4 * int.from_bytes(data[:4].tobytes(), "little") > max(data.size - 4, 0):
            raise ValueError("a chunk of texts or lists is shorter than its number of items needs")
        return super().decode(buf, out)


class VLenUTF8(_Looked, numcodecs.VLenUTF8):
    pass


class VLenBytes(_Looked, numcodecs.VLenBytes):
    pass


class VLenArray(_Looked, numcodecs.VLenArray):
    pass


class Pickle(numcodecs.Pickle):
    def decode(self, buf, out=None):
        raise own(ValueError("This array holds Python objects, which AnnZarro does not read. Whoever made the dataset can write the column anew "
                             "as text or numbers."))


for _codec in (VLenUTF8, VLenBytes, VLenArray, Pickle):
    numcodecs.register_codec(_codec)
_format_3 = getattr(zarr.codecs, "vlen_utf8", None)          # None with zarr 2
if _format_3 is not None:
    _format_3._vlen_utf8_codec, _format_3._vlen_bytes_codec = VLenUTF8(), VLenBytes()
