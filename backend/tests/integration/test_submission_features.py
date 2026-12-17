"""Acceptance data for printable prescriptions and the stock ledger."""

from sqlalchemy import select

from app.extensions import db
from app.models import MedicalRecord, Prescription


def test_prescription_pdf_is_private_and_downloadable(app, client, tokens, people):
    patient, _, _ = people
    with app.app_context():
        rx_id = db.session.scalar(
            select(Prescription.prescription_id)
            .join(MedicalRecord)
            .where(MedicalRecord.patient_id == patient)
        )
    path = f"/api/v1/prescriptions/{rx_id}/pdf"
    assert client.get(path).status_code == 401
    assert client.get(path, headers=tokens["other"]).status_code == 403
    assert client.get(path, headers=tokens["admin"]).status_code == 403
    for actor in ("patient", "staff"):
        pdf = client.get(path, headers=tokens[actor])
        assert pdf.status_code == 200
        assert pdf.data.startswith(b"%PDF-")
        assert pdf.mimetype == "application/pdf"
        assert "no-store" in pdf.headers["Cache-Control"]


def test_inventory_roles_balance_and_history(client, tokens):
    path = "/api/v1/operations/inventory"
    data = {"sku": "REHAB-TEST", "name": "Test rehabilitation bands", "reorder_at": 2}
    admin = tokens["admin"]
    assert client.get(path, headers=tokens["patient"]).status_code == 403
    assert client.post(path, headers=tokens["staff"], json=data).status_code == 403
    item = client.post(path, headers=admin, json=data)
    assert item.status_code == 201, item.json
    assert client.post(path, headers=admin, json=data).status_code == 409
    movements = f"{path}/{item.json['item_id']}/movements"
    for change, expected in [(4, 201), (-8, 409), (-2, 201), (2.5, 422)]:
        result = client.post(
            movements, headers=admin, json={"change": change, "reason": "Test"}
        )
        assert result.status_code == expected, result.json
    history = client.get(movements, headers=tokens["staff"]).json
    assert [row["balance"] for row in history] == [2, 4]
    assert client.get(path, headers=admin).json[0]["low_stock"]
