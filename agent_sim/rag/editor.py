"""Desktop RAG editor. All database/network work runs on one background worker."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from agent_sim.core.i18n import t
from agent_sim.rag.manager import RAGManager


class RAGEditor:
    def __init__(self, root: tk.Tk, manager: RAGManager | None = None):
        self.root = root
        self.manager = manager or RAGManager()
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="rag-editor")
        self.busy = False
        self.current_id = None
        self.documents = []
        self.snapshot = ("note.md", "", "")
        self.selecting = False
        self.buttons = []
        root.title(t("rag.title"))
        root.geometry("1240x820")
        root.minsize(940, 640)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.filename = tk.StringVar(value="note.md")
        self.title = tk.StringVar()
        self.filter = tk.StringVar()
        self.query = tk.StringVar()
        self.status = tk.StringVar(value=t("rag.loading"))
        self.location = tk.StringVar(value=t("rag.base", path=self.manager._path))
        self._build()
        self.refresh()

    def _build(self):
        toolbar = ttk.Frame(self.root, padding=8)
        toolbar.pack(fill="x")
        for label, command in (
            (t("rag.newNote"), self.new), (t("rag.addFiles"), self.import_files),
            (t("rag.addFolder"), self.import_folder), (t("rag.save"), self.save),
            (t("rag.updateFromFile"), self.replace_file), (t("rag.delete"), self.delete),
            (t("rag.export"), self.export), (t("rag.refresh"), self.refresh),
        ):
            button = ttk.Button(toolbar, text=label, command=command)
            button.pack(side="left", padx=2)
            self.buttons.append(button)
        panes = ttk.Panedwindow(self.root, orient="horizontal")
        panes.pack(fill="both", expand=True, padx=10)
        left = ttk.Frame(panes, padding=(0, 0, 8, 0))
        panes.add(left, weight=1)
        ttk.Label(left, text=t("rag.documents")).pack(anchor="w")
        ttk.Entry(left, textvariable=self.filter).pack(fill="x", pady=6)
        self.filter.trace_add("write", lambda *_: self.render_list())
        tree_frame = ttk.Frame(left)
        tree_frame.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tree_frame, columns=("chunks",), selectmode="browse")
        self.tree.heading("#0", text=t("rag.nameTitle"))
        self.tree.heading("chunks", text=t("rag.chunks"))
        self.tree.column("#0", width=230)
        self.tree.column("chunks", width=80, stretch=False, anchor="center")
        scroll = ttk.Scrollbar(tree_frame, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self.select_document)
        right = ttk.Frame(panes)
        panes.add(right, weight=3)
        self.tabs = ttk.Notebook(right)
        self.tabs.pack(fill="both", expand=True)
        document_tab = ttk.Frame(self.tabs, padding=8)
        search_tab = ttk.Frame(self.tabs, padding=8)
        self.tabs.add(document_tab, text=t("rag.document"))
        self.tabs.add(search_tab, text=t("rag.testSearch"))
        fields = ttk.Frame(document_tab)
        fields.pack(fill="x")
        fields.columnconfigure(1, weight=1)
        ttk.Label(fields, text=t("rag.fileName")).grid(row=0, column=0, sticky="w", pady=3)
        self.name_entry = ttk.Entry(fields, textvariable=self.filename)
        self.name_entry.grid(row=0, column=1, sticky="ew", padx=8)
        ttk.Label(fields, text=t("rag.titleLabel")).grid(row=1, column=0, sticky="w", pady=3)
        self.title_entry = ttk.Entry(fields, textvariable=self.title)
        self.title_entry.grid(row=1, column=1, sticky="ew", padx=8)
        self.metadata = ttk.Label(document_tab, text=t("rag.newNote"), wraplength=760)
        self.metadata.pack(fill="x", pady=8)
        self.text = ScrolledText(document_tab, undo=True, wrap="word", font=("Consolas", 11))
        self.text.pack(fill="both", expand=True)
        ttk.Label(document_tab, text=t("rag.saveHint")).pack(anchor="w", pady=6)
        search_bar = ttk.Frame(search_tab)
        search_bar.pack(fill="x", pady=(0, 8))
        entry = ttk.Entry(search_bar, textvariable=self.query)
        entry.pack(side="left", fill="x", expand=True)
        entry.bind("<Return>", lambda _: self.search())
        button = ttk.Button(search_bar, text=t("rag.find"), command=self.search)
        button.pack(side="right", padx=(8, 0))
        self.buttons.append(button)
        self.results = ScrolledText(search_tab, wrap="word", font=("Consolas", 11), state="disabled")
        self.results.pack(fill="both", expand=True)
        ttk.Label(self.root, textvariable=self.location, padding=(10, 5)).pack(fill="x")
        ttk.Label(self.root, textvariable=self.status, padding=(10, 5)).pack(fill="x")
        self.root.bind("<Control-s>", lambda _: self.save())

    def values(self):
        return self.filename.get(), self.title.get(), self.text.get("1.0", "end-1c")

    def discard_ok(self):
        return self.values() == self.snapshot or messagebox.askyesno(
            t("rag.unsaved"), t("rag.discard"),
            parent=self.root)

    def _set_busy(self, value):
        self.busy = value
        for button in self.buttons:
            button.configure(state="disabled" if value else "normal")
        for widget in (self.text, self.name_entry, self.title_entry):
            widget.configure(state="disabled" if value else "normal")

    def submit(self, label, operation, on_success=None):
        if self.busy:
            return
        self._set_busy(True)
        self.status.set(label)
        future = self.worker.submit(operation)

        def poll():
            if not future.done():
                self.root.after(80, poll)
                return
            self._set_busy(False)
            try:
                result = future.result()
            except Exception as exc:
                self.status.set(t("error", error=exc))
                messagebox.showerror("RAG", str(exc), parent=self.root)
                return
            self.status.set(t("rag.ready"))
            if on_success:
                on_success(result)

        self.root.after(80, poll)

    def render_list(self):
        self.selecting = True
        self.tree.delete(*self.tree.get_children())
        needle = self.filter.get().casefold()
        for doc in self.documents:
            if needle and needle not in f"{doc['filename']} {doc['title']} {doc['source']} {doc['doc_id']}".casefold():
                continue
            self.tree.insert("", "end", iid=doc["doc_id"], text=doc["title"] or doc["filename"],
                             values=(doc["chunk_count"],))
        if self.current_id and self.tree.exists(self.current_id):
            self.tree.selection_set(self.current_id)
        self.selecting = False

    def refresh(self):
        def loaded(docs):
            self.documents = docs
            self.render_list()
            self.status.set(t("rag.counts", documents=len(docs), chunks=sum(d['chunk_count'] for d in docs)))
        self.submit(t("rag.reading"), self.manager.list_documents, loaded)

    def show_document(self, doc):
        self.current_id = doc["doc_id"]
        if self.tree.exists(self.current_id):
            self.tree.selection_set(self.current_id)
        self.filename.set(doc["filename"])
        self.title.set(doc["title"])
        self.text.delete("1.0", "end")
        self.text.insert("1.0", doc["text"])
        self.text.edit_reset()
        self.snapshot = self.values()
        warning = "\n" + t("rag.oldIndex") if doc["reconstructed"] else ""
        self.metadata.configure(text=f"ID: {doc['doc_id']}\n" + t("rag.source", source=doc['source'] or t("rag.noteInBase")) + warning)
        self.tabs.select(0)

    def select_document(self, _event=None):
        selected = self.tree.selection()
        if self.selecting or self.busy or not selected or selected[0] == self.current_id:
            return
        if not self.discard_ok():
            self.selecting = True
            self.tree.selection_set(self.current_id) if self.current_id and self.tree.exists(self.current_id) else self.tree.selection_remove(*selected)
            self.selecting = False
            return
        doc_id = selected[0]
        self.submit(t("rag.opening"), lambda: self.manager.get_document(doc_id), self.show_document)

    def new(self):
        if self.busy or not self.discard_ok():
            return
        self.current_id = None
        self.tree.selection_remove(*self.tree.selection())
        self.filename.set("note.md")
        self.title.set("")
        self.text.delete("1.0", "end")
        self.snapshot = self.values()
        self.metadata.configure(text=t("rag.newNote"))
        self.tabs.select(0)

    def save(self):
        if self.busy:
            return
        name, title, text = self.values()
        if not name.strip() or not text.strip():
            messagebox.showinfo("RAG", t("rag.needNameText"), parent=self.root)
            return
        doc_id = self.current_id

        def write():
            result = (self.manager.update_text(doc_id, text, name, title) if doc_id else
                      self.manager.add_text(text, name, title))
            return self.manager.get_document(result["doc_id"])

        def saved(doc):
            self.show_document(doc)
            self.refresh()

        self.submit(t("rag.saving"), write, saved)

    def import_files(self):
        if self.busy:
            return
        paths = filedialog.askopenfilenames(parent=self.root, title=t("rag.addDocuments"))
        if paths:
            self._import(paths)

    def import_folder(self):
        if self.busy:
            return
        folder = filedialog.askdirectory(parent=self.root, title=t("rag.importFolder"))
        if not folder:
            return
        from agent_sim.rag.loaders import TEXT_EXTENSIONS

        def files():
            ignored = {".git", "node_modules", ".venv", "venv", "__pycache__"}
            import os

            for directory, subdirs, filenames in os.walk(folder):
                subdirs[:] = sorted(d for d in subdirs if d not in ignored)
                for name in sorted(filenames):
                    if Path(name).suffix.lower() in TEXT_EXTENSIONS:
                        yield str(Path(directory) / name)

        self._import(files())

    def _import(self, paths):
        def ingest():
            count, errors = 0, []
            for path in paths:
                try:
                    self.manager.ingest(path)
                    count += 1
                except Exception as exc:
                    errors.append(f"{path}: {exc}")
            return count, errors

        def done(result):
            count, errors = result
            if errors:
                messagebox.showwarning(t("rag.import"), t("rag.importedErrors", count=count, errors=len(errors)) + "\n\n" + "\n".join(errors[:12]), parent=self.root)
            else:
                messagebox.showinfo(t("rag.import"), t("rag.imported", count=count), parent=self.root)
            self.refresh()

        self.submit(t("rag.importing"), ingest, done)

    def replace_file(self):
        if self.busy or not self.current_id or not self.discard_ok():
            return
        path = filedialog.askopenfilename(parent=self.root, title=t("rag.updateChosen"))
        if not path:
            return
        doc_id = self.current_id

        def replace():
            self.manager.update_from_file(doc_id, path)
            return self.manager.get_document(doc_id)

        def done(doc):
            self.show_document(doc)
            self.refresh()

        self.submit(t("rag.updating"), replace, done)

    def delete(self):
        if self.busy or not self.current_id:
            return
        if not messagebox.askyesno(t("rag.deleteTitle"), t("rag.deleteQuestion", name=self.filename.get()), parent=self.root):
            return
        doc_id = self.current_id

        def done(_):
            self.snapshot = self.values()
            self.new()
            self.refresh()

        self.submit(t("rag.deleting"), lambda: self.manager.delete(doc_id), done)

    def export(self):
        if self.busy:
            return
        path = filedialog.asksaveasfilename(parent=self.root, initialfile=Path(self.filename.get()).name,
                                          defaultextension=".md", title=t("rag.exportCurrent"))
        if path:
            text = self.text.get("1.0", "end-1c")
            self.submit(t("rag.exporting"), lambda: Path(path).write_text(text, encoding="utf-8"))

    def search(self):
        if self.busy or not self.query.get().strip():
            return
        query = self.query.get()

        def found(results):
            self.results.configure(state="normal")
            self.results.delete("1.0", "end")
            self.results.insert("1.0", "\n\n".join(results) or t("rag.noMatches"))
            self.results.configure(state="disabled")
            self.tabs.select(1)

        self.submit(t("rag.searching"), lambda: self.manager.search(query), found)

    def close(self):
        if self.busy:
            messagebox.showinfo("RAG", t("rag.wait"), parent=self.root)
            return
        if self.discard_ok():
            self.worker.shutdown(wait=False, cancel_futures=True)
            self.root.destroy()


def open_editor():
    root = tk.Tk()
    RAGEditor(root)
    root.mainloop()


if __name__ == "__main__":
    open_editor()
