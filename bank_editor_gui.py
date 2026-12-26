"""Графический редактор базы вопросов (tkinter)."""
from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path
from typing import Dict, Any, Optional
from tkinter import filedialog, messagebox, simpledialog, ttk

from question_bank import BankError, QuestionBank, Theme
from modifiers import REGISTRY


# ======================================================================
#  Диалог «Новый вопрос»
# ======================================================================

class _QuestionDialog(simpledialog.Dialog):
    """Ввод нового вопроса: тема + стоимость + кот в мешке + текст + ответ."""

    def __init__(self, parent, themes: list, default_theme: Optional[str]):
        self.themes = themes
        self.default_theme = default_theme
        self.result: Optional[tuple] = None
        super().__init__(parent, "Новый вопрос")

    def body(self, master):
        ttk.Label(master, text="Тема:").grid(row=0, column=0, sticky="w", pady=2)
        self.theme_var = tk.StringVar()
        cb = ttk.Combobox(
            master, textvariable=self.theme_var,
            values=[t.name for t in self.themes],
            state="readonly", width=30,
        )
        cb.grid(row=0, column=1, columnspan=2, sticky="w", pady=2)
        if self.default_theme and self.default_theme in [t.name for t in self.themes]:
            self.theme_var.set(self.default_theme)
        elif self.themes:
            cb.current(0)

        ttk.Label(master, text="Стоимость:").grid(row=1, column=0, sticky="w", pady=2)
        self.value_var = tk.StringVar(value="100")
        self.value_entry = ttk.Entry(master, textvariable=self.value_var, width=10)
        self.value_entry.grid(row=1, column=1, sticky="w", pady=2)

        self.cat_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(master, text="Кот в мешке",
                        variable=self.cat_var).grid(row=1, column=2,
                                                     sticky="w", padx=10)

        ttk.Label(master, text="Вопрос:").grid(row=2, column=0, sticky="nw", pady=2)
        self.question_text = tk.Text(master, height=5, width=55, wrap="word")
        self.question_text.grid(row=2, column=1, columnspan=2,
                                sticky="we", pady=2)

        ttk.Label(master, text="Ответ:").grid(row=3, column=0, sticky="nw", pady=2)
        self.answer_text = tk.Text(master, height=3, width=55, wrap="word")
        self.answer_text.grid(row=3, column=1, columnspan=2,
                              sticky="we", pady=2)

        return self.value_entry   # ← виджет, а не StringVar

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
            bool(self.cat_var.get()),
        )


# ======================================================================
#  Стартовый диалог «выбрать / создать файл базы»
# ======================================================================

def _ask_file_path() -> Optional[Path]:
    """Отдельное Tk-окно для выбора или создания файла банка.

    Возвращает Path к выбранному/созданному файлу или None при отмене.

    Используется собственный tk.Tk() (не Toplevel над скрытым root) —
    такой диалог гарантированно показывается на любом оконном
    менеджере, включая X11 без композитора и Wayland.
    """
    root = tk.Tk()
    root.title("Редактор базы вопросов")
    root.geometry("460x300")
    root.resizable(False, False)

    result: list = [None]

    tk.Label(root, text="Редактор базы вопросов",
             font=("Arial", 16, "bold")).pack(pady=(25, 8))
    tk.Label(root, text="Выберите действие:",
             font=("Arial", 11), fg="#7f8c8d").pack()

    btn_frame = tk.Frame(root)
    btn_frame.pack(pady=25)

    def do_open() -> None:
        path = filedialog.askopenfilename(
            parent=root,
            title="Открыть базу вопросов",
            filetypes=[("JSON", "*.json"), ("Все файлы", "*.*")],
        )
        if path:
            result[0] = Path(path)
            root.quit()

    def do_create() -> None:
        path = filedialog.asksaveasfilename(
            parent=root,
            title="Создать новую базу вопросов",
            defaultextension=".json",
            initialfile="bank.json",
            filetypes=[("JSON", "*.json"), ("Все файлы", "*.*")],
        )
        if path:
            target = Path(path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text('{"themes": []}', encoding="utf-8")
            result[0] = target
            root.quit()

    def do_cancel() -> None:
        root.quit()

    tk.Button(btn_frame, text="Открыть существующую",
              font=("Arial", 12), width=24, height=2,
              command=do_open).pack(pady=5)
    tk.Button(btn_frame, text="Создать новую",
              font=("Arial", 12), width=24, height=2,
              command=do_create).pack(pady=5)
    tk.Button(btn_frame, text="Выход",
              font=("Arial", 12), width=24, height=2,
              command=do_cancel).pack(pady=5)

    root.protocol("WM_DELETE_WINDOW", do_cancel)
    root.mainloop()

    try:
        root.destroy()
    except tk.TclError:
        pass

    return result[0]


# ======================================================================
#  Основное окно редактора
# ======================================================================

class BankEditorGUI:
    """Мастер-деталь: дерево тем/вопросов слева, форма редактирования справа.

    Метаданные элементов дерева хранятся в `self._meta` (iid → кортеж),
    чтобы не парсить строки и не зависеть от «формата» подписи.
    """

    def __init__(self, root: tk.Tk, bank: QuestionBank):
        self.root = root
        self.bank = bank
        self._meta: dict = {}
        self._label_to_type = {cls.label: key for key, cls in REGISTRY.items()}
        self._current_cell: Optional[tuple] = None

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

        tk.Button(bar, text="+ Тема",   command=self._add_theme).pack(side="left")
        tk.Button(bar, text="+ Вопрос", command=self._add_question).pack(side="left", padx=4)
        tk.Button(bar, text="X Удалить", command=self._delete_selected).pack(side="left")
        tk.Button(bar, text="Сохранить", command=self._save).pack(side="left", padx=4)
        tk.Button(bar, text="Обновить", command=self._reload).pack(side="left")
        tk.Button(bar, text="Папка с картинками…", command=self._choose_images_dir).pack(side="left", padx=4)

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

        # row 0: стоимость + кот в мешке
        ttk.Label(self.cell_frame, text="Стоимость:").grid(
            row=0, column=0, sticky="w", padx=6, pady=6)
        self.value_var = tk.StringVar()
        ttk.Entry(self.cell_frame, textvariable=self.value_var,
                width=10).grid(row=0, column=1, sticky="w", padx=6, pady=6)

        self.cat_var = tk.BooleanVar(value=False)
        self.cat_check = ttk.Checkbutton(
            self.cell_frame, text="Кот в мешке", variable=self.cat_var)
        self.cat_check.grid(row=0, column=2, sticky="w", padx=6, pady=6)

        # row 1: вопрос
        ttk.Label(self.cell_frame, text="Вопрос:").grid(
            row=1, column=0, sticky="nw", padx=6, pady=6)
        self.question_text = tk.Text(self.cell_frame, height=5, width=60, wrap="word")
        self.question_text.grid(row=1, column=1, columnspan=2, sticky="we",
                                padx=6, pady=6)

        # row 2: ответ
        ttk.Label(self.cell_frame, text="Ответ:").grid(
            row=2, column=0, sticky="nw", padx=6, pady=6)
        self.answer_text = tk.Text(self.cell_frame, height=3, width=60, wrap="word")
        self.answer_text.grid(row=2, column=1, columnspan=2, sticky="we",
                            padx=6, pady=6)

        # row 3: КАРТИНКА
        ttk.Label(self.cell_frame, text="Картинка:").grid(
            row=3, column=0, sticky="w", padx=6, pady=6)
        self.image_var = tk.StringVar()
        ttk.Entry(self.cell_frame, textvariable=self.image_var,
                width=45).grid(row=3, column=1, sticky="we", padx=6, pady=6)
        ttk.Button(self.cell_frame, text="Обзор…",
                command=self._choose_image).grid(row=3, column=2, padx=6)

        # row 4: модификатор
        ttk.Label(self.cell_frame, text="Модификатор:").grid(
            row=4, column=0, sticky="w", padx=6, pady=(10, 6))
        self.modifier_var = tk.StringVar(value="(нет)")
        self.modifier_combo = ttk.Combobox(
            self.cell_frame, textvariable=self.modifier_var,
            values=["(нет)"] + [cls.label for cls in REGISTRY.values()],
            state="readonly", width=40,
        )
        self.modifier_combo.grid(row=4, column=1, columnspan=2, sticky="w",
                                padx=6, pady=(10, 6))
        self.modifier_combo.bind("<<ComboboxSelected>>", self._on_modifier_change)

        # row 5: N (скрыто, если не нужно)
        self.modifier_amount_label = ttk.Label(self.cell_frame, text="N:")
        self.modifier_amount_var = tk.StringVar(value="100")
        self.modifier_amount_entry = ttk.Entry(
            self.cell_frame, textvariable=self.modifier_amount_var, width=10)

        # row 6: кнопка
        ttk.Button(self.cell_frame, text="Применить изменения",
                command=self._apply_cell_changes).grid(
                    row=6, column=1, columnspan=2, sticky="e",
                    padx=6, pady=8)

        self.cell_frame.columnconfigure(1, weight=1)

    def _choose_images_dir(self) -> None:
        path = filedialog.askdirectory(
            parent=self.root,
            title="Папка с картинками",
        )
        if not path:
            return
        self.bank.images_dir = Path(path)
        self._autosave()
        self.status_var.set(f"Папка с картинками: {path}")

    def _choose_image(self) -> None:
        """Открыть диалог выбора файла и положить путь в поле «Картинка»."""
        initial_dir = None
        if getattr(self.bank, "images_dir", None) is not None:
            initial_dir = str(self.bank.images_dir)

        path = filedialog.askopenfilename(
            parent=self.root,
            title="Выберите картинку",
            initialdir=initial_dir,
            filetypes=[
                ("Изображения", "*.png *.jpg *.jpeg *.gif *.bmp"),
                ("Все файлы", "*.*"),
            ],
        )
        if not path:
            return

        # Если у банка задана images_dir — сохраняем ОТНОСИТЕЛЬНО неё
        images_dir = getattr(self.bank, "images_dir", None)
        if images_dir is not None:
            try:
                rel = Path(path).resolve().relative_to(
                    Path(images_dir).resolve()
                )
                self.image_var.set(str(rel).replace("\\", "/"))
                return
            except ValueError:
                pass

        self.image_var.set(path)

    def _on_modifier_change(self, _event=None):
        """Реагирует на смену типа модификатора.

        - Показывает/скрывает поле «N» в зависимости от того, нужен ли amount.
        - Модификатор и «кот в мешке» несовместимы: при выборе модификатора
        чекбокс «Кот в мешке» снимается и блокируется.
        """
        label = self.modifier_var.get()
        mtype = self._label_to_type.get(label)

        if mtype is None:
            # (нет) — модификатора нет
            self.modifier_amount_label.grid_remove()
            self.modifier_amount_entry.grid_remove()
            return

        params = REGISTRY[mtype].params
        if "amount" in params:
            self.modifier_amount_label.grid(
                row=4, column=0, sticky="w", padx=6, pady=6)
            self.modifier_amount_entry.grid(
                row=4, column=1, sticky="w", padx=6, pady=6)
        else:
            self.modifier_amount_label.grid_remove()
            self.modifier_amount_entry.grid_remove()

    def _build_status(self):
        self.status_var = tk.StringVar(value="Готово.")
        tk.Label(self.root, textvariable=self.status_var, anchor="w",
                 relief="sunken", bg="#eee").pack(fill="x", side="bottom")

    # ---------- Дерево ----------

    def _refresh_tree(self, prefer=None):
        """Перестроить дерево, по возможности сохранив выделение."""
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
                prefix = ""
                if getattr(c, "modifier", None) is not None:
                    prefix = "M "
                elif getattr(c, "image", None):
                    prefix = "I "
                elif getattr(c, "cat_in_bag", False):
                    prefix = "★ "
                text = f"{prefix}{c.value}  —  {short or '(без текста)'}"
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
        self.cat_var.set(bool(getattr(cell, "cat_in_bag", False)))

        # модификатор
        if cell.modifier is not None:
            mtype = cell.modifier.get("type")
            if mtype in REGISTRY:
                self.modifier_var.set(REGISTRY[mtype].label)
            else:
                self.modifier_var.set("(нет)")
            amount = cell.modifier.get("amount", "")
            self.modifier_amount_var.set(str(amount) if amount != "" else "100")
        else:
            self.modifier_var.set("(нет)")
            self.modifier_amount_var.set("100")

        self.image_var.set(getattr(cell, "image", None) or "")

        self.question_text.delete("1.0", "end")
        self.question_text.insert("1.0", cell.question)
        self.answer_text.delete("1.0", "end")
        self.answer_text.insert("1.0", cell.answer)

        self.cell_frame.pack(fill="both", expand=True, padx=4, pady=4)
        self._on_modifier_change()   # выставить видимость полей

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
                default_theme = meta[1]

        dlg = _QuestionDialog(self.root, self.bank.themes, default_theme)
        if not dlg.result:
            return
        theme_name, value, question, answer, cat_in_bag = dlg.result

        try:
            self.bank.add_cell(theme_name, value, question, answer)
        except BankError as e:
            messagebox.showerror("Ошибка", str(e))
            return

        cell = self.bank.get_cell(theme_name, value)
        if hasattr(cell, "cat_in_bag"):
            cell.cat_in_bag = cat_in_bag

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
        cat_in_bag = bool(self.cat_var.get())
        image = self.image_var.get().strip()

        # собрать modifier dict
        label = self.modifier_var.get()
        mtype = self._label_to_type.get(label)
        
        modifier: Optional[Dict[str, Any]] = None
        if mtype is not None:
            modifier = {"type": mtype}
            if "amount" in REGISTRY[mtype].params:
                try:
                    amount = int(self.modifier_amount_var.get())
                except ValueError:
                    messagebox.showerror("Ошибка", "N должно быть целым числом.")
                    return
                modifier["amount"] = amount

        try:
            cell = self.bank.edit_cell(
                theme_name, old_value,
                new_value=new_value if new_value != old_value else None,
                new_question=q, new_answer=a,
                new_cat_in_bag=cat_in_bag,
                new_image=image,
            )
            self.bank.set_cell_modifier(theme_name, cell.value, modifier)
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


# ======================================================================
#  Точка входа
# ======================================================================

def main(argv: Optional[list] = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]

    forced_path: Optional[Path] = Path(argv[0]) if argv else None

    bank: Optional[QuestionBank] = None
    while bank is None:
        if forced_path is not None:
            bank_path = forced_path
            forced_path = None
        else:
            bank_path = _ask_file_path()
            if bank_path is None:
                return 0

        try:
            bank = QuestionBank(bank_path)
        except Exception as e:
            messagebox.showerror(
                "Ошибка загрузки",
                f"Не удалось загрузить базу {bank_path}:\n{e}\n\n"
                f"Выберите другой файл.",
            )

    root = tk.Tk()
    BankEditorGUI(root, bank)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())