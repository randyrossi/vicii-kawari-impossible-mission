#!/usr/bin/env python3
"""Apply im-kawari.patch to the original "i.mission+5Z_rem.prg".

    python3 apply_patch.py i.mission+5Z_rem.prg im-kawari.patch outdir
                           [--d64 im-kawari.d64]

Writes the files of the VIC-II Kawari build into *outdir*: imk.prg,
imk.main.prg, imk.d000.prg, imk.e000.prg and the high-score file
"i.mission hi_rem.prg".  With --d64 they are also put on a disk image with
c1541 (from VICE), the same way "make kawari" does.

The original PRG is the game crunched four times over, and the Kawari build
is not crunched at all, so a byte-level diff of the files would be the whole
game.  This patch works one level down instead:

  1. the original PRG is unpacked through its four stages into the 64K
     memory image the game runs from,
  2. every output file is put together from the patch's records: either a
     run of bytes copied from that image, or new bytes held in the patch.

The patch therefore holds only what the image does not.  Both ends are
checked with SHA-256: the input before anything is done and every output
file before anything is written.  Needs Python 3.6+, nothing else.

Patch file layout (all integers little-endian):

    8   magic "IMKWR1\\0\\0"
    32  SHA-256 of the original PRG
    2   number of files
    ..  files:   u8 name length, name, 32 SHA-256 of the file,
                 u16 number of records
    ..  records: u8 0, u16 length, <length> new bytes
                 u8 1, u16 address, u16 length-1   copy from the image
"""

import hashlib
import os
import struct
import subprocess
import sys

MAGIC = b"IMKWR1\0\0"
LITERAL, COPY = 0, 1

# name on the disk for every file, in directory order (see the Makefile)
DISK_NAME, DISK_ID = "imposs.mission", "kw"
DISK_FILES = (("imk.prg", "imk"), ("imk.main.prg", "imk.main"),
              ("imk.d000.prg", "imk.d000"), ("imk.e000.prg", "imk.e000"),
              ("i.mission hi_rem.prg", "i.mission hi/rem"))


# ---------------------------------------------------------------------------
# unpacker: the four stages of the original PRG (the same as tools/extract.py)
# ---------------------------------------------------------------------------

def stage1(mem):
    """Backward bit-stream LZ/RLE: reads $9D31 downwards, writes from $DFB4
    downwards to $0801."""
    tab = bytes(mem[0x9E29:0x9E29 + 256])
    mem[0x0723:0x0723 + 256] = tab
    bitbuf, bitcnt, rdptr, out = mem[0x078A], 5, 0x9D32, 0xDFB4
    a_reg = tab[255]

    def read_bits(n):
        nonlocal bitbuf, bitcnt, rdptr
        v = 0
        for _ in range(n):
            if bitcnt == 0:
                rdptr = (rdptr - 1) & 0xFFFF
                bitbuf, bitcnt = mem[rdptr], 8
            v = (v << 1) | (bitbuf >> 7)
            bitbuf = (bitbuf << 1) & 0xFF
            bitcnt -= 1
        return v

    def emit(v):
        nonlocal out, a_reg
        a_reg = out & 0xFF
        mem[out] = v
        out = (out - 1) & 0xFFFF

    def get_code(y):
        while True:
            y = (y + 1) & 0xFF
            if read_bits(1):
                break
        if y & 0x10:
            return -1
        return (read_bits(tab[y]) + tab[0x10 + y]) & 0xFF

    while True:
        mem[0xD020] = a_reg & 0x0F      # the decoder's border flash
        y = get_code(0xFF)
        if y < 0:
            break
        for _ in range(y):
            emit(read_bits(8))
        y = get_code(0x1F)
        if y < 0:
            break
        fb = (y - 1) & 0xFF
        if fb == 0:
            x, fd = read_bits(4), 0
        else:
            a = read_bits(2) if fb < 2 else (read_bits(3) + 4) & 0xFF
            while True:
                v = read_bits(tab[0x40 + a])
                s = (v & 0xFF) + tab[0x4D + a]
                x = s & 0xFF
                fd = (((v >> 8) & 0xFF) + tab[0x5A + a] + (s >> 8)) & 0xFF
                if fd != 0 or a < 4 or x != 0xDA:
                    break
                a = 0x0C
        s = x + (out & 0xFF)
        hi = (fd + (out >> 8) + (s >> 8)) & 0xFF
        lo = s & 0xFF
        src = (((hi - (1 if lo < fb else 0)) & 0xFF) << 8) | ((lo - fb) & 0xFF)
        for j in range(fb + 1, 0, -1):
            emit(mem[(src + j) & 0xFFFF])
    if out != 0x0800:
        raise SystemExit("stage 1 did not unpack as expected")


def stage2(mem):
    """Copy $2200-$FFFF down to $0801."""
    mem[0x0801:0x0801 + 0xDE00] = mem[0x2200:0x10000]


def stage3(mem):
    """Move the stage-4 stream up to $41FF-$FEFF and install its decoder."""
    src, dst = 0xC5B6, 0xFFFF
    for _ in range(0xBE):
        src, dst = src - 0x100, dst - 0x100
        mem[dst:dst + 256] = mem[src:src + 256]
    for x in range(0x73, 0, -1):
        mem[0x00FC + x] = mem[0x0829 + x]


def stage4(mem):
    """RLE: the stream runs to $FFFF, the output grows up from $0800."""
    ptr = mem[0x00FE] | (mem[0x00FF] << 8)
    out = mem[0x0137] << 8
    x = 0

    class End(Exception):
        pass

    def read():
        nonlocal ptr
        b = mem[ptr]
        ptr = (ptr + 1) & 0xFFFF
        if ptr == 0:
            raise End
        return b

    def store(a, count):
        nonlocal out, x
        for _ in range(count if count else 256):
            mem[out & 0xFFFF] = a
            out += 1
        x = 0

    try:
        while True:
            x = (x + 1) & 0xFF
            a = read()
            if a == 0x62:
                x = read()
                store(read(), x)
            elif a == 0x5B:
                store(read(), 3)
            elif a == 0xA1:
                store(0, read())
            elif a == 0xD3:
                store(0, (x + 1) & 0xFF)
            elif a == 0x6F:
                store(0xFF, read())
            elif a == 0x61:
                store(0xFF, (x + 1) & 0xFF)
            elif a == 0x4B:
                store(0x77, (x + 1) & 0xFF)
            elif a == 0xCB:
                store(1, read())
            else:
                store(a, 1)
    except End:
        pass


def unpack(prg):
    """The 64K memory image the game runs from; $0000-$07FF is cleared."""
    if len(prg) < 0x9700 or prg[0] | prg[1] << 8 != 0x0801:
        raise SystemExit("the input is not the expected original PRG")
    mem = bytearray(0x10000)
    mem[0x0801:0x0801 + len(prg) - 2] = prg[2:]
    stage1(mem)
    stage2(mem)
    stage3(mem)
    stage4(mem)
    mem[0x0000:0x0800] = bytes(0x0800)
    return bytes(mem)


# ---------------------------------------------------------------------------
# patch
# ---------------------------------------------------------------------------

def apply(orig, patch):
    """Returns [(file name, contents)], every one checked."""
    if patch[:8] != MAGIC:
        raise SystemExit("not an im-kawari patch file")
    if hashlib.sha256(orig).digest() != patch[8:40]:
        raise SystemExit("the input is not the expected original PRG "
                         "(SHA-256 mismatch) - nothing written")
    image = unpack(orig)
    pos = 40
    (nfiles,) = struct.unpack_from("<H", patch, pos)
    pos += 2
    files = []
    for _ in range(nfiles):
        n = patch[pos]
        name = patch[pos + 1:pos + 1 + n].decode("ascii")
        pos += 1 + n
        digest = patch[pos:pos + 32]
        (nrecs,) = struct.unpack_from("<H", patch, pos + 32)
        pos += 34
        out = bytearray()
        for _ in range(nrecs):
            kind = patch[pos]
            if kind == LITERAL:
                (ln,) = struct.unpack_from("<H", patch, pos + 1)
                out += patch[pos + 3:pos + 3 + ln]
                pos += 3 + ln
            elif kind == COPY:
                addr, ln = struct.unpack_from("<HH", patch, pos + 1)
                out += image[addr:addr + ln + 1]
                pos += 5
            else:
                raise SystemExit("bad record in the patch file")
        if os.path.basename(name) != name or name in (".", ".."):
            raise SystemExit("bad file name in the patch file")
        if hashlib.sha256(out).digest() != digest:
            raise SystemExit("%s does not match the patch's checksum "
                             "- nothing written" % name)
        files.append((name, bytes(out)))
    if pos != len(patch):
        raise SystemExit("the patch file is damaged")
    return files


def make_d64(outdir, d64):
    cmd = [os.environ.get("C1541", "c1541"),
           "-format", "%s,%s" % (DISK_NAME, DISK_ID), "d64", d64]
    for name, on_disk in DISK_FILES:
        cmd += ["-write", os.path.join(outdir, name), on_disk]
    if os.path.exists(d64):
        os.remove(d64)
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)


def main(argv):
    args = argv[1:]
    d64 = None
    if "--d64" in args:
        i = args.index("--d64")
        if i + 1 >= len(args):
            print(__doc__)
            return 2
        d64 = args[i + 1]
        del args[i:i + 2]
    if len(args) != 3:
        print(__doc__)
        return 2
    orig = open(args[0], "rb").read()
    patch = open(args[1], "rb").read()
    files = apply(orig, patch)
    os.makedirs(args[2], exist_ok=True)
    for name, data in files:
        with open(os.path.join(args[2], name), "wb") as f:
            f.write(data)
        print("wrote %s: %d bytes, SHA-256 %s"
              % (os.path.join(args[2], name), len(data),
                 hashlib.sha256(data).hexdigest()))
    if d64:
        have = {name for name, _ in files}
        missing = [n for n, _ in DISK_FILES if n not in have]
        if missing:
            raise SystemExit("the patch has no %s - no disk image written"
                             % ", ".join(missing))
        make_d64(args[2], d64)
        print("wrote %s: SHA-256 %s"
              % (d64, hashlib.sha256(open(d64, "rb").read()).hexdigest()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
