"""RoWrite Revival desktop client."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import sqlite3
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from bleak import BleakScanner
from bleak.exc import BleakError
from rowrite_sync.bluetooth import QueryTransport
from rowrite_sync.export import HEIGHT, SCALE, WIDTH, export_page
from rowrite_sync.protocol import SERVICE, decode_points, strokes
from rowrite_sync.storage import NoteStore
from rowrite_sync.sync import synchronize


def archive_path():
    if sys.platform == "win32":
        base = Path(os.environ["LOCALAPPDATA"])
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path.home() / ".local" / "share"
    return base / "RoWrite Revival" / "rowrite.sqlite3"


async def discover():
    results = await BleakScanner.discover(timeout=8, return_adv=True, service_uuids=[SERVICE])
    return [(adv.local_name or device.name, device.address)
            for device, adv in results.values()
            if SERVICE in adv.service_uuids and (adv.local_name or device.name or "").upper().startswith("RY02")]


async def sync_notebook(database, identifier, password):
    device = await BleakScanner.find_device_by_address(identifier, timeout=30)
    if device is None:
        raise RuntimeError("Notebook not found. Wake it and scan again.")
    with NoteStore(database) as store:
        async with QueryTransport(device) as transport:
            return await synchronize(transport, store, identifier, password=password)


class Notebook:
    def __init__(self, root, database):
        self.root = root
        self.database = database
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.pending = None
        self.folder = None
        self.points = []
        self.devices = []
        self.status = tk.StringVar(value="Local archive - disconnected")
        root.title("RoWrite Revival")
        root.geometry("940x730")
        root.minsize(760, 540)
        root.protocol("WM_DELETE_WINDOW", self.close)
        bar = ttk.Frame(root, padding=12)
        bar.pack(fill="x")
        self.scan = ttk.Button(bar, text="Find notebooks", command=self.find)
        self.scan.pack(side="left")
        self.device = ttk.Combobox(bar, width=20, state="readonly")
        self.device.pack(side="left", padx=8)
        self.device.bind("<<ComboboxSelected>>", lambda _: self.password.delete(0, "end"))
        ttk.Label(bar, text="Device password").pack(side="left")
        self.password = ttk.Entry(bar, show="*", width=12)
        self.password.pack(side="left", padx=6)
        self.sync = ttk.Button(bar, text="Connect & sync", command=self.start)
        self.sync.pack(side="right")
        ttk.Label(root, textvariable=self.status, padding=10, wraplength=720).pack(side="bottom", fill="x")
        sidebar = ttk.Frame(root, padding=10)
        sidebar.pack(side="left", fill="y")
        ttk.Label(sidebar, text="Archived pages").pack(anchor="w")
        self.pages = tk.Listbox(sidebar, width=32, exportselection=False)
        self.pages.pack(fill="both", expand=True, pady=8)
        self.pages.bind("<<ListboxSelect>>", self.select)
        self.save = ttk.Button(sidebar, text="Export selected page...", command=self.export)
        self.save.pack(fill="x")
        self.auto = ttk.Button(sidebar, text="Choose auto-PDF folder...", command=self.choose_folder)
        self.auto.pack(fill="x", pady=5)
        self.canvas = tk.Canvas(root, background="#dce3e7", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=10, pady=10)
        self.canvas.bind("<Configure>", self.draw)
        self.refresh()

    def refresh(self):
        with NoteStore(self.database) as store:
            self.rows = store.list_pages()[::-1]
        self.pages.delete(0, "end")
        for row in self.rows:
            self.pages.insert("end", f"Page {row['page_index'] + 1}  |  {row['first_seen'][:10]}  |  {row['sha256'][:6]}")
        if self.rows:
            self.pages.selection_set(0)
        self.select()

    def load(self, digest):
        with NoteStore(self.database) as store:
            return decode_points(store.load(digest), encoding="stored")

    def select(self, event=None):
        self.points = []
        self.save.state(["disabled"])
        selection = self.pages.curselection()
        if selection:
            try:
                self.points = self.load(self.rows[selection[0]]["sha256"])
                self.save.state(["!disabled"])
            except (ValueError, KeyError, sqlite3.Error) as error:
                messagebox.showerror("Preview unavailable", str(error))
        self.draw()

    def draw(self, event=None):
        canvas = self.canvas
        canvas.delete("all")
        w, h = canvas.winfo_width(), canvas.winfo_height()
        if not self.points:
            canvas.create_text(w / 2, h / 2, text="No ink to preview", fill="#344454")
            return
        scale = min(w / WIDTH, h / HEIGHT)
        x0, y0 = (w - WIDTH * scale) / 2, (h - HEIGHT * scale) / 2
        canvas.create_rectangle(x0, y0, w - x0, h - y0, fill="white", outline="")
        for stroke in strokes(self.points):
            coords = [(x0 + p.x * SCALE * scale, y0 + p.y * SCALE * scale) for p in stroke]
            if len(coords) == 1:
                x, y = coords[0]
                canvas.create_oval(x - 1, y - 1, x + 1, y + 1, fill="black", outline="")
            else:
                canvas.create_line(coords, fill="black", width=max(1, 2 * scale), capstyle="round")

    def choose_folder(self):
        if self.folder:
            self.folder = None
            self.auto.configure(text="Choose auto-PDF folder...")
        else:
            folder = filedialog.askdirectory(mustexist=True)
            if folder:
                self.folder = Path(folder)
                self.auto.configure(text="Disable auto-PDF")
                self.status.set(f"Automatic PDF export this session: {folder}")

    def export(self):
        path = filedialog.asksaveasfilename(defaultextension=".pdf",
                                           filetypes=[("PDF", "*.pdf"), ("SVG", "*.svg"), ("PNG", "*.png")])
        if path:
            try:
                export_page(self.points, path)
                self.status.set(f"Exported {path}")
            except (ValueError, OSError, ImportError) as error:
                messagebox.showerror("Export failed", str(error))

    def find(self):
        self.password.delete(0, "end")
        self.devices = []
        self.device.set("")
        self.device.configure(values=())
        self.status.set("Looking for nearby RoWrite 2 notebooks...")
        self.run(discover(), scanning=True)

    def start(self):
        index = self.device.current()
        if index < 0:
            messagebox.showinfo("Select notebook", "Click Find notebooks and select your RoWrite 2.")
            return
        password = self.password.get() or None
        self.password.delete(0, "end")
        self.status.set("Connecting and syncing. Keep the pen off the paper.")
        self.run(sync_notebook(self.database, self.devices[index][1], password), scanning=False)

    def run(self, operation, *, scanning):
        self.scan.state(["disabled"])
        self.device.state(["disabled"])
        self.password.state(["disabled"])
        self.sync.state(["disabled"])
        self.auto.state(["disabled"])
        self.pending = self.worker.submit(asyncio.run, operation)
        self.root.after(150, self.finish, scanning)

    def finish(self, scanning):
        if not self.pending.done():
            self.root.after(150, self.finish, scanning)
            return
        try:
            if scanning:
                self.devices = self.pending.result()
                self.device.configure(values=[name for name, _ in self.devices])
                if len(self.devices) == 1:
                    self.device.current(0)
                self.status.set("Select your notebook. Enter its device password if bound, then sync."
                                if self.devices else "No notebook found. Wake it, disconnect other clients and try again.")
                return
            self.refresh()
            hashes = self.pending.result()
            self.status.set(f"Sync complete: {len(hashes)} page(s) checked. Disconnected.")
            if self.folder:
                for digest in hashes:
                    path = self.folder / f"{digest}.pdf"
                    if not path.exists():
                        export_page(self.load(digest), path)
        except (BleakError, RuntimeError, OSError, ValueError, KeyError, sqlite3.Error, ImportError) as error:
            action = "Discovery" if scanning else "Sync or export"
            self.status.set(f"{action} incomplete: {error or type(error).__name__}")
        finally:
            self.pending = None
            self.scan.state(["!disabled"])
            self.device.state(["!disabled"])
            self.password.state(["!disabled"])
            self.sync.state(["!disabled"])
            self.auto.state(["!disabled"])

    def close(self):
        if self.pending is not None:
            messagebox.showinfo("Sync running", "Wait for the notebook to disconnect before closing.")
            return
        self.worker.shutdown()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    Notebook(root, archive_path())
    root.mainloop()
