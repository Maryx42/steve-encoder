from pathlib import Path
import json
import subprocess
from fractions import Fraction

USM_AUDIO_BUFFER_SIZE = 27860 # USM audio buffer size for 48 kHz stereo CRI ADX.
USM_TIMEBASE = 2997

USM_CHUNK_HEADER_SIZE = 32
USM_CHUNK_ALIGNMENT = 0x20
USM_DATA_OFFSET = 24
USM_HEADER_RATE = 30

USM_CHUNK_TYPE_MEDIA = 0
USM_CHUNK_TYPE_HEADER = 1
USM_CHUNK_TYPE_MARKER = 2
USM_CHUNK_TYPE_METADATA = 3

USM_SIGNATURE_CRID = b"CRID"
USM_SIGNATURE_VIDEO = b"@SFV"
USM_SIGNATURE_AUDIO = b"@SFA"

USM_STREAM_ID_VIDEO = int.from_bytes(
    USM_SIGNATURE_VIDEO,
    "big"
)

USM_STREAM_ID_AUDIO = int.from_bytes(
    USM_SIGNATURE_AUDIO,
    "big"
)

USM_MARKER_HEADER_END = "#HEADER END"
USM_MARKER_METADATA_END = "#METADATA END"
USM_MARKER_CONTENTS_END = "#CONTENTS END"

MEDIA_EVENT_VIDEO = "VIDEO"
MEDIA_EVENT_VIDEO_END = "VIDEO_END"
MEDIA_EVENT_AUDIO = "AUDIO"
MEDIA_EVENT_AUDIO_END = "AUDIO_END"

MEDIA_PRIORITY_VIDEO = 0
MEDIA_PRIORITY_VIDEO_END = 1
MEDIA_PRIORITY_AUDIO = 2
MEDIA_PRIORITY_AUDIO_END = 3

USM_CRID_CHUNK_SIZE = 2048

USM_ADX_HEADER_SIZE = 288
USM_ADX_TERMINATOR_SIZE = 18

UTF_TYPE_SIZES = {
    0x0: 1,
    0x1: 1,
    0x2: 2,
    0x3: 2,
    0x4: 4,
    0x5: 4,
    0x6: 8,
    0x7: 8,
    0x8: 4,
    0xA: 4,
    0xB: 8,
}

CRID_COLUMNS = [
    {"name": "fmtver",   "flags": 0x54},
    {"name": "filename", "flags": 0x5A},
    {"name": "filesize", "flags": 0x54},
    {"name": "datasize", "flags": 0x54},
    {"name": "stmid",    "flags": 0x54},
    {"name": "chno",     "flags": 0x52},
    {"name": "minchk",   "flags": 0x52},
    {"name": "minbuf",   "flags": 0x54},
    {"name": "avbps",    "flags": 0x54},
]


VIDEO_HDR_COLUMNS = [
    {"name": "width",            "flags": 0x54},
    {"name": "height",           "flags": 0x54},
    {"name": "mat_width",        "flags": 0x54},
    {"name": "mat_height",       "flags": 0x54},
    {"name": "disp_width",       "flags": 0x54},
    {"name": "disp_height",      "flags": 0x54},
    {"name": "scrn_width",       "flags": 0x54},
    {"name": "mpeg_dcprec",      "flags": 0x50},
    {"name": "mpeg_codec",       "flags": 0x50},
    {"name": "alpha_type",       "flags": 0x54},
    {"name": "total_frames",     "flags": 0x54},
    {"name": "framerate_n",      "flags": 0x54},
    {"name": "framerate_d",      "flags": 0x54},
    {"name": "metadata_count",   "flags": 0x54},
    {"name": "metadata_size",    "flags": 0x54},
    {"name": "ixsize",           "flags": 0x54},
    {"name": "pre_padding",      "flags": 0x54},
    {"name": "max_picture_size", "flags": 0x54},
    {"name": "color_space",      "flags": 0x54},
    {"name": "picture_type",     "flags": 0x54},
]


AUDIO_HDR_COLUMNS = [
    {"name": "audio_codec",    "flags": 0x50},
    {"name": "sampling_rate",  "flags": 0x54},
    {"name": "total_samples",  "flags": 0x54},
    {"name": "num_channels",   "flags": 0x50},
    {"name": "metadata_count", "flags": 0x54},
    {"name": "metadata_size",  "flags": 0x54},
    {"name": "ixsize",         "flags": 0x54},
]


VIDEO_SEEK_COLUMNS = [
    {"name": "ofs_byte",  "flags": 0x56},
    {"name": "ofs_frmid", "flags": 0x55},
    {"name": "num_skip",  "flags": 0x53},
    {"name": "resv",      "flags": 0x53},
]

# ------------------------------------------------------------
# Binary helpers
# ------------------------------------------------------------

def read_u16(data, offset):
    return int.from_bytes(data[offset:offset + 2], "big")


def read_u32(data, offset):
    return int.from_bytes(data[offset:offset + 4], "big")


def align_up(value, alignment):
    return (value + alignment - 1) // alignment * alignment

def pack_utf_value(value_type, value):
    type_info = {
        0x0: (1, False),  # uint8
        0x1: (1, True),   # int8
        0x2: (2, False),  # uint16
        0x3: (2, True),   # int16
        0x4: (4, False),  # uint32
        0x5: (4, True),   # int32
        0x6: (8, False),  # uint64
        0x7: (8, True),   # int64
    }

    if value_type not in type_info:
        raise RuntimeError(
            f"Unsupported UTF value type: 0x{value_type:X}"
        )

    size, signed = type_info[value_type]

    return int(value).to_bytes(
        size,
        "big",
        signed=signed
    )

def build_utf_table(table_name, columns, rows):
    # UTF tables used here only contain per-row columns.
    for column in columns:
        storage = column["flags"] & 0xF0

        if storage != 0x50:
            raise RuntimeError(
                f"Only per-row UTF columns are supported right now: "
                f"{column['name']}"
            )

    # --------------------------------------------------------
    # String table
    # --------------------------------------------------------

    strings = bytearray(b"<NULL>\x00")
    string_offsets = {None: 0}

    def add_string(value):
        if value in string_offsets:
            return string_offsets[value]

        offset = len(strings)
        strings.extend(value.encode("utf-8"))
        strings.append(0)

        string_offsets[value] = offset
        return offset

    table_name_offset = add_string(table_name)

    column_name_offsets = [
        add_string(column["name"])
        for column in columns
    ]

    # Add all string values contained in rows.
    for row in rows:
        for column in columns:
            value_type = column["flags"] & 0x0F

            if value_type == 0xA:
                add_string(row[column["name"]])

    # --------------------------------------------------------
    # Schema
    # --------------------------------------------------------

    schema = bytearray()
    row_length = 0

    for column, name_offset in zip(
        columns,
        column_name_offsets
    ):
        flags = column["flags"]
        value_type = flags & 0x0F

        schema.append(flags)
        schema.extend(name_offset.to_bytes(4, "big"))

        row_length += UTF_TYPE_SIZES[value_type]

    # --------------------------------------------------------
    # Row data
    # --------------------------------------------------------

    row_data = bytearray()

    for row in rows:
        for column in columns:
            value_type = column["flags"] & 0x0F
            value = row[column["name"]]

            if value_type == 0xA:
                row_data.extend(
                    string_offsets[value].to_bytes(4, "big")
                )
            else:
                row_data.extend(
                    pack_utf_value(value_type, value)
                )

    # --------------------------------------------------------
    # UTF offsets
    #
    # These are relative to byte 8, directly after:
    # @UTF + table_size
    # --------------------------------------------------------

    rows_offset = 24 + len(schema)
    strings_offset = rows_offset + len(row_data)

    table_size = align_up(
        strings_offset + len(strings),
        8
    )

    data_offset = table_size

    # --------------------------------------------------------
    # Header
    # --------------------------------------------------------

    result = bytearray(
        b"@UTF"
        + table_size.to_bytes(4, "big")
        + rows_offset.to_bytes(4, "big")
        + strings_offset.to_bytes(4, "big")
        + data_offset.to_bytes(4, "big")
        + table_name_offset.to_bytes(4, "big")
        + len(columns).to_bytes(2, "big")
        + row_length.to_bytes(2, "big")
        + len(rows).to_bytes(4, "big")
    )

    # --------------------------------------------------------
    # Body
    # --------------------------------------------------------

    result.extend(schema)
    result.extend(row_data)
    result.extend(strings)

    # @UTF is padded to an 8-byte boundary.
    expected_total_size = 8 + table_size

    if len(result) > expected_total_size:
        raise RuntimeError(
            "Generated UTF table exceeded calculated size."
        )

    result.extend(
        b"\x00" * (expected_total_size - len(result))
    )

    return bytes(result)

def build_metadata_prefix(
    final_usm_size,
    video_size,
    audio_size,
    video_avbps,
    audio_avbps,
    total_avbps,
    seek_offsets,
    seek_frame_ids,
    total_frames,
    total_samples,
    fps_num,
    fps_den,
    video_width,
    video_height,
    video_minbuf,
    video_ixsize,
    audio_ixsize,
    overall_minbuf
):
    # --------------------------------------------------------
    # VIDEO_SEEKINFO
    # --------------------------------------------------------

    if len(seek_offsets) != len(seek_frame_ids):
        raise RuntimeError(
            "Seek offsets/frame IDs do not match."
        )

    seek_rows = [
        {
            "ofs_byte": offset,
            "ofs_frmid": frame_id,
            "num_skip": 0,
            "resv": 0,
        }
        for offset, frame_id in zip(
            seek_offsets,
            seek_frame_ids
        )
    ]

    seek_utf = build_utf_table(
        "VIDEO_SEEKINFO",
        VIDEO_SEEK_COLUMNS,
        seek_rows
    )

    seek_chunk = build_usm_payload_chunk(
        USM_SIGNATURE_VIDEO,
        seek_utf,
        chunk_type=USM_CHUNK_TYPE_METADATA
    )

    # --------------------------------------------------------
    # VIDEO_HDRINFO
    # --------------------------------------------------------

    video_hdr_rows = [
        {
            "width": video_width,
            "height": video_height,
            "mat_width": video_width,
            "mat_height": video_height,
            "disp_width": video_width,
            "disp_height": video_height,
            "scrn_width": 0,
            "mpeg_dcprec": 11,
            "mpeg_codec": 1,
            "alpha_type": 0,
            "total_frames": total_frames,
            "framerate_n": (
                fps_num * 1000
                if fps_den == 1
                else fps_num
            ),
            "framerate_d": (
                1000
                if fps_den == 1
                else fps_den
            ),
            "metadata_count": 1,
            "metadata_size": len(seek_chunk),
            "ixsize": video_ixsize,
            "pre_padding": 0,
            "max_picture_size": 0,
            "color_space": 0,
            "picture_type": 0,
        }
    ]

    video_hdr_utf = build_utf_table(
        "VIDEO_HDRINFO",
        VIDEO_HDR_COLUMNS,
        video_hdr_rows
    )

    video_hdr_chunk = build_usm_payload_chunk(
        USM_SIGNATURE_VIDEO,
        video_hdr_utf,
        chunk_type=USM_CHUNK_TYPE_HEADER
    )

    # --------------------------------------------------------
    # AUDIO_HDRINFO
    # --------------------------------------------------------

    audio_hdr_rows = [
        {
            "audio_codec": 2,
            "sampling_rate": 48000,
            "total_samples": total_samples,
            "num_channels": 2,
            "metadata_count": 0,
            "metadata_size": 0,
            "ixsize": audio_ixsize,
        }
    ]

    audio_hdr_utf = build_utf_table(
        "AUDIO_HDRINFO",
        AUDIO_HDR_COLUMNS,
        audio_hdr_rows
    )

    audio_hdr_chunk = build_usm_payload_chunk(
        USM_SIGNATURE_AUDIO,
        audio_hdr_utf,
        chunk_type=USM_CHUNK_TYPE_HEADER
    )

    # --------------------------------------------------------
    # CRIUSF_DIR_STREAM
    # --------------------------------------------------------

    crid_rows = [
        {
            "fmtver": 0,
            "filename": "output.usm",
            "filesize": final_usm_size,
            "datasize": 0,
            "stmid": 0,
            "chno": 0xFFFF,
            "minchk": 1,
            "minbuf": overall_minbuf,
            "avbps": total_avbps,
        },
        {
            "fmtver": 0,
            "filename": "video.avi",
            "filesize": video_size,
            "datasize": 0,
            "stmid": USM_STREAM_ID_VIDEO,
            "chno": 0,
            "minchk": 3,
            "minbuf": video_minbuf,
            "avbps": video_avbps,
        },
        {
            "fmtver": 0,
            "filename": "audio.wav",
            "filesize": audio_size,
            "datasize": 0,
            "stmid": USM_STREAM_ID_AUDIO,
            "chno": 0,
            "minchk": 1,
            "minbuf": USM_AUDIO_BUFFER_SIZE,
            "avbps": audio_avbps,
        },
    ]

    crid_utf = build_utf_table(
        "CRIUSF_DIR_STREAM",
        CRID_COLUMNS,
        crid_rows
    )

    # CRID uses a fixed 2048-byte chunk.
    crid_chunk = build_usm_payload_chunk(
        USM_SIGNATURE_CRID,
        crid_utf,
        chunk_type=USM_CHUNK_TYPE_HEADER,
        target_total_size=USM_CRID_CHUNK_SIZE
    )

    # --------------------------------------------------------
    # Assemble metadata prefix
    # --------------------------------------------------------

    return (
        crid_chunk
        + video_hdr_chunk
        + audio_hdr_chunk
        + build_section_marker(
            USM_SIGNATURE_VIDEO,
            USM_MARKER_HEADER_END
        )
        + build_section_marker(
            USM_SIGNATURE_AUDIO,
            USM_MARKER_HEADER_END
        )
        + seek_chunk
        + build_section_marker(
            USM_SIGNATURE_VIDEO,
            USM_MARKER_METADATA_END
        )
    )

# ------------------------------------------------------------
# Parse outer USM chunks
# ------------------------------------------------------------

def parse_usm_chunks(data):
    chunks = []
    offset = 0

    while offset + 8 <= len(data):
        signature = data[offset:offset + 4]
        chunk_size = read_u32(data, offset + 4)
        total_size = chunk_size + 8

        if total_size <= 8:
            raise RuntimeError(
                f"Invalid chunk size at 0x{offset:X}"
            )

        if offset + total_size > len(data):
            raise RuntimeError(
                f"Chunk extends past EOF at 0x{offset:X}"
            )

        data_offset = data[offset + 9]
        padding_size = read_u16(data, offset + 10)
        chunk_type = read_u32(data, offset + 12)

        payload_start = offset + 8 + data_offset
        payload_end = offset + total_size - padding_size

        chunks.append(
            {
                "offset": offset,
                "signature": signature,
                "chunk_size": chunk_size,
                "total_size": total_size,
                "data_offset": data_offset,
                "padding_size": padding_size,
                "chunk_type": chunk_type,
                "payload_start": payload_start,
                "payload_end": payload_end,
                "payload_size": payload_end - payload_start,
            }
        )

        offset += total_size

    if offset != len(data):
        raise RuntimeError(
            "Parser did not end exactly at EOF."
        )

    return chunks


# ------------------------------------------------------------
# Read MPEG packets from FFprobe
# ------------------------------------------------------------

def get_video_packets(
    video_file,
    ffprobe_path
):
    result = subprocess.run(
        [
            str(ffprobe_path),
            "-v", "error",
            "-select_streams", "v:0",
            "-show_packets",
            "-show_entries", "packet=pos,size,flags",
            "-of", "json",
            str(video_file),
        ],
        capture_output=True,
        text=True,
        check=True,
        creationflags=subprocess.CREATE_NO_WINDOW
    )

    packet_data = json.loads(result.stdout)
    video_data = Path(video_file).read_bytes()

    packets = []
    keyframes = []

    for packet in packet_data["packets"]:
        pos = int(packet["pos"])
        size = int(packet["size"])

        packets.append(
            video_data[pos:pos + size]
        )

        keyframes.append(
            "K" in packet.get("flags", "")
        )

    return packets, keyframes

def get_mpeg_video_info(video_file):
    data = video_file.read_bytes()

    # MPEG-1 sequence header start code.
    sequence_start = data.find(
        b"\x00\x00\x01\xB3"
    )

    if sequence_start == -1:
        raise RuntimeError(
            "MPEG-1 sequence header not found."
        )

    header_start = sequence_start + 4

    if header_start + 8 > len(data):
        raise RuntimeError(
            "Incomplete MPEG-1 sequence header."
        )

    b0 = data[header_start]
    b1 = data[header_start + 1]
    b2 = data[header_start + 2]
    b3 = data[header_start + 3]

    # MPEG-1 stores width and height as 12-bit values.
    width = (b0 << 4) | (b1 >> 4)
    height = ((b1 & 0x0F) << 8) | b2

    # Low nibble contains the MPEG frame-rate code.
    frame_rate_code = b3 & 0x0F

    frame_rates = {
        1: Fraction(24000, 1001),
        2: Fraction(24, 1),
        3: Fraction(25, 1),
        4: Fraction(30000, 1001),
        5: Fraction(30, 1),
        6: Fraction(50, 1),
        7: Fraction(60000, 1001),
        8: Fraction(60, 1),
    }

    if frame_rate_code not in frame_rates:
        raise RuntimeError(
            f"Unsupported MPEG-1 frame-rate code: "
            f"{frame_rate_code}"
        )

    return {
        "width": width,
        "height": height,
        "frame_rate": frame_rates[
            frame_rate_code
        ],
    }

# ------------------------------------------------------------
# Build one variable-size USM media chunk
# ------------------------------------------------------------

def build_media_chunk(
    signature,
    payload,
    timestamp,
    rate_field
):
    if signature not in (USM_SIGNATURE_VIDEO, USM_SIGNATURE_AUDIO):
        raise RuntimeError(
            f"Invalid media signature: {signature!r}"
        )

    # Complete media chunks are aligned to 0x20 bytes.
    padding_size = (
        -len(payload)
    ) % USM_CHUNK_ALIGNMENT

    total_size = (
        USM_CHUNK_HEADER_SIZE
        + len(payload)
        + padding_size
    )
    chunk_size = total_size - 8

    header = bytearray(USM_CHUNK_HEADER_SIZE)

    header[0:4] = signature
    header[4:8] = chunk_size.to_bytes(4, "big")

    # Payload begins 24 bytes after the 8-byte outer header.
    header[8] = 0
    header[9] = USM_DATA_OFFSET

    header[10:12] = padding_size.to_bytes(2, "big")

    # Media/content chunk.
    header[12:16] = USM_CHUNK_TYPE_MEDIA.to_bytes(4, "big")

    # Timing.
    header[16:20] = timestamp.to_bytes(4, "big")
    header[20:24] = rate_field.to_bytes(4, "big")

    # Bytes 24-31 remain zero.

    return (
        bytes(header)
        + payload
        + b"\x00" * padding_size
    )

def calculate_overall_minbuf(
    media_chunks,
    usm_video_rate
):
    """
    Calculate the CRID overall minbuf.

    The value is the largest total size of complete media
    chunks occurring within a two-video-frame timestamp window.

    media_chunks:
        [(timestamp, signature, total_chunk_size), ...]

    usm_video_rate:
        2500 for 25 FPS
        3000 for 30 FPS
        6000 for 60 FPS
        etc.
    """

    window_size = 600000 // usm_video_rate

    max_buffer = 0
    current_buffer = 0
    left = 0

    for timestamp, _, chunk_size in media_chunks:
        current_buffer += chunk_size

        while timestamp - media_chunks[left][0] > window_size:
            current_buffer -= media_chunks[left][2]
            left += 1

        max_buffer = max(
            max_buffer,
            current_buffer
        )

    return max_buffer

def build_section_marker(signature, marker_text):
    if signature not in (USM_SIGNATURE_VIDEO, USM_SIGNATURE_AUDIO):
        raise RuntimeError(
            f"Invalid marker signature: {signature!r}"
        )

    # Marker payload:
    # 16-byte padded label
    # 15 '=' characters
    # null terminator
    label = marker_text.encode("ascii")

    if len(label) > 16:
        raise RuntimeError(
            "Marker label is too long."
        )

    payload = (
        label.ljust(16, b" ")
        + b"==============="
        + b"\x00"
    )

    if len(payload) != 32:
        raise RuntimeError(
            "Marker payload must be 32 bytes."
        )

    header = bytearray(USM_CHUNK_HEADER_SIZE)

    header[0:4] = signature

    # Complete chunk is 64 bytes.
    # USM chunk size excludes the first 8 bytes.
    header[4:8] = (56).to_bytes(4, "big")

    # Payload begins 24 bytes after the outer 8-byte header.
    header[9] = USM_DATA_OFFSET

    # Section-marker chunk type.
    header[12:16] = USM_CHUNK_TYPE_MARKER.to_bytes(4, "big")

    # Section-marker rate field.
    header[20:24] = USM_HEADER_RATE.to_bytes(4, "big")

    return bytes(header) + payload

def build_usm_payload_chunk(
    signature,
    payload,
    chunk_type,
    target_total_size=None
):
    if len(signature) != 4:
        raise RuntimeError(
            "USM signature must be 4 bytes."
        )

    if target_total_size is None:
        padding_size = (
            -len(payload)
        ) % USM_CHUNK_ALIGNMENT

        total_size = (
            USM_CHUNK_HEADER_SIZE
            + len(payload)
            + padding_size
        )
    else:
        total_size = target_total_size
        padding_size = (
            total_size
            - USM_CHUNK_HEADER_SIZE
            - len(payload)
        )

        if padding_size < 0:
            raise RuntimeError(
                "Payload does not fit target chunk size."
            )

    chunk_size = total_size - 8

    header = bytearray(USM_CHUNK_HEADER_SIZE)

    header[0:4] = signature
    header[4:8] = chunk_size.to_bytes(4, "big")

    # Payload begins 24 bytes after the outer 8-byte header.
    header[9] = USM_DATA_OFFSET

    header[10:12] = padding_size.to_bytes(2, "big")
    header[12:16] = chunk_type.to_bytes(4, "big")

    # Header/metadata chunks use a rate field of 30.
    header[20:24] = USM_HEADER_RATE.to_bytes(4, "big")

    return (
        bytes(header)
        + payload
        + b"\x00" * padding_size
    )

# ------------------------------------------------------------
# Parse ADX layout
# ------------------------------------------------------------

def parse_adx_layout(data, label):
    if len(data) < 16:
        raise RuntimeError(
            f"{label}: ADX file is too small."
        )

    if data[0:2] != b"\x80\x00":
        raise RuntimeError(
            f"{label}: invalid ADX signature."
        )

    # ADX stores data_start - 4 at bytes 2-3.
    data_start = int.from_bytes(
        data[2:4],
        "big"
    ) + 4

    encoding = data[4]
    block_size = data[5]
    sample_bits = data[6]
    channels = data[7]

    sample_rate = int.from_bytes(
        data[8:12],
        "big"
    )

    total_samples = int.from_bytes(
        data[12:16],
        "big"
    )

    if sample_bits == 0:
        raise RuntimeError(
            f"{label}: invalid ADX sample bit depth."
        )

    samples_per_block = (
        (block_size - 2) * 8
        // sample_bits
    )

    block_count = (
        total_samples
        + samples_per_block
        - 1
    ) // samples_per_block

    sample_data_size = (
        block_count
        * block_size
        * channels
    )

    data_end = data_start + sample_data_size

    if data_end > len(data):
        raise RuntimeError(
            f"{label}: calculated ADX data "
            f"extends past EOF."
        )

    return {
        "data_start": data_start,
        "data_end": data_end,
        "encoding": encoding,
        "block_size": block_size,
        "sample_bits": sample_bits,
        "channels": channels,
        "sample_rate": sample_rate,
        "total_samples": total_samples,
        "samples_per_block": samples_per_block,
        "block_count": block_count,
        "sample_data_size": sample_data_size,
        "tail_size": len(data) - data_end,
    }

# ------------------------------------------------------------
# Convert FFmpeg ADX wrapper to ADX
# ------------------------------------------------------------

def make_usm_adx(ffmpeg_adx):
    info = parse_adx_layout(
        ffmpeg_adx,
        "FFmpeg ADX"
    )

    usm_adx_data_start = USM_ADX_HEADER_SIZE
    header = bytearray(usm_adx_data_start)

    # ADX signature.
    header[0:2] = (0x8000).to_bytes(2, "big")

    # ADX stores data_start - 4 at bytes 2-3.
    header[2:4] = (
        usm_adx_data_start - 4
    ).to_bytes(2, "big")

    # ADX stream parameters.
    header[4] = info["encoding"]
    header[5] = info["block_size"]
    header[6] = info["sample_bits"]
    header[7] = info["channels"]

    header[8:12] = info["sample_rate"].to_bytes(
        4,
        "big"
    )

    header[12:16] = info["total_samples"].to_bytes(
        4,
        "big"
    )

    # High-pass frequency.
    header[16:18] = (500).to_bytes(2, "big")

    # ADX version and flags.
    header[18] = 4
    header[19] = 0

    # "(c)CRI" directly precedes the compressed ADX data.
    copyright_marker = b"(c)CRI"

    marker_offset = (
        usm_adx_data_start
        - len(copyright_marker)
    )

    header[
        marker_offset:
        usm_adx_data_start
    ] = copyright_marker

    sample_data = ffmpeg_adx[
        info["data_start"]:
        info["data_end"]
    ]

    # Preserve FFmpeg's ADX terminator.
    tail = ffmpeg_adx[
        info["data_end"]:
    ]

    return (
        bytes(header)
        + sample_data
        + tail
    )

def split_usm_adx(audio_data):
    info = parse_adx_layout(
        audio_data,
        "Generated ADX"
    )

    header = audio_data[:info["data_start"]]

    compressed_data = audio_data[
        info["data_start"]:
        info["data_end"]
    ]

    tail = audio_data[info["data_end"]:]

    if len(header) != USM_ADX_HEADER_SIZE:
        raise RuntimeError(
            f"Expected {USM_ADX_HEADER_SIZE}-byte ADX header, "
            f"got {len(header)}."
        )

    if len(tail) != USM_ADX_TERMINATOR_SIZE:
        raise RuntimeError(
            f"Expected {USM_ADX_TERMINATOR_SIZE}-byte ADX terminator, "
            f"got {len(tail)}."
        )

    packets = [
        {
            "stream_index": 0,
            "timestamp": 0,
            "payload": header,
        }
    ]

    position = 0
    packet_number = 1

    while position < len(compressed_data):
        target_size = (
            1836
            if packet_number % 20 == 0
            else 1800
        )

        payload = compressed_data[
            position:
            position + target_size
        ]

        if not payload:
            break

        packets.append(
            {
                "stream_index": packet_number,
                "timestamp": (
                    packet_number - 1
                ) * 100,
                "payload": payload,
            }
        )

        position += len(payload)
        packet_number += 1

    data_packet_count = packet_number - 1

    packets.append(
        {
            "stream_index": data_packet_count + 1,
            "timestamp": data_packet_count * 100,
            "payload": tail,
        }
    )

    return packets

def mux_usm(
    video_path,
    audio_path,
    output_path,
    ffprobe_path
):
    video_path = Path(video_path)
    audio_path = Path(audio_path)
    output_path = Path(output_path)
    ffprobe_path = Path(ffprobe_path)

    video_data = video_path.read_bytes()
    audio_data = audio_path.read_bytes()

    video_packets, video_keyframes = get_video_packets(
        video_path,
        ffprobe_path
    )

    video_info = get_mpeg_video_info(video_path)

    frame_rate = video_info["frame_rate"]
    fps_num = frame_rate.numerator
    fps_den = frame_rate.denominator

    video_width = video_info["width"]
    video_height = video_info["height"]

    audio_data = make_usm_adx(audio_data)
    audio_packets = split_usm_adx(audio_data)

    # --------------------------------------------------------
    # Media metadata
    # --------------------------------------------------------

    total_frames = len(video_packets)
    video_duration = total_frames * fps_den / fps_num

    adx_info = parse_adx_layout(
        audio_data,
        "Generated ADX"
    )

    total_samples = adx_info["total_samples"]
    sample_rate = adx_info["sample_rate"]
    audio_duration = total_samples / sample_rate

    video_avbps = int(
        len(video_data) * 8 / video_duration
    )

    audio_avbps = int(
        len(audio_data) * 8 / audio_duration
    )

    total_avbps = video_avbps + audio_avbps

    video_minbuf = max(
        len(packet)
        for packet in video_packets
    )

    video_ixsize = max(
        USM_CHUNK_HEADER_SIZE
        + len(packet)
        + (-len(packet)) % USM_CHUNK_ALIGNMENT
        for packet in video_packets
    )

    # --------------------------------------------------------
    # Placeholder metadata
    # --------------------------------------------------------

    keyframe_frame_ids = [
        frame_id
        for frame_id, is_keyframe
        in enumerate(video_keyframes)
        if is_keyframe
    ]

    placeholder_seek_offsets = [
        0
        for _ in keyframe_frame_ids
    ]

    metadata_prefix = build_metadata_prefix(
        final_usm_size=0,
        video_size=len(video_data),
        audio_size=len(audio_data),
        video_avbps=video_avbps,
        audio_avbps=audio_avbps,
        total_avbps=total_avbps,
        seek_offsets=placeholder_seek_offsets,
        seek_frame_ids=keyframe_frame_ids,
        total_frames=total_frames,
        total_samples=total_samples,
        fps_num=fps_num,
        fps_den=fps_den,
        video_width=video_width,
        video_height=video_height,
        video_minbuf=video_minbuf,
        video_ixsize=video_ixsize,
        audio_ixsize=USM_AUDIO_BUFFER_SIZE,
        overall_minbuf=0,
    )

    output = bytearray(metadata_prefix)

    nominal_fps = (
        fps_num + fps_den // 2
    ) // fps_den

    usm_video_rate = nominal_fps * 100

    # --------------------------------------------------------
    # Build media schedule
    # --------------------------------------------------------

    media_chunk_info = []
    media_events = []

    # Video packets.
    for stream_index, payload in enumerate(video_packets):
        timestamp = (
            stream_index * USM_TIMEBASE * fps_den
        ) // fps_num

        media_events.append(
            {
                "timestamp": timestamp,
                "priority": MEDIA_PRIORITY_VIDEO,
                "stream_index": stream_index,
                "type": MEDIA_EVENT_VIDEO,
                "payload": payload,
            }
        )

    last_video_timestamp = (
        (len(video_packets) - 1)
        * USM_TIMEBASE
        * fps_den
    ) // fps_num

    # Video end marker follows the final video packet.
    media_events.append(
        {
            "timestamp": last_video_timestamp,
            "priority": MEDIA_PRIORITY_VIDEO_END,
            "stream_index": 0,
            "type": MEDIA_EVENT_VIDEO_END,
            "payload": None,
        }
    )

    # Audio packets.
    for packet in audio_packets:
        media_events.append(
            {
                "timestamp": packet["timestamp"],
                "priority": MEDIA_PRIORITY_AUDIO,
                "stream_index": packet["stream_index"],
                "type": MEDIA_EVENT_AUDIO,
                "payload": packet["payload"],
            }
        )

    last_audio_timestamp = audio_packets[-1]["timestamp"]

    # Audio end marker follows the final ADX terminator.
    media_events.append(
        {
            "timestamp": last_audio_timestamp,
            "priority": MEDIA_PRIORITY_AUDIO_END,
            "stream_index": 0,
            "type": MEDIA_EVENT_AUDIO_END,
            "payload": None,
        }
    )

    media_events.sort(
        key=lambda event: (
            event["timestamp"],
            event["priority"],
            event["stream_index"],
        )
    )

    # --------------------------------------------------------
    # Write media
    # --------------------------------------------------------

    seek_offsets = []
    trailing_video_chunk_sizes = []

    for event in media_events:
        event_type = event["type"]

        if event_type == MEDIA_EVENT_VIDEO:
            stream_index = event["stream_index"]

            if video_keyframes[stream_index]:
                seek_offsets.append(len(output))

            chunk = build_media_chunk(
                USM_SIGNATURE_VIDEO,
                event["payload"],
                event["timestamp"],
                usm_video_rate
            )

            if event["timestamp"] > last_audio_timestamp:
                trailing_video_chunk_sizes.append(
                    len(chunk)
                )

            media_chunk_info.append(
                (
                    event["timestamp"],
                    USM_SIGNATURE_VIDEO,
                    len(chunk)
                )
            )

            output.extend(chunk)

        elif event_type == MEDIA_EVENT_VIDEO_END:
            output.extend(
                build_section_marker(
                    USM_SIGNATURE_VIDEO,
                    USM_MARKER_CONTENTS_END
                )
            )

        elif event_type == MEDIA_EVENT_AUDIO:
            chunk = build_media_chunk(
                USM_SIGNATURE_AUDIO,
                event["payload"],
                event["timestamp"],
                USM_TIMEBASE
            )

            media_chunk_info.append(
                (
                    event["timestamp"],
                    USM_SIGNATURE_AUDIO,
                    len(chunk)
                )
            )

            output.extend(chunk)

        elif event_type == MEDIA_EVENT_AUDIO_END:
            output.extend(
                build_section_marker(
                    USM_SIGNATURE_AUDIO,
                    USM_MARKER_CONTENTS_END
                )
            )

        else:
            raise RuntimeError(
                f"Unknown media event: {event_type}"
            )

    # --------------------------------------------------------
    # Final buffer values
    # --------------------------------------------------------

    audio_ixsize = max(
        USM_AUDIO_BUFFER_SIZE,
        max(
            trailing_video_chunk_sizes,
            default=0
        )
    )

    overall_minbuf = calculate_overall_minbuf(
        media_chunk_info,
        usm_video_rate
    )

    # --------------------------------------------------------
    # Rebuild metadata with final values
    # --------------------------------------------------------

    final_usm_size = len(output)

    final_metadata_prefix = build_metadata_prefix(
        final_usm_size=final_usm_size,
        video_size=len(video_data),
        audio_size=len(audio_data),
        video_avbps=video_avbps,
        audio_avbps=audio_avbps,
        total_avbps=total_avbps,
        seek_offsets=seek_offsets,
        seek_frame_ids=keyframe_frame_ids,
        total_frames=total_frames,
        total_samples=total_samples,
        fps_num=fps_num,
        fps_den=fps_den,
        video_width=video_width,
        video_height=video_height,
        video_minbuf=video_minbuf,
        video_ixsize=video_ixsize,
        audio_ixsize=audio_ixsize,
        overall_minbuf=overall_minbuf,
    )

    if len(final_metadata_prefix) != len(metadata_prefix):
        raise RuntimeError(
            "Metadata prefix changed size "
            "after inserting seek offsets."
        )

    output[:len(final_metadata_prefix)] = final_metadata_prefix
    
    # --------------------------------------------------------
    # Write and validate output
    # --------------------------------------------------------

    output_path.write_bytes(output)

    parse_usm_chunks(output)

    return output_path

# hi there