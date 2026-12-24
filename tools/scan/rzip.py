"""Read single files from a remote zip with HTTP range requests: rzip.py <url> list | <url> get <outdir> <n> [n ...]"""
import http.client
import io
import os
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import slusne  # noqa: E402


POKUSU = 5
CEKANI = 0.5
_CONTENT_RANGE = re.compile(r"bytes (\d+)-(\d+)/(\d+|\*)")


class RangeProtocolError(OSError):
    """Server nevrátil platnou odpověď na HTTP Range požadavek."""


class RangeFile(io.RawIOBase):
    def __init__(self, url):
        self.url, self.pos = url, 0
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
        self.size = int(slusne.urlopen(req, "stranka", timeout=60).headers["Content-Length"])

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, off, whence=io.SEEK_SET):
        if whence == io.SEEK_SET:
            self.pos = off
        elif whence == io.SEEK_CUR:
            self.pos += off
        elif whence == io.SEEK_END:
            self.pos = self.size + off
        else:
            raise ValueError(f"neplatný whence: {whence}")
        if self.pos < 0:
            raise ValueError("záporná pozice v ZIP souboru")
        return self.pos

    def _cast(self, start, end):
        """Stáhne rozsah; při useknuté odpovědi naváže dalším Range od posledního bajtu."""
        pokus = 0
        while True:
            req = urllib.request.Request(
                self.url,
                headers={"User-Agent": "Mozilla/5.0", "Range": f"bytes={start}-{end}"},
            )
            try:
                with slusne.urlopen(req, "obrazek", timeout=120) as r:
                    if r.status != 206:
                        raise RangeProtocolError(
                            f"server ignoroval Range bytes={start}-{end} (HTTP {r.status})"
                        )
                    match = _CONTENT_RANGE.fullmatch(r.headers.get("Content-Range", "").strip())
                    if not match:
                        raise RangeProtocolError("odpověď nemá platnou hlavičku Content-Range")
                    od, do, celkem = match.groups()
                    od, do = int(od), int(do)
                    if od != start or do < od or do > end or (celkem != "*" and int(celkem) != self.size):
                        raise RangeProtocolError(
                            f"neočekávaný Content-Range: {r.headers.get('Content-Range')!r}; "
                            f"čekáno bytes {start}-{end}/{self.size}"
                        )
                    try:
                        data = r.read(do - od + 1)
                    except http.client.IncompleteRead as e:
                        data = e.partial or b""
                    if len(data) > do - od + 1:
                        raise RangeProtocolError("server poslal více dat, než uvádí Content-Range")
                    if data:
                        return data
                    raise OSError("server vrátil prázdné tělo HTTP Range odpovědi")
            except RangeProtocolError:
                raise
            except urllib.error.HTTPError:
                # Zejména 429/503: slusne.py server záměrně odstaví; nepokoušet se limit obcházet.
                raise
            except (urllib.error.URLError, TimeoutError, OSError, http.client.IncompleteRead) as e:
                pokus += 1
                if pokus >= POKUSU:
                    raise OSError(
                        f"nepodařilo se stáhnout bytes={start}-{end} po {POKUSU} pokusech: {e}"
                    ) from e
                cekani = CEKANI * (2 ** (pokus - 1))
                print(
                    f"VČA ZIP: výpadek při bytes={start}-{end} ({e}); "
                    f"opakování {pokus + 1}/{POKUSU} za {cekani:g} s",
                    file=sys.stderr,
                    flush=True,
                )
                time.sleep(cekani)

    def read(self, n=-1):
        if n == 0 or self.pos >= self.size:
            return b""
        if n < 0:
            n = self.size - self.pos
        cil = min(self.pos + n, self.size)
        data = bytearray()
        while self.pos + len(data) < cil:
            od = self.pos + len(data)
            data.extend(self._cast(od, cil - 1))
        self.pos += len(data)
        return bytes(data)

    def readinto(self, b):
        d = self.read(len(b))
        b[:len(d)] = d
        return len(d)


if __name__ == "__main__":
    url, cmd = sys.argv[1], sys.argv[2]
    z = zipfile.ZipFile(io.BufferedReader(RangeFile(url), buffer_size=1 << 16))
    names = sorted(z.namelist())
    if cmd == "list":
        print(len(names), names[0], names[-1])
    else:
        out = sys.argv[3]
        os.makedirs(out, exist_ok=True)
        for a in sys.argv[4:]:
            lo, hi = (map(int, a.split("-")) if "-" in a else (int(a), int(a)))
            for k in range(lo, hi + 1):
                name = names[k - 1]
                with open(os.path.join(out, f"{k:04d}.jpg"), "wb") as f:
                    f.write(z.read(name))
                print(k, name)
