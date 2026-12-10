import io


def hdr(h):
    return {"Authorization": f"Bearer {h['access_token']}"}


def test_payments_list_and_invoice_filter(client, registered):
    h = {"Authorization": f"Bearer {registered['access_token']}"}
    # set budget + supplier + PO + clean invoice via API (reuse helpers inline)
    sup = client.post("/suppliers", headers=h, json={"name": "Pacific Wholesale Foods", "gstin": "27AAKCP5678A1Z2", "status": "known"}).json()
    client.post(f"/suppliers/{sup['id']}/bank-accounts", headers=h, json={"account_number": "123456789012", "ifsc": "SBIN0123456", "bank_name": "Synthetic Bank"})
    client.put("/budgets/weekly", headers=h, json={"limit_amount": 50000, "allow_override": False})
    text = ("From: Pacific Wholesale Foods\nGSTIN: 27AAKCP5678A1Z2\nInvoice No: INV-L1\nDate: 10-12-2026\n"
            "Atta 10kg bag | 25 | 546.00 | 13650.00\nSubtotal: 13650.00\nTotal: 13650.00\nAccount Number: 123456789012\nIFSC: SBIN0123456\n")
    inv = client.post("/invoices/upload", headers=h, files={"file": ("i.txt", io.BytesIO(text.encode()), "text/plain")}).json()
    client.post(f"/invoices/{inv['id']}/verify", headers=h)
    lst = client.get("/payments", headers=h)
    assert lst.status_code == 200 and any(p["invoice_id"] == inv["id"] for p in lst.json())
    lst2 = client.get(f"/payments?invoice_id={inv['id']}", headers=h).json()
    assert len(lst2) == 1 and lst2[0]["status"] == "pending_approval"
    # file preview serves the uploaded bytes
    r = client.get(f"/invoices/{inv['id']}/file", headers=h)
    assert r.status_code == 200 and "INV-L1" in r.text
    # invoice search filter
    found = client.get("/invoices?q=INV-L1", headers=h).json()
    assert len(found) == 1
    # alerts endpoint shape
    a = client.get("/dashboard/alerts", headers=h)
    assert a.status_code == 200 and "alerts" in a.json()


def test_assistant_explains_invoice_by_number(client, registered):
    h = {"Authorization": f"Bearer {registered['access_token']}"}
    client.put("/budgets/weekly", headers=h, json={"limit_amount": 50000})
    text = ("From: Mystery Traders XYZ\nInvoice No: INV-X9\nDate: 10-12-2026\n"
            "Atta 10kg bag | 10 | 520.00 | 5200.00\nSubtotal: 5200.00\nTotal: 5200.00\nAccount Number: 111222333444\nIFSC: SBIN0111222\n")
    inv = client.post("/invoices/upload", headers=h, files={"file": ("i.txt", io.BytesIO(text.encode()), "text/plain")}).json()
    client.post(f"/invoices/{inv['id']}/verify", headers=h)
    r = client.post("/assistant/message", headers=h, json={"message": "INV-X9 kyun hold hai? explain karo", "language": "hi"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["intent"] == "explain_invoice"
    assert "INV-X9" in body["reply"]
    assert body["actions"][0]["path"] == f"/invoices/{inv['id']}"
