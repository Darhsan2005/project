All routes except login need `Authorization: Bearer <token>`. Roles: A admin, C commander, L logistics.
Non-admins are limited to their own base.

| Route | Roles | Body / query |
|---|---|---|
| POST /api/login, /api/logout | all | username, password |
| GET /api/dashboard | all | base_id, equipment_id, from, to |
| GET /api/purchases, /api/transfers | all | same filters |
| POST /api/purchases | A L | base_id, equipment_id, quantity, date, reference |
| POST /api/transfers | A L | from_base_id, to_base_id, equipment_id, quantity, date, reference |
| GET /api/assignments, /api/expenditures | A C | filters |
| POST /api/assignments | A C | base_id, equipment_id, quantity, date, personnel_id, personnel_name |
| POST /api/assignments/{id}/return | A C | quantity |
| POST /api/expenditures | A C | quantity, date, reason, and assignment_id or base_id + equipment_id |
| GET /api/bases, /api/equipment | all | |
| POST /api/bases, /api/equipment | A | name |
| GET, POST /api/users | A | username, password, role, base_id |
| GET /api/audit | A | latest 200 |
