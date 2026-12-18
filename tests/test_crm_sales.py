import unittest
from pydantic import ValidationError

from crm_sales import OpportunityCreate, TaskCreate


class SalesSchemaTests(unittest.TestCase):
    def test_opportunity_requires_contact_or_company(self):
        with self.assertRaises(ValidationError):
            OpportunityCreate(title="Projeto CRM", stage_id=1)

    def test_opportunity_accepts_contact_and_amount(self):
        item = OpportunityCreate(title="Projeto CRM", contact_id=7, stage_id=2, amount="1250.50")
        self.assertEqual(item.contact_id, 7)
        self.assertEqual(str(item.amount), "1250.50")

    def test_task_rejects_unknown_priority(self):
        with self.assertRaises(ValidationError):
            TaskCreate(title="Retornar contato", priority="urgent")

    def test_task_defaults_to_normal_priority(self):
        item = TaskCreate(title="Retornar contato")
        self.assertEqual(item.priority, "normal")


if __name__ == "__main__":
    unittest.main()
