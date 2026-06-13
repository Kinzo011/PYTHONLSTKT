
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import (
    AuthError,
    Database,
    ValidationError,
    hash_password,
    verify_password,
)


class BaseCase(unittest.TestCase):
    def setUp(self):

        self.db = Database(":memory:")

    def tearDown(self):
        self.db.close()


class TestPasswords(BaseCase):
    def test_hash_is_salted(self):
        h1 = hash_password("secret")
        h2 = hash_password("secret")
        self.assertNotEqual(h1, h2)

    def test_verify_ok(self):
        self.assertTrue(verify_password("secret", hash_password("secret")))

    def test_verify_fail(self):
        self.assertFalse(verify_password("wrong", hash_password("secret")))


class TestAuth(BaseCase):
    def test_default_admin_exists(self):
        user = self.db.authenticate("admin", "admin")
        self.assertEqual(user.role, "admin")

    def test_wrong_password(self):
        with self.assertRaises(AuthError):
            self.db.authenticate("admin", "bad")

    def test_duplicate_user(self):
        self.db.create_user("t1", "pass", "Тест", "teacher")
        with self.assertRaises(ValidationError):
            self.db.create_user("t1", "pass2", "Дубль", "teacher")

    def test_short_password_rejected(self):
        with self.assertRaises(ValidationError):
            self.db.create_user("t2", "ab")

    def test_cannot_delete_last_user(self):
        with self.assertRaises(ValidationError):
            self.db.delete_user(1)


class TestStudents(BaseCase):
    def test_add_and_list(self):
        g = self.db.add_group("ИС-21")
        sid = self.db.add_student("Иванов И.И.", g, "i@edu.ru", 2021)
        students = self.db.list_students()
        self.assertEqual(len(students), 1)
        self.assertEqual(students[0].id, sid)
        self.assertEqual(students[0].group_name, "ИС-21")

    def test_short_name_rejected(self):
        with self.assertRaises(ValidationError):
            self.db.add_student("Я")

    def test_bad_email_rejected(self):
        with self.assertRaises(ValidationError):
            self.db.add_student("Нормальное имя", email="broken")

    def test_search_filter(self):
        self.db.add_student("Петров П.")
        self.db.add_student("Сидоров С.")
        self.assertEqual(len(self.db.list_students(search="Петр")), 1)

    def test_update_and_delete(self):
        sid = self.db.add_student("Старое имя")
        self.db.update_student(sid, "Новое имя", None, "", None)
        self.assertEqual(self.db.get_student(sid).full_name, "Новое имя")
        self.db.delete_student(sid)
        self.assertIsNone(self.db.get_student(sid))


class TestGrades(BaseCase):
    def setUp(self):
        super().setUp()
        self.sid = self.db.add_student("Тестовый Студент")
        self.subid = self.db.add_subject("Математика")

    def test_add_grade(self):
        gid = self.db.add_grade(self.sid, self.subid, 5)
        self.assertEqual(len(self.db.list_grades()), 1)
        self.assertEqual(self.db.list_grades()[0].id, gid)

    def test_invalid_grade_value(self):
        with self.assertRaises(ValidationError):
            self.db.add_grade(self.sid, self.subid, 7)

    def test_invalid_grade_type(self):
        with self.assertRaises(ValidationError):
            self.db.add_grade(self.sid, self.subid, 5, grade_type="Нетут")

    def test_cascade_delete_with_student(self):
        self.db.add_grade(self.sid, self.subid, 4)
        self.db.delete_student(self.sid)
        self.assertEqual(len(self.db.list_grades()), 0)

    def test_averages(self):
        self.db.add_grade(self.sid, self.subid, 4)
        self.db.add_grade(self.sid, self.subid, 5)
        self.assertEqual(self.db.student_average(self.sid), 4.5)
        self.assertEqual(self.db.subject_average(self.subid), 4.5)
        self.assertEqual(self.db.overall_average(), 4.5)

    def test_distribution_and_ranking(self):
        self.db.add_grade(self.sid, self.subid, 5)
        self.db.add_grade(self.sid, self.subid, 3)
        dist = self.db.grade_distribution()
        self.assertEqual(dist[5], 1)
        self.assertEqual(dist[3], 1)
        self.assertEqual(dist[2], 0)
        ranking = self.db.ranking()
        self.assertEqual(ranking[0][0], "Тестовый Студент")


class TestSubjects(BaseCase):
    def test_duplicate_subject(self):
        self.db.add_subject("Физика")
        with self.assertRaises(ValidationError):
            self.db.add_subject("Физика")

    def test_update_subject(self):
        sid = self.db.add_subject("Химия", "Преп. А")
        self.db.update_subject(sid, "Биология", "Преп. Б")
        subj = {s.id: s for s in self.db.list_subjects()}[sid]
        self.assertEqual(subj.name, "Биология")


if __name__ == "__main__":
    unittest.main(verbosity=2)
