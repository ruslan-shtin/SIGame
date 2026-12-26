"""Графический редактор базы вопросов (tkinter)."""
from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

from question_bank import BankError, QuestionBank, Theme


# ==================================================================
#  Диалоги
# ==================================================================

class _QuestionDialog(simpledialog.Dialog):
    """Ввод нового вопроса: тема + стоимость + текст + ответ."""

    def __init__(self, parent, themes: list[Theme], default_theme: str | None):
        self.themes = themes
        self.default_theme = default_theme
        self.result: tuple[str, int, str, str] | None = None
        super().__init__(parent, "Новый вопрос")

    def body(self, master):
        ttk.Label(master, text="Тема:").grid(row=0, column=0, sticky="w", pady=2)
        self.theme_var = tk.StringVar()
        cb = ttk.Combobox(master, textvariable=self.theme_var,
                          values=[t.name for t in self.themes],
                          state="readonly", width=30)
        cb.grid(row=0, column=1, columnspan=2, sticky="w", pady=2)
        if self.default_theme and self.default_theme in \
                [t.name for t in self.themes]:
            self.theme_var.set(self.default_theme)
        else:
            cb.current(0)

        ttk.Label(master, text="Стоимость:").grid(row=1, column=0, sticky="w", pady=2)
        self.value_var = tk.StringVar(value="100")
        self.value_entry = ttk.Entry(master, textvariable=self.value_var, width=10)
        self.value_entry.grid(row=1, column=1, sticky="w", pady=2)

        ttk.Label(master, text="Вопрос:").grid(row=2, column=0, sticky="nw", pady=2)
        self.question_text = tk.Text(master, height=5, width=55, wrap="word")
        self.question_text.grid(row=2, column=1, columnspan=2, sticky="we", pady=2)

        ttk.Label(master, text="Ответ:").grid(row=3, column=0, sticky="nw", pady=2)
        self.answer_text = tk.Text(master, height=3, width=55, wrap="word")
        self.answer_text.grid(row=3, column=1, columnspan=2, sticky="we", pady=2)

        return self.value_entry  # фокус

    def validate(self):
        if not self.theme_var.get():
            messagebox.showerror("Ошибка", "Выберите тему.")
            return False
        try:
            int(self.value_var.get())
        except ValueError:
            messagebox.showerror("Ошибка", "Стоимость должна быть целым числом.")
            return False
        return True

    def apply(self):
        self.result = (
            self.theme_var.get(),
            int(self.value_var.get()),
            self.question_text.get("1.0", "end").rstrip("\n"),
            self.answer_text.get("1.0", "end").rstrip("\n"),
        )


# ==================================================================
#  Основное окно
# ==================================================================

class BankEditorGUI:
    """Мастер-деталь: дерево тем/вопросов слева, форма редактирования справа.

    Метаданные элементов дерева хранятся в `self._meta` (iid → кортеж),
    чтобы не парсить строки и не зависеть от «формата» подписи.
    """

    def __init__(self, root: tk.Tk, bank: QuestionBank):
        self.root = root
        self.bank = bank
        self._meta: dict[str, tuple] = {}
        self._current_cell: tuple[str, int] | None = None

        root.title(f"Редактор базы — {bank.path}")
        root.geometry("1100x700")
        root.minsize(800, 500)

        self._build_toolbar()
        self._build_main()
        self._build_status()

        self._refresh_tree()
        self._clear_detail()

    # ---------- Сборка окна ----------

    def _build_toolbar(self):
        bar = tk.Frame(self.root)
        bar.pack(fill="x", padx=6, pady=4)

        tk.Button(bar, text="＋ Тема",   command=self._add_theme).pack(side="left")
        tk.Button(bar, text="＋ Вопрос", command=self._add_question).pack(side="left", padx=4)
        tk.Button(bar, text="✕ Удалить", command=self._delete_selected).pack(side="left")
        tk.Button(bar, text="💾 Сохранить", command=self._save).pack(side="left", padx=4)
        tk.Button(bar, text="⟳ Обновить", command=self._reload).pack(side="left")

        self.count_label = tk.Label(bar, text="")
        self.count_label.pack(side="right")

    def _build_main(self):
        paned = ttk.PanedWindow(self.root, orient="horizontal")
        paned.pack(fill="both", expand=True, padx=6, pady=4)

        # --- Левая панель: дерево ---
        left = ttk.Frame(paned)
        paned.add(left, weight=1)

        self.tree = ttk.Treeview(left, show="tree", selectmode="browse")
        self.tree.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        sb.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        # --- Правая панель: детали ---
        self.detail = ttk.Frame(paned)
        paned.add(self.detail, weight=2)

        self._build_theme_detail()
        self._build_cell_detail()

    def _build_theme_detail(self):
        self.theme_frame = ttk.LabelFrame(self.detail, text="Тема")

        ttk.Label(self.theme_frame, text="Название:").grid(
            row=0, column=0, sticky="w", padx=6, pady=6)
        self.theme_name_var = tk.StringVar()
        ttk.Entry(self.theme_frame, textvariable=self.theme_name_var,
                  width=40).grid(row=0, column=1, sticky="we", padx=6, pady=6)
        ttk.Button(self.theme_frame, text="Переименовать",
                   command=self._rename_theme).grid(row=0, column=2, padx=6)

        self.theme_frame.columnconfigure(1, weight=1)

    def _build_cell_detail(self):
        self.cell_frame = ttk.LabelFrame(self.detail, text="Вопрос")

        ttk.Label(self.cell_frame, text="Стоимость:").grid(
            row=0, column=0, sticky="w", padx=6, pady=6)
        self.value_var = tk.StringVar()
        ttk.Entry(self.cell_frame, textvariable=self.value_var,
                  width=10).grid(row=0, column=1, sticky="w", padx=6, pady=6)

        ttk.Label(self.cell_frame, text="Вопрос:").grid(
            row=1, column=0, sticky="nw", padx=6, pady=6)
        self.question_text = tk.Text(self.cell_frame, height=5, width=60, wrap="word")
        self.question_text.grid(row=1, column=1, columnspan=2, sticky="we",
                                padx=6, pady=6)

        ttk.Label(self.cell_frame, text="Ответ:").grid(
            row=2, column=0, sticky="nw", padx=6, pady=6)
        self.answer_text = tk.Text(self.cell_frame, height=3, width=60, wrap="word")
        self.answer_text.grid(row=2, column=1, columnspan=2, sticky="we",
                              padx=6, pady=6)

        ttk.Button(self.cell_frame, text="Применить изменения",
                   command=self._apply_cell_changes).grid(
                       row=3, column=1, columnspan=2, sticky="e",
                       padx=6, pady=8)

        self.cell_frame.columnconfigure(1, weight=1)

    def _build_status(self):
        self.status_var = tk.StringVar(value="Готово.")
        tk.Label(self.root, textvariable=self.status_var, anchor="w",
                 relief="sunken", bg="#eee").pack(fill="x", side="bottom")

    # ---------- Дерево ----------

    def _refresh_tree(self, prefer: tuple | None = None):
        """Перестроить дерево, по возможности сохранив выделение.

        `prefer` — желаемый ключ выделения:
            ("theme", name) или ("cell", theme_name, value).
        Если None — берётся текущее выделение.
        """
        if prefer is None:
            sel = self.tree.selection()
            if sel:
                prefer = self._meta.get(sel[0])

        self._meta = {}
        self.tree.delete(*self.tree.get_children())

        for t in self.bank.themes:
            tid = self.tree.insert("", "end", text=t.name, open=True)
            self._meta[tid] = ("theme", t.name)
            for c in t.cells:
                short = (c.question[:50] + "…") if len(c.question) > 50 else c.question
                text = f"{c.value}  —  {short or '(без текста)'}"
                cid = self.tree.insert(tid, "end", text=text)
                self._meta[cid] = ("cell", t.name, c.value)

        total_cells = sum(len(t.cells) for t in self.bank.themes)
        self.count_label.config(
            text=f"Тем: {len(self.bank.themes)}  |  Вопросов: {total_cells}")

        if prefer is not None:
            for iid, meta in self._meta.items():
                if meta == prefer:
                    self.tree.selection_set(iid)
                    self.tree.see(iid)
                    break

    def _on_select(self, _event=None):
        sel = self.tree.selection()
        if not sel:
            self._clear_detail()
            return
        meta = self._meta.get(sel[0])
        if not meta:
            return
        if meta[0] == "theme":
            self._show_theme_detail(meta[1])
        elif meta[0] == "cell":
            self._show_cell_detail(meta[1], meta[2])

    def _clear_detail(self):
        self._current_cell = None
        self.theme_frame.pack_forget()
        self.cell_frame.pack_forget()

    def _show_theme_detail(self, theme_name: str):
        self._clear_detail()
        try:
            theme = self.bank.get_theme(theme_name)
        except BankError:
            return
        self.theme_name_var.set(theme.name)
        self.theme_frame.pack(fill="x", padx=4, pady=4)

    def _show_cell_detail(self, theme_name: str, value: int):
        self._clear_detail()
        try:
            cell = self.bank.get_cell(theme_name, value)
        except BankError:
            return
        self._current_cell = (theme_name, value)
        self.value_var.set(str(cell.value))
        self.question_text.delete("1.0", "end")
        self.question_text.insert("1.0", cell.question)
        self.answer_text.delete("1.0", "end")
        self.answer_text.insert("1.0", cell.answer)
        self.cell_frame.pack(fill="both", expand=True, padx=4, pady=4)

    # ---------- Действия ----------

    def _add_theme(self):
        name = simpledialog.askstring("Новая тема", "Название темы:",
                                      parent=self.root)
        if not name:
            return
        raw = simpledialog.askstring(
            "Новая тема",
            "Стоимости через запятую (пусто — 100,200,300,400,500):",
            parent=self.root,
        )
        if raw is None:
            return
        if not raw.strip():
            values = [100, 200, 300, 400, 500]
        else:
            try:
                values = [int(v) for v in raw.replace(" ", ",").split(",")
                          if v.strip()]
            except ValueError:
                messagebox.showerror("Ошибка",
                                     "Некорректный список стоимостей.")
                return
        try:
            self.bank.add_theme(name, values)
        except BankError as e:
            messagebox.showerror("Ошибка", str(e))
            return
        self._autosave()
        self._refresh_tree(prefer=("theme", name))
        self.status_var.set(f"Тема «{name}» добавлена")

    def _add_question(self):
        if not self.bank.themes:
            messagebox.showinfo("Нет тем", "Сначала добавьте тему.")
            return

        default_theme = None
        sel = self.tree.selection()
        if sel:
            meta = self._meta.get(sel[0])
            if meta:
                default_theme = meta[1]      # работает и для темы, и для ячейки

        dlg = _QuestionDialog(self.root, self.bank.themes, default_theme)
        if not dlg.result:
            return
        theme_name, value, question, answer = dlg.result

        try:
            self.bank.add_cell(theme_name, value, question, answer)
        except BankError as e:
            messagebox.showerror("Ошибка", str(e))
            return
        self._autosave()
        self._refresh_tree(prefer=("cell", theme_name, value))
        self.status_var.set(f"Вопрос «{theme_name} / {value}» добавлен")

    def _rename_theme(self):
        sel = self.tree.selection()
        if not sel:
            return
        meta = self._meta.get(sel[0])
        if not meta or meta[0] != "theme":
            return
        old_name = meta[1]
        new_name = self.theme_name_var.get().strip()
        if not new_name or new_name == old_name:
            return
        try:
            self.bank.rename_theme(old_name, new_name)
        except BankError as e:
            messagebox.showerror("Ошибка", str(e))
            return
        self._autosave()
        self._refresh_tree(prefer=("theme", new_name))
        self.status_var.set(f"Тема «{old_name}» → «{new_name}»")

    def _apply_cell_changes(self):
        if self._current_cell is None:
            return
        theme_name, old_value = self._current_cell

        try:
            new_value = int(self.value_var.get())
        except ValueError:
            messagebox.showerror("Ошибка",
                                 "Стоимость должна быть целым числом.")
            return

        q = self.question_text.get("1.0", "end").rstrip("\n")
        a = self.answer_text.get("1.0", "end").rstrip("\n")

        try:
            cell = self.bank.edit_cell(
                theme_name, old_value,
                new_value=new_value if new_value != old_value else None,
                new_question=q, new_answer=a,
            )
        except BankError as e:
            messagebox.showerror("Ошибка", str(e))
            return

        self._current_cell = (theme_name, cell.value)
        self._autosave()
        self._refresh_tree(prefer=("cell", theme_name, cell.value))
        self.status_var.set(f"Сохранено: {theme_name} / {cell.value}")

    def _delete_selected(self):
        sel = self.tree.selection()
        if not sel:
            return
        meta = self._meta.get(sel[0])
        if not meta:
            return

        if meta[0] == "theme":
            name = meta[1]
            if not messagebox.askyesno(
                "Удалить тему?",
                f"Удалить тему «{name}» со всеми вопросами?",
                parent=self.root,
            ):
                return
            self.bank.remove_theme(name)
            msg = f"Тема «{name}» удалена"

        elif meta[0] == "cell":
            theme_name, value = meta[1], meta[2]
            if not messagebox.askyesno(
                "Удалить вопрос?",
                f"Удалить вопрос {theme_name} / {value}?",
                parent=self.root,
            ):
                return
            self.bank.remove_cell(theme_name, value)
            msg = f"Вопрос {theme_name} / {value} удалён"
        else:
            return

        self._autosave()
        self._refresh_tree()
        self._clear_detail()
        self.status_var.set(msg)

    def _reload(self):
        try:
            self.bank.load()
        except Exception as e:
            messagebox.showerror("Ошибка загрузки", str(e))
            return
        self._refresh_tree()
        self._clear_detail()
        self.status_var.set("База перезагружена с диска.")

    def _save(self):
        try:
            self.bank.save()
        except OSError as e:
            messagebox.showerror("Ошибка сохранения", str(e))
            return
        self.status_var.set("Сохранено.")

    def _autosave(self):
        try:
            self.bank.save()
        except OSError as e:
            messagebox.showerror("Ошибка сохранения", str(e))


# ==================================================================
#  Точка входа
# ==================================================================

def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    path = Path(argv[0]) if argv else Path("data/bank.json")

    root = tk.Tk()
    try:
        bank = QuestionBank(path)
    except Exception as e:
        messagebox.showerror("Ошибка", f"Не удалось загрузить базу:\n{e}")
        return 1

    BankEditorGUI(root, bank)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())