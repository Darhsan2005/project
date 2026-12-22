# Asset Ledger: Military Asset Management System

A full-stack web application for tracking equipment across bases: purchases, transfers between bases, assignments to personnel, returns and expenditures. It calculates opening and closing balances, enforces role-based access on the server, and keeps a tamper-resistant audit log.

> **All data is synthetic demonstration data.** It contains no real locations, personnel or inventories.

## Features

- **Dashboard** with opening balance, closing balance, net movement, purchases, transfers in and out, assigned and expended assets, charts, and filters (date range, base, equipment type). Clicking **Net movement** opens a popup that shows the calculation.
- **Purchases**, **Transfers**, **Assignments** and **Expenditures** pages with search, filters, history tables and success and error messages.
- **Three roles** (Admin, Base Commander, Logistics Officer), enforced by the API and not only by hiding buttons.
- **No negative balances.** Transfers, assignments and expenditures are checked against available stock on the transaction date and every later date, inside a database transaction with row locks.
- **Audit log** of every important action, with the user, role, action, type, previous values and updated values. Database triggers block edits and deletes.
- Responsive layout with a dark navy and white theme.

## Calculation rules

```
Net Movement    = Purchases + Transfer In - Transfer Out
Closing Balance = Opening Balance + Net Movement - Expenditures
Available stock = Closing Balance - Assigned (still outstanding)
```

Assigning equipment does not reduce the closing balance. Assigned, returned and expended quantities are tracked separately.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 18, Vite, Recharts, HTML5, CSS3 |
| Backend | Python, Flask, PyJWT, PyMySQL |
| Database | MySQL 8 (foreign keys, check constraints, indexes, triggers) |
| Tests | pytest, run against a real MySQL test database |

## Project structure

```
military_asset_management/
├── backend/            Flask API (app.py), tests, requirements.txt
├── frontend/           React app (Vite)
├── database/           schema.sql and setup.py
├── documentation/      API.md and TEST_RESULTS.txt
├── .env.example        Environment variable names (no secrets)
└── README.md
```

## Requirements

- Python 3.10 or newer
- Node.js (LTS) and npm
- MySQL Server 8, running, and its root (or other admin) password

Tested on Python 3.12 and MySQL 8.0.

## Setup (once)

From the project folder:

```bash
python -m venv .venv
.venv/bin/pip install -r backend/requirements.txt      # Windows: .venv\Scripts\pip
.venv/bin/python database/setup.py                     # Windows: .venv\Scripts\python
cd frontend && npm install && cd ..
```

`setup.py` asks for the MySQL admin password, then creates the database, a limited app user, all tables, the demo data, and a `.env` file with a random database password and JWT secret. It is safe to run again. Add `--reset` to wipe the database and start over.

**Ubuntu note:** MySQL's `root` account often has no password login. Create a setup account first:

```bash
sudo mysql -e "CREATE USER 'setup'@'127.0.0.1' IDENTIFIED BY 'CHOOSE_ONE'; GRANT ALL ON *.* TO 'setup'@'127.0.0.1' WITH GRANT OPTION"
MYSQL_ROOT_USER=setup .venv/bin/python database/setup.py
```

If MySQL refuses to create the audit triggers, enable `log_bin_trust_function_creators` and run `setup.py --reset`.

## Run

Use two terminals, both in the project folder.

```bash
# Terminal 1: backend (port 5000)
.venv/bin/python backend/app.py

# Terminal 2: frontend (port 5173)
cd frontend
npm run dev
```

Open <http://localhost:5173>.

## Demo accounts

Password for all three: `Demo@12345`

| Username | Role | Scope |
|---|---|---|
| `admin` | Admin | All bases, users, equipment and the audit log |
| `commander` | Base Commander | Base Alpha |
| `logistics` | Logistics Officer | Base Alpha |

These are demo accounts only. Change them before any real use.

## Roles

| Feature | Admin | Base Commander | Logistics Officer |
|---|---|---|---|
| Dashboard | All bases | Own base | Own base |
| View purchases | All bases | Own base | Own base |
| Add purchases | Any base | No | Own base |
| View transfers | All | Own base (in and out) | Own base (in and out) |
| Create transfers | From any base | No | From own base |
| Assignments and expenditures | All | Own base | No |
| Manage users, bases, equipment | Yes | No | No |
| Audit log | Yes | No | No |

## API overview

All routes except login need `Authorization: Bearer <token>`. See [`documentation/API.md`](documentation/API.md) for request bodies.

| Method and path | Roles |
|---|---|
| `POST /api/login`, `POST /api/logout` | any / all |
| `GET /api/dashboard` | all |
| `GET`, `POST /api/purchases` | read: all, write: Admin, Logistics |
| `GET`, `POST /api/transfers` | read: all, write: Admin, Logistics |
| `GET`, `POST /api/assignments` | Admin, Commander |
| `POST /api/assignments/{id}/return` | Admin, Commander |
| `GET`, `POST /api/expenditures` | Admin, Commander |
| `GET /api/bases`, `GET /api/equipment` | all |
| `POST /api/bases`, `POST /api/equipment` | Admin |
| `GET`, `POST /api/users`, `GET /api/audit` | Admin |

Errors return `{"error": "message"}` with status 400, 401, 403, 404 or 409.

## Tests

```bash
export MYSQL_ROOT_PASSWORD=your_admin_password     # Windows: set MYSQL_ROOT_PASSWORD=...
.venv/bin/python -m pytest backend/tests -v
```

The tests use a separate `mams_test` database and cover login and logout, role permissions, purchases, transfers, negative-balance protection, assignments, returns, expenditures, inventory calculations, dashboard date filters, audit logging, audit immutability and unauthorized access. Output from a run is in [`documentation/TEST_RESULTS.txt`](documentation/TEST_RESULTS.txt).

## Security notes

- The database password and JWT secret live only in the server's `.env` file, which is listed in `.gitignore`. **Never commit `.env`.**
- Passwords are stored as salted hashes. Queries use parameters.
- Logging out ends the session on the server, not just in the browser.
- This is a local development setup. For real use it would need HTTPS, a production web server, login rate limiting and password management.

## Limitations

- Transactions cannot be edited or deleted. This is deliberate, but a correction process would be needed for real use.
- Users, bases and equipment can be added but not edited or deleted.
- Lists show up to 500 rows, with no pagination or export.
- Returned quantities are recorded without a return date.
- The interface has not been tested with an automated browser test.

## License

Add a license of your choice before sharing publicly.
