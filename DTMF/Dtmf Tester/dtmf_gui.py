#!/usr/bin/env python3
"""Okienko dla dtmf.py (oba pliki muszą być w tym samym folderze)."""
import queue
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from dtmf import KEYS, Decoder, decode, encode, load_wav, save_wav

FS = 44100


class App:
    def __init__(self, root):
        self.root = root
        self.stream = None
        self.decoder = None
        self.blocks = queue.Queue()
        root.title("DTMF")
        root.resizable(False, False)
        main = ttk.Frame(root, padding=12)
        main.grid()

        ttk.Label(main, text="Numer do wysłania").grid(columnspan=4, sticky="w")
        self.entry = ttk.Entry(main, font=("Courier", 16), width=22)
        self.entry.grid(row=1, column=0, columnspan=4, sticky="ew", pady=4)

        for r, row in enumerate(KEYS):
            for c, key in enumerate(row):
                ttk.Button(main, text=key, width=5,
                           command=lambda k=key: self.press(k)
                           ).grid(row=2 + r, column=c, padx=2, pady=2, ipady=8)

        self.button(main, "▶ Odtwórz", self.play_all, 6, 0)
        self.button(main, "Wyczyść", self.clear, 6, 2)
        self.button(main, "Zapisz WAV", self.save, 7, 0)
        self.button(main, "Otwórz WAV", self.open, 7, 2)

        ttk.Label(main, text="Odebrane").grid(row=8, columnspan=4, sticky="w", pady=(10, 0))
        self.received = tk.StringVar()
        ttk.Entry(main, textvariable=self.received, state="readonly",
                  font=("Courier", 16), width=22
                  ).grid(row=9, column=0, columnspan=4, sticky="ew", pady=4)
        self.listen_button = self.button(main, "🎤 Słuchaj", self.toggle, 10, 0, 4)

        root.protocol("WM_DELETE_WINDOW", self.close)
        self.poll()

    def button(self, parent, text, command, row, column, span=2):
        b = ttk.Button(parent, text=text, command=command)
        b.grid(row=row, column=column, columnspan=span, sticky="ew", padx=2, pady=2)
        return b

    def play(self, text):
        try:
            import sounddevice as sd
            sd.play(encode(text, fs=FS), FS)      # nie blokuje okna
        except Exception as e:
            messagebox.showerror("Błąd odtwarzania", str(e))

    def press(self, key):
        self.entry.insert("end", key)
        self.play(key)

    def play_all(self):
        if self.entry.get():
            self.play(self.entry.get())

    def clear(self):
        self.entry.delete(0, "end")
        self.received.set("")

    def save(self):
        path = filedialog.asksaveasfilename(defaultextension=".wav",
                                            filetypes=[("WAV", "*.wav")])
        if path:
            try:
                save_wav(path, encode(self.entry.get()))
            except Exception as e:
                messagebox.showerror("Błąd zapisu", str(e))

    def open(self):
        path = filedialog.askopenfilename(filetypes=[("WAV", "*.wav")])
        if path:
            try:
                self.received.set(decode(*load_wav(path)))
                if not self.received.get():
                    messagebox.showinfo("DTMF", "Nie wykryto tonów DTMF")
            except Exception as e:
                messagebox.showerror("Błąd odczytu", str(e))

    def toggle(self):
        if self.stream:
            self.stop()
            return
        try:
            import sounddevice as sd
            self.decoder = Decoder(FS)
            self.blocks = queue.Queue()
            self.stream = sd.InputStream(
                samplerate=FS, channels=1,
                callback=lambda data, *_: self.blocks.put(data[:, 0].copy()))
            self.stream.start()
            self.listen_button.config(text="■ Zatrzymaj nasłuch")
        except Exception as e:
            self.stream = None
            messagebox.showerror("Błąd mikrofonu", str(e))

    def stop(self):
        self.stream.stop()
        self.stream.close()
        self.stream = None
        self.listen_button.config(text="🎤 Słuchaj")

    def poll(self):
        # okno wolno zmieniać tylko z głównego wątku, stąd kolejka
        while not self.blocks.empty():
            found = self.decoder.feed(self.blocks.get())
            if found:
                self.received.set(self.received.get() + found)
        self.root.after(50, self.poll)

    def close(self):
        if self.stream:
            self.stop()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
