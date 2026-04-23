# Project Structure

```
your_project/
├── conftest.py
├── pytest.ini
├── requirements.txt
├── .env                                  ← optional, same vars as TS .env
├── fixtures/
│   ├── __init__.py
│   ├── global_setup.py
│   └── environments/
│       ├── __init__.py
│       └── environment_config.py
├── utils/
│   ├── __init__.py
│   ├── base/
│   │   ├── __init__.py
│   │   └── base_test.py
│   └── helpers/
│       ├── __init__.py
│       └── navigation_helper.py
├── tests/
│   └── e2e/
│       └── timesheets/
│           ├── __init__.py
│           └── test_timesheet_bulk_upload.py
└── data-driven-files/
    ├── credentials/
    │   └── credentials.json              ← { "credentials": { "username": "...", "password": "..." } }
    └── timesheets/
        ├── timesheet_upload.xlsx
        └── downloads/                    ← created automatically at runtime
```

> Every `__init__.py` can be empty — they just make each folder a Python package.

---

# Setup & Run

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Install Chromium browser binary
playwright install chromium

# 3. Run the test
pytest tests/e2e/timesheets/test_timesheet_bulk_upload.py -v
```

## Run options

```bash
# Headless (CI)
pytest tests/e2e/timesheets/test_timesheet_bulk_upload.py --headed=false

# Different browser
pytest tests/e2e/timesheets/test_timesheet_bulk_upload.py --browser firefox

# Slow-motion for debugging (500ms between actions)
pytest tests/e2e/timesheets/test_timesheet_bulk_upload.py --slowmo 500
```

## Environment variables (same names as the TS project)

Set these in a `.env` file or export them in your shell:

```
NODE_ENV=staging
STAGING_BASE_URL=https://stage-admin.lumberfi.com
STAGING_API_URL=https://stage-api.lumberfi.com
STAGING_ADMIN_USERNAME=your@email.com
STAGING_ADMIN_PASSWORD=yourpassword
NAVIGATION_TIMEOUT=60000
ELEMENT_TIMEOUT=30000
```

## credentials.json format

```json
{
  "credentials": {
    "username": "your@email.com",
    "password": "yourpassword"
  }
}
```