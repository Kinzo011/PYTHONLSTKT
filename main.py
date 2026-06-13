
from __future__ import annotations

import tkinter as tk
from datetime import date
from tkinter import messagebox, ttk
from typing import Optional

from database import (
    GRADE_TYPES,
    ROLES,
    AuthError,
    Database,
    JournalError,
    User,
    ValidationError,
)

APP_TITLE = "Журнал успеваемости студентов"
APP_VERSION = "1.0.0"


class LoginWindow(tk.Toplevel):

    def __init__(self, master: tk.Tk, db: Database):
        super().__init__(master)
        self.db = db
        self.user: Optional[User] = None
        self.title("Авторизация")
        self.resizable(False, False)
        self.configure(padx=24, pady=20)
        self.grab_set()

        ttk.Label(self, text=APP_TITLE, font=("Segoe UI", 14, "bold")).grid(
            row=0, column=0, columnspan=2, pady=(0, 16)
        )
        ttk.Label(self, text="Логин:").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Label(self, text="Пароль:").grid(row=2, column=0, sticky="w", pady=4)

        self.var_login = tk.StringVar(value="admin")
        self.var_pass = tk.StringVar()
        self.ent_login = ttk.Entry(self, textvariable=self.var_login, width=26)
        self.ent_pass = ttk.Entry(self, textvariable=self.var_pass, show="•", width=26)
        self.ent_login.grid(row=1, column=1, pady=4)
        self.ent_pass.grid(row=2, column=1, pady=4)

        btn = ttk.Button(self, text="Войти", command=self.on_login)
        btn.grid(row=3, column=0, columnspan=2, pady=(16, 0), sticky="ew")
        ttk.Label(
            self, text="По умолчанию: admin / admin", foreground="#888"
        ).grid(row=4, column=0, columnspan=2, pady=(10, 0))

        self.bind("<Return>", lambda _e: self.on_login())
        self.ent_pass.focus_set()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def on_login(self) -> None:
        try:
            self.user = self.db.authenticate(self.var_login.get(), self.var_pass.get())
            self.destroy()
        except AuthError as exc:
            messagebox.showerror("Ошибка входа", str(exc), parent=self)
            self.var_pass.set("")

    def _on_close(self) -> None:
        self.user = None
        self.destroy()


class MainApp(tk.Tk):
    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self.current_user: Optional[User] = None
        self.title(APP_TITLE)
        self.geometry("960x620")
        self.minsize(820, 540)

        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("Treeview", rowheight=24)
        style.configure("Header.TLabel", font=("Segoe UI", 11, "bold"))


        self.withdraw()
        self.after(50, self.show_login)


    def show_login(self) -> None:
        login = LoginWindow(self, self.db)
        self.wait_window(login)
        if login.user is None:
            self.destroy()
            return
        self.current_user = login.user
        self.deiconify()
        self.build_ui()


    def build_ui(self) -> None:
        toolbar = ttk.Frame(self, padding=(10, 6))
        toolbar.pack(side="top", fill="x")
        ttk.Label(
            toolbar,
            text=f"Пользователь: {self.current_user.full_name or self.current_user.username} "
            f"({self.current_user.role})",
            style="Header.TLabel",
        ).pack(side="left")
        ttk.Button(toolbar, text="Выход", command=self.logout).pack(side="right")

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=8)

        self.tab_students = StudentsTab(self.notebook, self.db)
        self.tab_subjects = SubjectsTab(self.notebook, self.db)
        self.tab_grades = GradesTab(self.notebook, self.db)
        self.tab_stats = StatsTab(self.notebook, self.db)

        self.notebook.add(self.tab_students, text="Студенты")
        self.notebook.add(self.tab_subjects, text="Предметы")
        self.notebook.add(self.tab_grades, text="Оценки")
        self.notebook.add(self.tab_stats, text="Статистика")

        if self.current_user.role == "admin":
            self.tab_users = UsersTab(self.notebook, self.db)
            self.notebook.add(self.tab_users, text="Пользователи")

        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

    def _on_tab_changed(self, _event=None) -> None:
        current = self.notebook.nametowidget(self.notebook.select())
        if hasattr(current, "refresh"):
            current.refresh()

    def logout(self) -> None:
        if messagebox.askyesno("Выход", "Завершить сеанс?"):
            self.destroy()


class StudentsTab(ttk.Frame):
    def __init__(self, master, db: Database):
        super().__init__(master, padding=8)
        self.db = db
        self._build()
        self.refresh()

    def _build(self) -> None:
        top = ttk.Frame(self)
        top.pack(fill="x", pady=(0, 6))
        ttk.Label(top, text="Поиск:").pack(side="left")
        self.var_search = tk.StringVar()
        ent = ttk.Entry(top, textvariable=self.var_search, width=24)
        ent.pack(side="left", padx=4)
        ent.bind("<KeyRelease>", lambda _e: self.refresh())
        ttk.Label(top, text="Группа:").pack(side="left", padx=(12, 2))
        self.var_group = tk.StringVar(value="Все")
        self.cb_group = ttk.Combobox(top, textvariable=self.var_group, state="readonly", width=14)
        self.cb_group.pack(side="left")
        self.cb_group.bind("<<ComboboxSelected>>", lambda _e: self.refresh())

        ttk.Button(top, text="Добавить", command=self.add_student).pack(side="right", padx=2)
        ttk.Button(top, text="Изменить", command=self.edit_student).pack(side="right", padx=2)
        ttk.Button(top, text="Удалить", command=self.delete_student).pack(side="right", padx=2)
        ttk.Button(top, text="Группы…", command=self.manage_groups).pack(side="right", padx=2)

        cols = ("id", "name", "group", "email", "year", "avg")
        self.tree = ttk.Treeview(self, columns=cols, show="headings")
        headers = {
            "id": ("ID", 40), "name": ("ФИО", 260), "group": ("Группа", 90),
            "email": ("Email", 180), "year": ("Год", 60), "avg": ("Ср. балл", 80),
        }
        for c, (txt, w) in headers.items():
            self.tree.heading(c, text=txt)
            self.tree.column(c, width=w, anchor="center" if c in ("id", "year", "avg") else "w")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda _e: self.edit_student())

    def _group_map(self) -> dict[str, int]:
        return {g.name: g.id for g in self.db.list_groups()}

    def refresh(self) -> None:
        groups = self.db.list_groups()
        self.cb_group["values"] = ["Все"] + [g.name for g in groups]
        gmap = {g.name: g.id for g in groups}
        gid = gmap.get(self.var_group.get())
        for row in self.tree.get_children():
            self.tree.delete(row)
        for s in self.db.list_students(group_id=gid, search=self.var_search.get().strip()):
            avg = self.db.student_average(s.id)
            self.tree.insert(
                "", "end", iid=str(s.id),
                values=(s.id, s.full_name, s.group_name or "—", s.email or "—",
                        s.enrollment_year or "—", avg if avg is not None else "—"),
            )

    def _selected_id(self) -> Optional[int]:
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def add_student(self) -> None:
        StudentDialog(self, self.db, on_save=self.refresh)

    def edit_student(self) -> None:
        sid = self._selected_id()
        if sid is None:
            messagebox.showinfo("Инфо", "Выберите студента.", parent=self)
            return
        StudentDialog(self, self.db, student=self.db.get_student(sid), on_save=self.refresh)

    def delete_student(self) -> None:
        sid = self._selected_id()
        if sid is None:
            messagebox.showinfo("Инфо", "Выберите студента.", parent=self)
            return
        if messagebox.askyesno("Удаление", "Удалить студента и все его оценки?", parent=self):
            self.db.delete_student(sid)
            self.refresh()

    def manage_groups(self) -> None:
        GroupsDialog(self, self.db, on_save=self.refresh)


class StudentDialog(tk.Toplevel):

    def __init__(self, master, db: Database, student=None, on_save=None):
        super().__init__(master)
        self.db = db
        self.student = student
        self.on_save = on_save
        self.title("Студент")
        self.resizable(False, False)
        self.configure(padx=18, pady=14)
        self.grab_set()

        self.var_name = tk.StringVar(value=student.full_name if student else "")
        self.var_email = tk.StringVar(value=student.email if student else "")
        self.var_year = tk.StringVar(value=str(student.enrollment_year) if student and student.enrollment_year else "")
        self.var_group = tk.StringVar()

        groups = db.list_groups()
        self.group_map = {g.name: g.id for g in groups}
        names = ["— без группы —"] + [g.name for g in groups]

        rows = [("ФИО:", self.var_name), ("Email:", self.var_email), ("Год поступления:", self.var_year)]
        for i, (label, var) in enumerate(rows):
            ttk.Label(self, text=label).grid(row=i, column=0, sticky="w", pady=4)
            ttk.Entry(self, textvariable=var, width=30).grid(row=i, column=1, pady=4)

        ttk.Label(self, text="Группа:").grid(row=3, column=0, sticky="w", pady=4)
        self.cb = ttk.Combobox(self, textvariable=self.var_group, values=names, state="readonly", width=28)
        self.cb.grid(row=3, column=1, pady=4)
        if student and student.group_name:
            self.var_group.set(student.group_name)
        else:
            self.cb.current(0)

        btns = ttk.Frame(self)
        btns.grid(row=4, column=0, columnspan=2, pady=(14, 0), sticky="ew")
        ttk.Button(btns, text="Сохранить", command=self.save).pack(side="right", padx=4)
        ttk.Button(btns, text="Отмена", command=self.destroy).pack(side="right")

    def save(self) -> None:
        year = self.var_year.get().strip()
        year_val = int(year) if year.isdigit() else None
        gid = self.group_map.get(self.var_group.get())
        try:
            if self.student:
                self.db.update_student(self.student.id, self.var_name.get(), gid,
                                       self.var_email.get(), year_val)
            else:
                self.db.add_student(self.var_name.get(), gid, self.var_email.get(), year_val)
        except JournalError as exc:
            messagebox.showerror("Ошибка", str(exc), parent=self)
            return
        if self.on_save:
            self.on_save()
        self.destroy()


class GroupsDialog(tk.Toplevel):

    def __init__(self, master, db: Database, on_save=None):
        super().__init__(master)
        self.db = db
        self.on_save = on_save
        self.title("Группы")
        self.configure(padx=16, pady=12)
        self.grab_set()

        self.lb = tk.Listbox(self, width=28, height=10)
        self.lb.grid(row=0, column=0, columnspan=2, pady=(0, 8))
        self.var_new = tk.StringVar()
        ttk.Entry(self, textvariable=self.var_new, width=20).grid(row=1, column=0, sticky="w")
        ttk.Button(self, text="Добавить", command=self.add).grid(row=1, column=1, sticky="e")
        ttk.Button(self, text="Удалить выбранную", command=self.delete).grid(
            row=2, column=0, columnspan=2, pady=(8, 0), sticky="ew"
        )
        self.refresh()

    def refresh(self) -> None:
        self.lb.delete(0, "end")
        self.groups = self.db.list_groups()
        for g in self.groups:
            self.lb.insert("end", g.name)

    def add(self) -> None:
        try:
            self.db.add_group(self.var_new.get())
        except JournalError as exc:
            messagebox.showerror("Ошибка", str(exc), parent=self)
            return
        self.var_new.set("")
        self.refresh()
        if self.on_save:
            self.on_save()

    def delete(self) -> None:
        sel = self.lb.curselection()
        if not sel:
            return
        self.db.delete_group(self.groups[sel[0]].id)
        self.refresh()
        if self.on_save:
            self.on_save()


class SubjectsTab(ttk.Frame):
    def __init__(self, master, db: Database):
        super().__init__(master, padding=8)
        self.db = db
        self._build()
        self.refresh()

    def _build(self) -> None:
        top = ttk.Frame(self)
        top.pack(fill="x", pady=(0, 6))
        ttk.Label(top, text="Справочник предметов", style="Header.TLabel").pack(side="left")
        ttk.Button(top, text="Добавить", command=self.add).pack(side="right", padx=2)
        ttk.Button(top, text="Изменить", command=self.edit).pack(side="right", padx=2)
        ttk.Button(top, text="Удалить", command=self.delete).pack(side="right", padx=2)

        cols = ("id", "name", "teacher", "avg")
        self.tree = ttk.Treeview(self, columns=cols, show="headings")
        for c, (txt, w) in {
            "id": ("ID", 40), "name": ("Предмет", 280),
            "teacher": ("Преподаватель", 240), "avg": ("Ср. балл", 90),
        }.items():
            self.tree.heading(c, text=txt)
            self.tree.column(c, width=w, anchor="center" if c in ("id", "avg") else "w")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda _e: self.edit())

    def refresh(self) -> None:
        for row in self.tree.get_children():
            self.tree.delete(row)
        for s in self.db.list_subjects():
            avg = self.db.subject_average(s.id)
            self.tree.insert("", "end", iid=str(s.id),
                             values=(s.id, s.name, s.teacher or "—",
                                     avg if avg is not None else "—"))

    def _selected_id(self) -> Optional[int]:
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def add(self) -> None:
        SubjectDialog(self, self.db, on_save=self.refresh)

    def edit(self) -> None:
        sid = self._selected_id()
        if sid is None:
            return
        vals = self.tree.item(str(sid))["values"]
        SubjectDialog(self, self.db, subject_id=sid, name=vals[1],
                      teacher="" if vals[2] == "—" else vals[2], on_save=self.refresh)

    def delete(self) -> None:
        sid = self._selected_id()
        if sid is None:
            return
        if messagebox.askyesno("Удаление", "Удалить предмет и связанные оценки?", parent=self):
            self.db.delete_subject(sid)
            self.refresh()


class SubjectDialog(tk.Toplevel):
    def __init__(self, master, db: Database, subject_id=None, name="", teacher="", on_save=None):
        super().__init__(master)
        self.db = db
        self.subject_id = subject_id
        self.on_save = on_save
        self.title("Предмет")
        self.configure(padx=18, pady=14)
        self.resizable(False, False)
        self.grab_set()

        self.var_name = tk.StringVar(value=name)
        self.var_teacher = tk.StringVar(value=teacher)
        ttk.Label(self, text="Название:").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(self, textvariable=self.var_name, width=30).grid(row=0, column=1, pady=4)
        ttk.Label(self, text="Преподаватель:").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(self, textvariable=self.var_teacher, width=30).grid(row=1, column=1, pady=4)
        btns = ttk.Frame(self)
        btns.grid(row=2, column=0, columnspan=2, pady=(14, 0), sticky="ew")
        ttk.Button(btns, text="Сохранить", command=self.save).pack(side="right", padx=4)
        ttk.Button(btns, text="Отмена", command=self.destroy).pack(side="right")

    def save(self) -> None:
        try:
            if self.subject_id:
                self.db.update_subject(self.subject_id, self.var_name.get(), self.var_teacher.get())
            else:
                self.db.add_subject(self.var_name.get(), self.var_teacher.get())
        except JournalError as exc:
            messagebox.showerror("Ошибка", str(exc), parent=self)
            return
        if self.on_save:
            self.on_save()
        self.destroy()


class GradesTab(ttk.Frame):
    def __init__(self, master, db: Database):
        super().__init__(master, padding=8)
        self.db = db
        self._build()
        self.refresh()

    def _build(self) -> None:
        top = ttk.Frame(self)
        top.pack(fill="x", pady=(0, 6))
        ttk.Label(top, text="Фильтр по студенту:").pack(side="left")
        self.var_student = tk.StringVar(value="Все")
        self.cb_student = ttk.Combobox(top, textvariable=self.var_student, state="readonly", width=28)
        self.cb_student.pack(side="left", padx=4)
        self.cb_student.bind("<<ComboboxSelected>>", lambda _e: self.refresh())

        ttk.Button(top, text="Выставить оценку", command=self.add_grade).pack(side="right", padx=2)
        ttk.Button(top, text="Удалить", command=self.delete_grade).pack(side="right", padx=2)

        cols = ("id", "student", "subject", "value", "type", "date")
        self.tree = ttk.Treeview(self, columns=cols, show="headings")
        for c, (txt, w) in {
            "id": ("ID", 40), "student": ("Студент", 220), "subject": ("Предмет", 180),
            "value": ("Оценка", 70), "type": ("Тип", 120), "date": ("Дата", 110),
        }.items():
            self.tree.heading(c, text=txt)
            self.tree.column(c, width=w, anchor="center" if c in ("id", "value", "type", "date") else "w")
        self.tree.pack(fill="both", expand=True)

    def refresh(self) -> None:
        self.students = self.db.list_students()
        self.student_map = {f"{s.full_name} (#{s.id})": s.id for s in self.students}
        self.cb_student["values"] = ["Все"] + list(self.student_map.keys())
        sid = self.student_map.get(self.var_student.get())
        for row in self.tree.get_children():
            self.tree.delete(row)
        for g in self.db.list_grades(student_id=sid):
            self.tree.insert("", "end", iid=str(g.id),
                             values=(g.id, g.student_name, g.subject_name,
                                     g.value, g.grade_type, g.grade_date))

    def add_grade(self) -> None:
        if not self.db.list_students() or not self.db.list_subjects():
            messagebox.showinfo("Инфо", "Сначала добавьте студентов и предметы.", parent=self)
            return
        GradeDialog(self, self.db, on_save=self.refresh)

    def delete_grade(self) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        if messagebox.askyesno("Удаление", "Удалить выбранную оценку?", parent=self):
            self.db.delete_grade(int(sel[0]))
            self.refresh()


class GradeDialog(tk.Toplevel):
    def __init__(self, master, db: Database, on_save=None):
        super().__init__(master)
        self.db = db
        self.on_save = on_save
        self.title("Новая оценка")
        self.configure(padx=18, pady=14)
        self.resizable(False, False)
        self.grab_set()

        self.student_map = {f"{s.full_name} (#{s.id})": s.id for s in db.list_students()}
        self.subject_map = {s.name: s.id for s in db.list_subjects()}
        self.var_student = tk.StringVar()
        self.var_subject = tk.StringVar()
        self.var_value = tk.StringVar(value="5")
        self.var_type = tk.StringVar(value=GRADE_TYPES[1])
        self.var_date = tk.StringVar(value=date.today().isoformat())

        ttk.Label(self, text="Студент:").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Combobox(self, textvariable=self.var_student, values=list(self.student_map),
                     state="readonly", width=30).grid(row=0, column=1, pady=4)
        ttk.Label(self, text="Предмет:").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Combobox(self, textvariable=self.var_subject, values=list(self.subject_map),
                     state="readonly", width=30).grid(row=1, column=1, pady=4)
        ttk.Label(self, text="Оценка:").grid(row=2, column=0, sticky="w", pady=4)
        ttk.Combobox(self, textvariable=self.var_value, values=["2", "3", "4", "5"],
                     state="readonly", width=8).grid(row=2, column=1, sticky="w", pady=4)
        ttk.Label(self, text="Тип:").grid(row=3, column=0, sticky="w", pady=4)
        ttk.Combobox(self, textvariable=self.var_type, values=list(GRADE_TYPES),
                     state="readonly", width=16).grid(row=3, column=1, sticky="w", pady=4)
        ttk.Label(self, text="Дата (ГГГГ-ММ-ДД):").grid(row=4, column=0, sticky="w", pady=4)
        ttk.Entry(self, textvariable=self.var_date, width=16).grid(row=4, column=1, sticky="w", pady=4)

        if self.student_map:
            self.var_student.set(next(iter(self.student_map)))
        if self.subject_map:
            self.var_subject.set(next(iter(self.subject_map)))

        btns = ttk.Frame(self)
        btns.grid(row=5, column=0, columnspan=2, pady=(14, 0), sticky="ew")
        ttk.Button(btns, text="Сохранить", command=self.save).pack(side="right", padx=4)
        ttk.Button(btns, text="Отмена", command=self.destroy).pack(side="right")

    def save(self) -> None:
        sid = self.student_map.get(self.var_student.get())
        subid = self.subject_map.get(self.var_subject.get())
        if sid is None or subid is None:
            messagebox.showerror("Ошибка", "Выберите студента и предмет.", parent=self)
            return
        try:
            self.db.add_grade(sid, subid, int(self.var_value.get()),
                              self.var_type.get(), self.var_date.get().strip())
        except JournalError as exc:
            messagebox.showerror("Ошибка", str(exc), parent=self)
            return
        if self.on_save:
            self.on_save()
        self.destroy()


class StatsTab(ttk.Frame):
    def __init__(self, master, db: Database):
        super().__init__(master, padding=8)
        self.db = db
        self._build()
        self.refresh()

    def _build(self) -> None:
        self.cards = ttk.Frame(self)
        self.cards.pack(fill="x", pady=(0, 10))
        self.card_labels: dict[str, ttk.Label] = {}
        for i, (key, title) in enumerate(
            [("students", "Студентов"), ("subjects", "Предметов"),
             ("groups", "Групп"), ("grades", "Оценок"), ("avg", "Ср. балл")]
        ):
            frame = ttk.LabelFrame(self.cards, text=title, padding=8)
            frame.grid(row=0, column=i, padx=5, sticky="ew")
            lbl = ttk.Label(frame, text="0", font=("Segoe UI", 18, "bold"))
            lbl.pack()
            self.card_labels[key] = lbl

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)

        left = ttk.LabelFrame(body, text="Рейтинг студентов", padding=6)
        left.pack(side="left", fill="both", expand=True, padx=(0, 6))
        self.rank_tree = ttk.Treeview(left, columns=("pos", "name", "avg"), show="headings")
        for c, (txt, w) in {"pos": ("№", 40), "name": ("Студент", 220), "avg": ("Ср. балл", 80)}.items():
            self.rank_tree.heading(c, text=txt)
            self.rank_tree.column(c, width=w, anchor="center" if c != "name" else "w")
        self.rank_tree.pack(fill="both", expand=True)

        right = ttk.LabelFrame(body, text="Распределение оценок", padding=6)
        right.pack(side="left", fill="both", expand=True)
        self.dist_canvas = tk.Canvas(right, background="white", highlightthickness=0)
        self.dist_canvas.pack(fill="both", expand=True)
        self.dist_canvas.bind("<Configure>", lambda _e: self._draw_distribution())

    def refresh(self) -> None:
        counts = self.db.counts()
        for key in ("students", "subjects", "groups", "grades"):
            self.card_labels[key].configure(text=str(counts[key]))
        avg = self.db.overall_average()
        self.card_labels["avg"].configure(text=str(avg) if avg is not None else "—")

        for row in self.rank_tree.get_children():
            self.rank_tree.delete(row)
        for i, (name, value) in enumerate(self.db.ranking(), start=1):
            self.rank_tree.insert("", "end", values=(i, name, value))
        self._draw_distribution()

    def _draw_distribution(self) -> None:
        cv = self.dist_canvas
        cv.delete("all")
        dist = self.db.grade_distribution()
        width = cv.winfo_width() or 360
        height = cv.winfo_height() or 260
        if width < 40 or height < 40:
            return
        margin = 36
        max_val = max(dist.values()) or 1
        bar_area = width - 2 * margin
        bar_w = bar_area / (len(dist) * 1.5)
        colors = {2: "#e74c3c", 3: "#e67e22", 4: "#3498db", 5: "#2ecc71"}
        for i, (grade, count) in enumerate(sorted(dist.items())):
            x0 = margin + i * bar_w * 1.5 + bar_w * 0.25
            x1 = x0 + bar_w
            bar_h = (height - 2 * margin) * (count / max_val)
            y0 = height - margin - bar_h
            y1 = height - margin
            cv.create_rectangle(x0, y0, x1, y1, fill=colors.get(grade, "#888"), outline="")
            cv.create_text((x0 + x1) / 2, y1 + 12, text=str(grade), font=("Segoe UI", 10, "bold"))
            cv.create_text((x0 + x1) / 2, y0 - 10, text=str(count), font=("Segoe UI", 9))
        cv.create_line(margin, height - margin, width - margin, height - margin, fill="#ccc")


class UsersTab(ttk.Frame):
    def __init__(self, master, db: Database):
        super().__init__(master, padding=8)
        self.db = db
        self._build()
        self.refresh()

    def _build(self) -> None:
        top = ttk.Frame(self)
        top.pack(fill="x", pady=(0, 6))
        ttk.Label(top, text="Учётные записи", style="Header.TLabel").pack(side="left")
        ttk.Button(top, text="Добавить", command=self.add).pack(side="right", padx=2)
        ttk.Button(top, text="Сброс пароля", command=self.reset_pw).pack(side="right", padx=2)
        ttk.Button(top, text="Удалить", command=self.delete).pack(side="right", padx=2)

        cols = ("id", "username", "full_name", "role")
        self.tree = ttk.Treeview(self, columns=cols, show="headings")
        for c, (txt, w) in {
            "id": ("ID", 40), "username": ("Логин", 160),
            "full_name": ("Имя", 240), "role": ("Роль", 120),
        }.items():
            self.tree.heading(c, text=txt)
            self.tree.column(c, width=w, anchor="center" if c in ("id", "role") else "w")
        self.tree.pack(fill="both", expand=True)

    def refresh(self) -> None:
        for row in self.tree.get_children():
            self.tree.delete(row)
        for u in self.db.list_users():
            self.tree.insert("", "end", iid=str(u.id),
                             values=(u.id, u.username, u.full_name or "—", u.role))

    def _selected_id(self) -> Optional[int]:
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def add(self) -> None:
        UserDialog(self, self.db, on_save=self.refresh)

    def reset_pw(self) -> None:
        uid = self._selected_id()
        if uid is None:
            return
        PasswordDialog(self, self.db, uid, on_save=self.refresh)

    def delete(self) -> None:
        uid = self._selected_id()
        if uid is None:
            return
        try:
            if messagebox.askyesno("Удаление", "Удалить пользователя?", parent=self):
                self.db.delete_user(uid)
                self.refresh()
        except JournalError as exc:
            messagebox.showerror("Ошибка", str(exc), parent=self)


class UserDialog(tk.Toplevel):
    def __init__(self, master, db: Database, on_save=None):
        super().__init__(master)
        self.db = db
        self.on_save = on_save
        self.title("Новый пользователь")
        self.configure(padx=18, pady=14)
        self.resizable(False, False)
        self.grab_set()

        self.var_login = tk.StringVar()
        self.var_name = tk.StringVar()
        self.var_pass = tk.StringVar()
        self.var_role = tk.StringVar(value="teacher")
        ttk.Label(self, text="Логин:").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(self, textvariable=self.var_login, width=28).grid(row=0, column=1, pady=4)
        ttk.Label(self, text="Имя:").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(self, textvariable=self.var_name, width=28).grid(row=1, column=1, pady=4)
        ttk.Label(self, text="Пароль:").grid(row=2, column=0, sticky="w", pady=4)
        ttk.Entry(self, textvariable=self.var_pass, width=28, show="•").grid(row=2, column=1, pady=4)
        ttk.Label(self, text="Роль:").grid(row=3, column=0, sticky="w", pady=4)
        ttk.Combobox(self, textvariable=self.var_role, values=list(ROLES),
                     state="readonly", width=14).grid(row=3, column=1, sticky="w", pady=4)
        btns = ttk.Frame(self)
        btns.grid(row=4, column=0, columnspan=2, pady=(14, 0), sticky="ew")
        ttk.Button(btns, text="Создать", command=self.save).pack(side="right", padx=4)
        ttk.Button(btns, text="Отмена", command=self.destroy).pack(side="right")

    def save(self) -> None:
        try:
            self.db.create_user(self.var_login.get(), self.var_pass.get(),
                                self.var_name.get(), self.var_role.get())
        except JournalError as exc:
            messagebox.showerror("Ошибка", str(exc), parent=self)
            return
        if self.on_save:
            self.on_save()
        self.destroy()


class PasswordDialog(tk.Toplevel):
    def __init__(self, master, db: Database, user_id: int, on_save=None):
        super().__init__(master)
        self.db = db
        self.user_id = user_id
        self.on_save = on_save
        self.title("Сброс пароля")
        self.configure(padx=18, pady=14)
        self.resizable(False, False)
        self.grab_set()
        self.var_pass = tk.StringVar()
        ttk.Label(self, text="Новый пароль:").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(self, textvariable=self.var_pass, width=24, show="•").grid(row=0, column=1, pady=4)
        ttk.Button(self, text="Сохранить", command=self.save).grid(
            row=1, column=0, columnspan=2, pady=(12, 0), sticky="ew")

    def save(self) -> None:
        try:
            self.db.change_password(self.user_id, self.var_pass.get())
        except JournalError as exc:
            messagebox.showerror("Ошибка", str(exc), parent=self)
            return
        messagebox.showinfo("Готово", "Пароль обновлён.", parent=self)
        if self.on_save:
            self.on_save()
        self.destroy()


def main() -> None:
    db = Database()
    db.seed_demo_data()
    app = MainApp(db)
    try:
        app.mainloop()
    finally:
        db.close()


if __name__ == "__main__":
    main()
