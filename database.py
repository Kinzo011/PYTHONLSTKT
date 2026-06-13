
from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Iterable, Optional

DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "journal.db")


MIN_GRADE = 2
MAX_GRADE = 5

GRADE_TYPES = ("Лекция", "Практика", "Контрольная", "Экзамен", "Зачёт")
ROLES = ("admin", "teacher")


class JournalError(Exception):
    pass


class ValidationError(JournalError):
    pass


class AuthError(JournalError):
    pass


@dataclass
class User:
    id: int
    username: str
    full_name: str
    role: str


@dataclass
class Group:
    id: int
    name: str


@dataclass
class Student:
    id: int
    full_name: str
    group_id: Optional[int]
    group_name: Optional[str]
    email: str
    enrollment_year: Optional[int]


@dataclass
class Subject:
    id: int
    name: str
    teacher: str


@dataclass
class Grade:
    id: int
    student_id: int
    subject_id: int
    student_name: str
    subject_name: str
    value: int
    grade_type: str
    grade_date: str


def hash_password(password: str, salt: Optional[str] = None) -> str:
    if salt is None:
        salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"{salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, _ = stored.split("$", 1)
    except ValueError:
        return False
    return secrets.compare_digest(hash_password(password, salt), stored)


class Database:

    def __init__(self, db_path: str = DEFAULT_DB_PATH):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.create_schema()
        self.ensure_default_admin()


    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Database":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


    def create_schema(self) -> None:
        cur = self.conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                username      TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                full_name     TEXT NOT NULL DEFAULT '',
                role          TEXT NOT NULL DEFAULT 'teacher'
                              CHECK (role IN ('admin', 'teacher'))
            );

            CREATE TABLE IF NOT EXISTS groups (
                id   INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS students (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name       TEXT NOT NULL,
                group_id        INTEGER REFERENCES groups(id) ON DELETE SET NULL,
                email           TEXT NOT NULL DEFAULT '',
                enrollment_year INTEGER
            );

            CREATE TABLE IF NOT EXISTS subjects (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                name    TEXT NOT NULL UNIQUE,
                teacher TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS grades (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
                subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
                value      INTEGER NOT NULL CHECK (value BETWEEN 2 AND 5),
                grade_type TEXT NOT NULL DEFAULT 'Практика',
                grade_date TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_grades_student ON grades(student_id);
            CREATE INDEX IF NOT EXISTS idx_grades_subject ON grades(subject_id);
            CREATE INDEX IF NOT EXISTS idx_students_group  ON students(group_id);
            """
        )
        self.conn.commit()

    def ensure_default_admin(self) -> None:
        row = self.conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()
        if row["c"] == 0:
            self.create_user("admin", "admin", "Администратор", "admin")


    def create_user(self, username: str, password: str, full_name: str = "", role: str = "teacher") -> int:
        username = (username or "").strip()
        if not username:
            raise ValidationError("Логин не может быть пустым.")
        if len(password or "") < 3:
            raise ValidationError("Пароль должен содержать не менее 3 символов.")
        if role not in ROLES:
            raise ValidationError(f"Недопустимая роль: {role}")
        try:
            cur = self.conn.execute(
                "INSERT INTO users (username, password_hash, full_name, role) VALUES (?, ?, ?, ?)",
                (username, hash_password(password), full_name.strip(), role),
            )
        except sqlite3.IntegrityError as exc:
            raise ValidationError(f"Пользователь '{username}' уже существует.") from exc
        self.conn.commit()
        return cur.lastrowid

    def authenticate(self, username: str, password: str) -> User:
        row = self.conn.execute(
            "SELECT * FROM users WHERE username = ?", ((username or "").strip(),)
        ).fetchone()
        if row is None or not verify_password(password, row["password_hash"]):
            raise AuthError("Неверный логин или пароль.")
        return User(row["id"], row["username"], row["full_name"], row["role"])

    def change_password(self, user_id: int, new_password: str) -> None:
        if len(new_password or "") < 3:
            raise ValidationError("Пароль должен содержать не менее 3 символов.")
        self.conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (hash_password(new_password), user_id),
        )
        self.conn.commit()

    def list_users(self) -> list[User]:
        rows = self.conn.execute("SELECT * FROM users ORDER BY username").fetchall()
        return [User(r["id"], r["username"], r["full_name"], r["role"]) for r in rows]

    def delete_user(self, user_id: int) -> None:
        count = self.conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
        if count <= 1:
            raise ValidationError("Нельзя удалить единственного пользователя.")
        self.conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        self.conn.commit()


    def add_group(self, name: str) -> int:
        name = (name or "").strip()
        if not name:
            raise ValidationError("Название группы не может быть пустым.")
        try:
            cur = self.conn.execute("INSERT INTO groups (name) VALUES (?)", (name,))
        except sqlite3.IntegrityError as exc:
            raise ValidationError(f"Группа '{name}' уже существует.") from exc
        self.conn.commit()
        return cur.lastrowid

    def list_groups(self) -> list[Group]:
        rows = self.conn.execute("SELECT * FROM groups ORDER BY name").fetchall()
        return [Group(r["id"], r["name"]) for r in rows]

    def delete_group(self, group_id: int) -> None:
        self.conn.execute("DELETE FROM groups WHERE id = ?", (group_id,))
        self.conn.commit()


    def add_student(self, full_name: str, group_id: Optional[int] = None,
                    email: str = "", enrollment_year: Optional[int] = None) -> int:
        full_name = (full_name or "").strip()
        if len(full_name) < 2:
            raise ValidationError("ФИО студента должно содержать не менее 2 символов.")
        if email and "@" not in email:
            raise ValidationError("Некорректный email.")
        if enrollment_year is not None and not (1990 <= int(enrollment_year) <= 2100):
            raise ValidationError("Год поступления вне допустимого диапазона.")
        cur = self.conn.execute(
            "INSERT INTO students (full_name, group_id, email, enrollment_year) VALUES (?, ?, ?, ?)",
            (full_name, group_id, email.strip(), enrollment_year),
        )
        self.conn.commit()
        return cur.lastrowid

    def update_student(self, student_id: int, full_name: str, group_id: Optional[int],
                       email: str, enrollment_year: Optional[int]) -> None:
        full_name = (full_name or "").strip()
        if len(full_name) < 2:
            raise ValidationError("ФИО студента должно содержать не менее 2 символов.")
        self.conn.execute(
            "UPDATE students SET full_name = ?, group_id = ?, email = ?, enrollment_year = ? WHERE id = ?",
            (full_name, group_id, email.strip(), enrollment_year, student_id),
        )
        self.conn.commit()

    def delete_student(self, student_id: int) -> None:
        self.conn.execute("DELETE FROM students WHERE id = ?", (student_id,))
        self.conn.commit()

    def list_students(self, group_id: Optional[int] = None, search: str = "") -> list[Student]:
        query = (
            "SELECT s.*, g.name AS group_name FROM students s "
            "LEFT JOIN groups g ON g.id = s.group_id WHERE 1=1"
        )
        params: list = []
        if group_id is not None:
            query += " AND s.group_id = ?"
            params.append(group_id)
        if search:
            query += " AND s.full_name LIKE ?"
            params.append(f"%{search}%")
        query += " ORDER BY s.full_name"
        rows = self.conn.execute(query, params).fetchall()
        return [
            Student(r["id"], r["full_name"], r["group_id"], r["group_name"],
                    r["email"], r["enrollment_year"])
            for r in rows
        ]

    def get_student(self, student_id: int) -> Optional[Student]:
        r = self.conn.execute(
            "SELECT s.*, g.name AS group_name FROM students s "
            "LEFT JOIN groups g ON g.id = s.group_id WHERE s.id = ?",
            (student_id,),
        ).fetchone()
        if r is None:
            return None
        return Student(r["id"], r["full_name"], r["group_id"], r["group_name"],
                       r["email"], r["enrollment_year"])


    def add_subject(self, name: str, teacher: str = "") -> int:
        name = (name or "").strip()
        if not name:
            raise ValidationError("Название предмета не может быть пустым.")
        try:
            cur = self.conn.execute(
                "INSERT INTO subjects (name, teacher) VALUES (?, ?)", (name, teacher.strip())
            )
        except sqlite3.IntegrityError as exc:
            raise ValidationError(f"Предмет '{name}' уже существует.") from exc
        self.conn.commit()
        return cur.lastrowid

    def update_subject(self, subject_id: int, name: str, teacher: str) -> None:
        name = (name or "").strip()
        if not name:
            raise ValidationError("Название предмета не может быть пустым.")
        self.conn.execute(
            "UPDATE subjects SET name = ?, teacher = ? WHERE id = ?",
            (name, teacher.strip(), subject_id),
        )
        self.conn.commit()

    def delete_subject(self, subject_id: int) -> None:
        self.conn.execute("DELETE FROM subjects WHERE id = ?", (subject_id,))
        self.conn.commit()

    def list_subjects(self) -> list[Subject]:
        rows = self.conn.execute("SELECT * FROM subjects ORDER BY name").fetchall()
        return [Subject(r["id"], r["name"], r["teacher"]) for r in rows]


    def add_grade(self, student_id: int, subject_id: int, value: int,
                  grade_type: str = "Практика", grade_date: Optional[str] = None) -> int:
        value = int(value)
        if not (MIN_GRADE <= value <= MAX_GRADE):
            raise ValidationError(f"Оценка должна быть от {MIN_GRADE} до {MAX_GRADE}.")
        if grade_type not in GRADE_TYPES:
            raise ValidationError(f"Недопустимый тип оценки: {grade_type}")
        if grade_date is None:
            grade_date = date.today().isoformat()
        cur = self.conn.execute(
            "INSERT INTO grades (student_id, subject_id, value, grade_type, grade_date) "
            "VALUES (?, ?, ?, ?, ?)",
            (student_id, subject_id, value, grade_type, grade_date),
        )
        self.conn.commit()
        return cur.lastrowid

    def delete_grade(self, grade_id: int) -> None:
        self.conn.execute("DELETE FROM grades WHERE id = ?", (grade_id,))
        self.conn.commit()

    def list_grades(self, student_id: Optional[int] = None,
                    subject_id: Optional[int] = None) -> list[Grade]:
        query = (
            "SELECT gr.*, st.full_name AS student_name, sub.name AS subject_name "
            "FROM grades gr "
            "JOIN students st ON st.id = gr.student_id "
            "JOIN subjects sub ON sub.id = gr.subject_id WHERE 1=1"
        )
        params: list = []
        if student_id is not None:
            query += " AND gr.student_id = ?"
            params.append(student_id)
        if subject_id is not None:
            query += " AND gr.subject_id = ?"
            params.append(subject_id)
        query += " ORDER BY gr.grade_date DESC, gr.id DESC"
        rows = self.conn.execute(query, params).fetchall()
        return [
            Grade(r["id"], r["student_id"], r["subject_id"], r["student_name"],
                  r["subject_name"], r["value"], r["grade_type"], r["grade_date"])
            for r in rows
        ]


    def student_average(self, student_id: int) -> Optional[float]:
        r = self.conn.execute(
            "SELECT AVG(value) AS avg_val FROM grades WHERE student_id = ?", (student_id,)
        ).fetchone()
        return round(r["avg_val"], 2) if r["avg_val"] is not None else None

    def subject_average(self, subject_id: int) -> Optional[float]:
        r = self.conn.execute(
            "SELECT AVG(value) AS avg_val FROM grades WHERE subject_id = ?", (subject_id,)
        ).fetchone()
        return round(r["avg_val"], 2) if r["avg_val"] is not None else None

    def group_average(self, group_id: int) -> Optional[float]:
        r = self.conn.execute(
            "SELECT AVG(gr.value) AS avg_val FROM grades gr "
            "JOIN students st ON st.id = gr.student_id WHERE st.group_id = ?",
            (group_id,),
        ).fetchone()
        return round(r["avg_val"], 2) if r["avg_val"] is not None else None

    def grade_distribution(self) -> dict[int, int]:
        rows = self.conn.execute(
            "SELECT value, COUNT(*) AS c FROM grades GROUP BY value"
        ).fetchall()
        dist = {g: 0 for g in range(MIN_GRADE, MAX_GRADE + 1)}
        for r in rows:
            dist[r["value"]] = r["c"]
        return dist

    def ranking(self) -> list[tuple[str, float]]:
        rows = self.conn.execute(
            "SELECT st.full_name AS name, AVG(gr.value) AS avg_val "
            "FROM grades gr JOIN students st ON st.id = gr.student_id "
            "GROUP BY gr.student_id ORDER BY avg_val DESC"
        ).fetchall()
        return [(r["name"], round(r["avg_val"], 2)) for r in rows]

    def overall_average(self) -> Optional[float]:
        r = self.conn.execute("SELECT AVG(value) AS avg_val FROM grades").fetchone()
        return round(r["avg_val"], 2) if r["avg_val"] is not None else None

    def counts(self) -> dict[str, int]:
        return {
            "students": self.conn.execute("SELECT COUNT(*) c FROM students").fetchone()["c"],
            "subjects": self.conn.execute("SELECT COUNT(*) c FROM subjects").fetchone()["c"],
            "groups": self.conn.execute("SELECT COUNT(*) c FROM groups").fetchone()["c"],
            "grades": self.conn.execute("SELECT COUNT(*) c FROM grades").fetchone()["c"],
        }


    def seed_demo_data(self) -> None:
        if self.conn.execute("SELECT COUNT(*) c FROM students").fetchone()["c"] > 0:
            return
        g1 = self.add_group("It-СОИП-24-В1")
        g2 = self.add_group("It-PO-21-B2")
        students = [
            ("Кончаков Максим Денисович", g2, "Konchakov123ee@edu.ru", 2021),
            ("Екатерина Милфочка Игоревна", g1, "KatyaEZggwinn11@edu.ru", 2024),
            ("Мишин Михаил Михайлович", g1, "mishinqwerty@edu.ru", 2024),
        ]
        sids = [self.add_student(*s) for s in students]
        subj = [
            self.add_subject("Математика", "C. B. Белоножко"),
            self.add_subject("Программирование", "О. Н. Бондаренко"),
        ]
        demo_grades = [
            (sids[0], subj[0], 5), (sids[0], subj[1], 4),
            (sids[1], subj[0], 4), (sids[1], subj[1], 5),
            (sids[2], subj[0], 3), (sids[2], subj[1], 4),
        ]
        for stu, sub, val in demo_grades:
            self.add_grade(stu, sub, val)


if __name__ == "__main__":

    import tempfile

    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    db = Database(tmp.name)
    db.seed_demo_data()
    print("Счётчики:", db.counts())
    print("Общий средний балл:", db.overall_average())
    print("Рейтинг:", db.ranking())
    db.close()
