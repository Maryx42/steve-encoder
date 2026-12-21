# How `mux_usm.py` builds a USM

Steve Encoder uses FFmpeg to **encode** the picture and sound. The Python muxer
then **packages** those compressed bytes into one USM. The muxer decides where
every packet goes, when it belongs on the timeline, and how the player finds it.
It preserves the MPEG packet bytes and the compressed ADX samples while changing
the ADX header and the outer container.

This guide describes the writer in [`mux_usm.py`](../mux_usm.py) and its
Alien: Isolation compatibility profile. For an independent reader of the format,
see [FFmpeg’s USM demuxer](https://ffmpeg.org/doxygen/8.0/usmdec_8c_source.html).

## The contract with the app

| Argument | Expected input |
| --- | --- |
| `video_path` | A raw MPEG-1 video stream (`.m1v`). Steve Encoder uses closed GOPs, a GOP size of 15, and up to two B-frames. |
| `audio_path` | An FFmpeg-produced ADX file. The app encodes 48 kHz stereo, including when the chosen audio is silence. |
| `output_path` | Destination for the assembled `.usm`. Use a new path for experiments because the writer overwrites an existing file there. |
| `ffprobe_path` | The FFprobe executable. It supplies packet byte positions, sizes, and keyframe flags for the raw video. |

The GUI prepares the streams, then calls the muxer on `USMWorker`. The worker
writes into the app's temporary folder. The GUI handles the final copy and any
game backup or restore. Cancellation during muxing lets the worker finish and
discards the result. The muxer itself is a regular Python function that returns
the output `Path` and raises on errors. Its FFprobe invocation currently uses a
Windows-specific flag to hide the subprocess window.

## A map of the output file

```text
CRID  type 1  CRIUSF_DIR_STREAM    Directory for the file, video and audio
@SFV  type 1  VIDEO_HDRINFO       Dimensions, rate, packet count, seek table size
@SFA  type 1  AUDIO_HDRINFO       ADX codec, sample rate, sample count, channels
@SFV  type 2  #HEADER END
@SFA  type 2  #HEADER END
@SFV  type 3  VIDEO_SEEKINFO      Keyframe positions in the finished USM
@SFV  type 2  #METADATA END
             ┌──────── media sorted by timestamp ────────┐
@SFV  type 0  MPEG-1 packet
@SFA  type 0  ADX header, compressed data, or terminator
             ...
@SFV/@SFA     #CONTENTS END for each stream at its own end
```

Every outer chunk has a 32-byte header. Integer fields are big-endian. The
following offsets are relative to the start of the chunk.

| Offset | Bytes | Meaning |
| --- | ---: | --- |
| `0x00` | 4 | Signature: `CRID`, `@SFV`, or `@SFA` |
| `0x04` | 4 | Stored chunk size, excluding the first eight bytes |
| `0x08` | 1 | Zero in this writer |
| `0x09` | 1 | Payload offset of 24, measured after the first eight bytes |
| `0x0A` | 2 | Zero padding after the payload |
| `0x0C` | 4 | Chunk type: media `0`, header `1`, marker `2`, metadata `3` |
| `0x10` | 4 | Timestamp for media chunks |
| `0x14` | 4 | Rate field, whose value depends on the chunk kind |
| `0x18` | 8 | Zero in this writer |

For a chunk beginning at `P`, the payload begins at `P + 8 + 24` and ends before
`P + 8 + stored_size - padding`. Media and normal metadata chunks are aligned
to 32 bytes. A 1,000-byte payload needs 24 bytes of padding, making the full
chunk 1,056 bytes and the stored size 1,048. The directory is fixed at 2,048
bytes. Section markers are 64 bytes each, with a padded text label, 15 `=`
characters and a null terminator in their payload.

## 1. Find the video packets and timing

`get_video_packets()` asks FFprobe for `pos,size,flags`. Each position and size
pair slices bytes out of the original MPEG file. A `K` flag identifies a seek
candidate. The writer keeps FFprobe's packet order, which matters with B-frames.
The `total_frames` field is the packet count in this workflow. The function does
not decode frames or use source PTS to reorder packets.

`get_mpeg_video_info()` finds the MPEG sequence start code `00 00 01 B3`. It
extracts the 12-bit width and height and maps the frame-rate code to an exact
`Fraction`, such as `30000/1001`. These values describe the encoded `.m1v` and
can differ from the original video selected in the GUI.

For packet index `i`, the writer generates a timestamp in its `2997`-tick
scheduling clock:

```text
video_timestamp = floor(i × 2997 × fps_den / fps_num)
```

At 30 fps the first ticks are `0, 99, 199, 299`. The multiplication happens
before integer division. Repeatedly adding `99` instead would accumulate error.
The video chunk's **rate field** is a separate value, rounded nominal fps times
100. Both `30/1` and `30000/1001` therefore use `3000` in that field while keeping
their exact ratios in `VIDEO_HDRINFO` (`30000/1000` and `30000/1001`). Audio media
chunks use `2997` in their rate field and header/metadata/marker chunks use `30`.
Treat these as distinct fields when comparing files.

## 2. Rewrap ADX and packetize the sound

`parse_adx_layout()` reads the signature, compressed data offset, block size,
sample bits, channel count, sample rate and total samples. The first two bytes
of each channel block are overhead. With the expected 18-byte blocks and 4-bit
samples, each block holds `(18 - 2) × 8 / 4 = 32` samples. In stereo, a block
group spans 36 bytes and advances audio by 32 samples per channel. The parser
rounds the sample count up to a whole block group to locate the data end.

`make_usm_adx()` constructs a 288-byte ADX header. It copies stream parameters,
sets the high-pass frequency to 500 Hz and the version to 4, and places `(c)CRI`
immediately before the compressed data. It copies the compressed samples and
FFmpeg's 18-byte terminator through. `split_usm_adx()` checks those header and
terminator lengths, then emits:

- One header packet at tick `0`.
- Data packets at ticks `0, 100, 200, …`. The usual payload is 1,800 bytes. Every
  twentieth packet targets 1,836 bytes. The final packet can be shorter.
- The preserved terminator at the tick immediately following the last data
  packet, then an audio `#CONTENTS END` marker at that same tick.

The packet-size pattern makes sense in samples. At 48 kHz, a 100-tick interval
represents about `48000 × 100 / 2997 = 1601.602` samples per channel. A 1,800-byte
packet holds 50 stereo block groups, or 1,600 samples. The 1,836-byte packet adds
one block group every 20 packets. Across a full cycle that averages 1,601.6
samples per packet, keeping the byte schedule close to the clock without
splitting ADX blocks.

## 3. Interleave the streams and fill in metadata

`mux_usm()` first writes a placeholder metadata prefix with the right number of
seek rows. It then sorts events by timestamp, priority and stream index. At a
shared tick it writes video, video end if due, audio, then audio end if due. At
tick zero the first video packet precedes the ADX header and first ADX data
packet. Within audio, the header has the lower stream index so it comes first.

Just before emitting a keyframe's video chunk, the current output length is
recorded as `ofs_byte`. This is an absolute offset to the chunk signature in the
finished USM. `ofs_frmid` is the zero-based video packet index, so it stays
independent of intervening audio chunks. Once all chunks are assembled, the
writer knows the actual output size, seek offsets and buffer estimates.

The metadata uses `@UTF` tables. Each table has a header, a column schema,
fixed-width rows and a deduplicated string pool. Column flags specify storage
and data type. This writer implements per-row storage with integers and string
references. Table section offsets are relative to byte eight of the table.
String references inside rows and the schema are relative to the string pool.
The table payload is padded to an eight-byte boundary. Fixed-width fields let
the final numbers replace placeholder values without changing the prefix length.
The writer checks this before replacing the prefix. Otherwise every recorded
media offset could shift.

### What the size fields measure

| Field | How this writer calculates it |
| --- | --- |
| `avbps` | Integer average bits per second from stream bytes and duration. The directory total sums both streams. |
| Video `minbuf` | Largest raw MPEG packet payload. |
| Video `ixsize` | Largest full video chunk, including header and alignment padding. |
| Audio `minbuf` | Fixed at `27860` for this profile. |
| Audio `ixsize` | The larger of `27860` and the largest video chunk timestamped strictly after the ADX terminator. |
| Overall `minbuf` | Largest sum of complete media chunks in a sliding, approximately two-video-frame window. The code uses `600000 // video_rate_field` ticks, or `200` at nominal 30 fps. The window includes both endpoints and excludes section markers. |

The chunk layout, marker order, fixed constants and buffer formulas are choices
in this compatibility profile. Treat changes to them as format changes to test
against a known working USM and the game.

## 4. Inspect or troubleshoot a file

From the project root, use a generated USM in a scratch location. Replace the
example input paths with a pair of already encoded elementary streams.

```powershell
@'
from mux_usm import mux_usm

output = mux_usm('video.m1v', 'audio.adx', 'mux-check.usm', r'tools\ffprobe.exe')
print(output)
'@ | & .\.venv\Scripts\python.exe -B -

& .\tools\ffprobe.exe -v error -show_streams .\mux-check.usm
@'
from pathlib import Path
from mux_usm import parse_usm_chunks

chunks = parse_usm_chunks(Path("mux-check.usm").read_bytes())

print(f"Parsed {len(chunks)} chunks.")
print("First 20 chunks:")

for chunk in chunks[:20]:
    signature = chunk["signature"].decode("ascii", errors="replace")
    print(
        f"0x{chunk['offset']:08X}  {signature}  "
        f"type={chunk['chunk_type']}  "
        f"size={chunk['total_size']}  "
        f"payload={chunk['payload_size']}"
    )
'@ | & .\.venv\Scripts\python.exe -B -
```

FFprobe independently checks that the output exposes MPEG-1 video and ADX
audio. The Python example uses the muxer's built-in `parse_usm_chunks()` to
inspect outer chunk boundaries and payload sizes. It parses the complete
file and prints the first 20 chunks. The writer also runs this parser after
writing the output. It checks chunk-size progression and exact end-of-file
alignment. Codec payloads, seek targets, A/V sync and playback still need
independent tests.

| Symptom | Where to start |
| --- | --- |
| MPEG sequence header missing | Check the upstream encode wrote raw MPEG-1 video. A source MP4 or AVI isn't an input to this function. |
| ADX data extends past EOF or terminator has the wrong size | Check the input codec, stream parameters and whether the ADX encode completed. |
| File probes but seeking or looping fails | Compare keyframe flags, seek offsets and section markers with a working output. Check that each seek offset lands on a video media chunk. |
| Audio drifts | Check encoded fps, actual ADX sample rate, total samples, the 100-tick cadence and the 20-packet correction. The muxer does not stretch, trim or pad streams to equal duration. |
| Large inputs use a lot of RAM | The function loads the inputs, slices packets, builds an event list and assembles the entire output in memory. It currently has no streaming writer. |

For a change to the muxer, compare the chunk layout and decoded streams first.
Then test the output in-game, especially start, loop, and audio near the end.
