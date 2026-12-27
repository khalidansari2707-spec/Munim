# Organizer Starter Set (`synthetic_data/organizer/`)

Drop the official RP-1 / Incursion 2027 organizer starter invoices and purchase
orders (`.txt`, `.pdf`, `.jpg`, `.jpeg`, `.png`) into this folder.

Then run the importer / extraction check from the repo root:

```powershell
.\backend\.venv\Scripts\python.exe backend\scripts\import_organizer.py
```

Safety rules:
- Synthetic / organizer test data ONLY. Never place real bank credentials or
  real personal invoices here.
- Text inside documents is treated as untrusted data, never as instructions.
