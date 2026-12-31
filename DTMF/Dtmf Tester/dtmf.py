#!/usr/bin/env python3
"""Enkoder i dekoder DTMF (WAV). Wymaga: numpy, a do głośników i mikrofonu także sounddevice.

Użycie:
    python dtmf.py encode "123A456B789C*0#D" tony.wav
    python dtmf.py decode tony.wav
    python dtmf.py play "123#"
    python dtmf.py listen
"""
import argparse
import wave

import numpy as np

LOW = (697, 770, 852, 941)          # wiersze [Hz]
HIGH = (1209, 1336, 1477, 1633)     # kolumny [Hz]
KEYS = ("123A", "456B", "789C", "*0#D")


def encode(text, fs=8000, tone_ms=100, pause_ms=100, amplitude=0.8):
    """Zamienia ciąg symboli na sygnał float w zakresie [-1, 1]."""
    table = {key: (LOW[r], HIGH[c])
             for r, row in enumerate(KEYS) for c, key in enumerate(row)}
    t = np.arange(int(fs * tone_ms / 1000)) / fs
    pause = np.zeros(int(fs * pause_ms / 1000))

    # krótkie narastanie i opadanie (5 ms), żeby nie było trzasków
    n = min(int(fs * 0.005), len(t) // 2)
    envelope = np.ones(len(t))
    envelope[:n] = np.linspace(0, 1, n)
    envelope[len(t) - n:] = np.linspace(1, 0, n)

    parts = [pause]
    for symbol in text.upper():
        if symbol in " -":          # separatory w numerach pomijamy
            continue
        if symbol not in table:
            raise ValueError(f"Niedozwolony znak DTMF: {symbol!r}")
        f1, f2 = table[symbol]
        tone = np.sin(2 * np.pi * f1 * t) + np.sin(2 * np.pi * f2 * t)
        parts += [amplitude / 2 * envelope * tone, pause]
    return np.concatenate(parts)


class Decoder:
    """Dekoder strumieniowy: kolejne porcje audio podaje się do feed()."""

    def __init__(self, fs, frame_ms=25, hop_ms=5):
        self.size = int(fs * frame_ms / 1000)
        self.hop = int(fs * hop_ms / 1000)
        n = np.arange(self.size)
        # DFT tylko dla 8 częstotliwości (wynik jak w algorytmie Goertzla)
        self.basis = np.exp(-2j * np.pi * np.outer(n, LOW + HIGH) / fs)
        self.buffer = np.zeros(0)
        self.candidate, self.count = None, 0
        self.active, self.misses = None, 0
        self.info = ""                             # ostatni pomiar (diagnostyka)

    def _detect(self, frame):
        energy = np.dot(frame, frame)
        if energy / self.size <= 1e-4:              # próg ciszy (ok. -40 dB)
            return None
        power = np.abs(frame @ self.basis) ** 2
        r = int(np.argmax(power[:4]))
        c = int(np.argmax(power[4:]))
        p_low, p_high = power[r], power[4 + c]
        # jaka część energii ramki leży w dwóch wybranych tonach
        purity = 2 * (p_low + p_high) / (self.size * energy)
        # różnica poziomów obu tonów (twist) najwyżej ok. 16 dB, bo głośniki
        # i mikrofony nie przenoszą wszystkich częstotliwości równo
        twist = 10 * np.log10((p_low + 1e-12) / (p_high + 1e-12))
        self.info = (f"{LOW[r]} + {HIGH[c]} Hz -> {KEYS[r][c]}  "
                     f"czystość {purity:.2f}  twist {twist:+.0f} dB")
        return KEYS[r][c] if purity > 0.6 and abs(twist) < 16 else None

    def feed(self, block):
        """Przyjmuje próbki mono i zwraca nowo wykryte symbole."""
        self.buffer = np.concatenate([self.buffer, block])
        result = []
        while len(self.buffer) >= self.size:
            symbol = self._detect(self.buffer[:self.size])
            self.buffer = self.buffer[self.hop:]
            self.count = self.count + 1 if symbol == self.candidate else 1
            self.candidate = symbol
            # nowy znak dopiero po 3 zgodnych ramkach
            if symbol and self.count >= 3 and symbol != self.active:
                result.append(symbol)
                self.active = symbol
            # zwolnienie "klawisza" po 4 ramkach bez niego
            self.misses = 0 if symbol == self.active else self.misses + 1
            if self.misses >= 4:
                self.active = None
        return "".join(result)


def decode(signal, fs):
    """Odczytuje symbole DTMF z całego sygnału mono."""
    return Decoder(fs).feed(np.asarray(signal, dtype=float))


def play(text, fs=44100):
    """Odtwarza symbole przez domyślne głośniki."""
    import sounddevice as sd
    sd.play(encode(text, fs=fs), fs)
    sd.wait()


def listen(fs=44100, debug=False):
    """Nasłuchuje domyślnego mikrofonu aż do Ctrl+C."""
    import sounddevice as sd
    decoder = Decoder(fs)
    print("Słucham... (Ctrl+C kończy)")
    try:
        with sd.InputStream(samplerate=fs, channels=1) as stream:
            while True:
                block, _ = stream.read(fs // 20)    # porcje po 50 ms
                found = decoder.feed(block[:, 0])
                if not debug:
                    print(found, end="", flush=True)
                elif np.abs(block).max() > 0.02:
                    print(decoder.info, "| wykryto:", found)
    except KeyboardInterrupt:
        print()


def save_wav(path, signal, fs=8000):
    data = (np.clip(signal, -1, 1) * 32767).astype("<i2")
    with wave.open(path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(fs)
        f.writeframes(data.tobytes())


def load_wav(path):
    with wave.open(path, "rb") as f:
        fs, channels, width = f.getframerate(), f.getnchannels(), f.getsampwidth()
        raw = f.readframes(f.getnframes())
    if width == 1:
        data = (np.frombuffer(raw, np.uint8).astype(float) - 128) / 128
    elif width == 2:
        data = np.frombuffer(raw, "<i2").astype(float) / 32768
    else:
        raise ValueError("Obsługiwane są tylko pliki WAV 8- i 16-bitowe")
    return data.reshape(-1, channels).mean(axis=1), fs


def main():
    parser = argparse.ArgumentParser(description="Enkoder/dekoder DTMF")
    sub = parser.add_subparsers(dest="command", required=True)

    enc = sub.add_parser("encode", help="tekst -> WAV")
    enc.add_argument("text")
    enc.add_argument("output")
    enc.add_argument("--tone", type=int, default=100, help="długość tonu [ms]")
    enc.add_argument("--pause", type=int, default=100, help="długość przerwy [ms]")

    dec = sub.add_parser("decode", help="WAV -> tekst")
    dec.add_argument("input")

    sub.add_parser("play", help="tekst -> głośniki").add_argument("text")
    sub.add_parser("listen", help="mikrofon -> tekst").add_argument(
        "--debug", action="store_true", help="pokazuj pomiary")

    args = parser.parse_args()
    if args.command == "encode":
        save_wav(args.output, encode(args.text, tone_ms=args.tone, pause_ms=args.pause))
        print(f"Zapisano: {args.output}")
    elif args.command == "play":
        play(args.text)
    elif args.command == "listen":
        listen(debug=args.debug)
    else:
        signal, fs = load_wav(args.input)
        print(decode(signal, fs) or "(nie wykryto tonów DTMF)")


if __name__ == "__main__":
    main()
