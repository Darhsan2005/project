import os
import json
import datetime as dt
import functools
import pathlib

import jwt
import pymysql

from flask import Flask, request, jsonify, g
from dotenv import load_dotenv
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.exceptions import HTTPException


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

load_dotenv(pathlib.Path(__file__).parent.parent / ".env")

app = Flask(__name__)
@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return response

ADMIN = "ADMIN"
CMD = "COMMANDER"
LOG = "LOGISTICS"


# --------------------------------------------------
# ERROR HANDLING
# --------------------------------------------------

class Err(Exception):

    def __init__(self, msg, code=400):
        self.msg = msg
        self.code = code


@app.errorhandler(Err)
def on_err(e):

    if hasattr(g, "db"):
        g.db.rollback()

    return jsonify(error=e.msg), e.code


@app.errorhandler(Exception)
def on_any(e):

    if hasattr(g, "db"):
        g.db.rollback()

    if isinstance(e, HTTPException):
        return jsonify(error=e.description), e.code

    if isinstance(e, pymysql.IntegrityError):
        return jsonify(error="Duplicate or invalid value"), 409

    app.logger.exception(e)

    return jsonify(error="Server error"), 500


# --------------------------------------------------
# DATABASE CONNECTION
# --------------------------------------------------

def db():

    if "db" not in g:

        E = os.environ

        required = [
            "MYSQL_HOST",
            "MYSQL_PORT",
            "MYSQL_USER",
            "MYSQL_PASSWORD",
            "MYSQL_DATABASE"
        ]

        missing = [key for key in required if key not in E]

        if missing:
            raise Err(
                "Missing database configuration: " + ", ".join(missing),
                500
            )

        g.db = pymysql.connect(
            host=E["MYSQL_HOST"],
            port=int(E["MYSQL_PORT"]),
            user=E["MYSQL_USER"],
            password=E["MYSQL_PASSWORD"],
            database=E["MYSQL_DATABASE"],
            cursorclass=pymysql.cursors.DictCursor,
            autocommit=False,
            init_command=(
                "SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED"
            )
        )

    return g.db


@app.teardown_appcontext
def close(_):

    if "db" in g:
        g.db.close()


def q(sql, args=()):

    cursor = db().cursor()

    cursor.execute(sql, args)

    return cursor.fetchall()


def run(sql, args=()):

    cursor = db().cursor()

    cursor.execute(sql, args)

    return cursor.lastrowid


# --------------------------------------------------
# HOME ROUTE
# --------------------------------------------------

@app.get("/")
def home():

    return jsonify({

        "message": "Military Asset Management API is running",

        "status": "success",

        "available_endpoints": [

            "/api/login",
            "/api/logout",
            "/api/dashboard",
            "/api/bases",
            "/api/equipment",
            "/api/users",
            "/api/purchases",
            "/api/transfers",
            "/api/assignments",
            "/api/expenditures",
            "/api/audit"

        ]

    })


@app.get("/health")
def health():

    return jsonify({
        "status": "healthy",
        "application": "Military Asset Management System"
    })


# --------------------------------------------------
# AUDIT LOGGING
# --------------------------------------------------

def audit(action, kind, old, new, u=None):

    u = u or g.user

    run(
        """
        INSERT INTO audit_logs
        (
            user_id,
            role,
            action,
            type,
            previous_values,
            updated_values
        )
        VALUES (%s,%s,%s,%s,%s,%s)
        """,

        (
            u["id"],
            u["role"],
            action,
            kind,
            json.dumps(old, default=str),
            json.dumps(new, default=str)
        )
    )


# --------------------------------------------------
# AUTHENTICATION
# --------------------------------------------------

USER = """
SELECT u.*, r.name role
FROM users u
JOIN roles r ON r.id = u.role_id
"""


def auth(*roles):

    def deco(f):

        @functools.wraps(f)
        def wrapper(*args, **kwargs):

            header = request.headers.get("Authorization", "")

            if not header.startswith("Bearer "):
                raise Err("Sign in required", 401)

            token = header[7:].strip()

            try:

                secret = os.environ["JWT_SECRET"]

                data = jwt.decode(
                    token,
                    secret,
                    algorithms=["HS256"]
                )

            except (jwt.PyJWTError, KeyError):
                raise Err("Invalid or expired token", 401)

            users = q(
                USER + " WHERE u.id = %s",
                (data["sub"],)
            )

            if not users:
                raise Err("User not found", 401)

            user = users[0]

            if user["token_version"] != data["v"]:
                raise Err("Session ended", 401)

            g.user = user

            if roles and user["role"] not in roles:
                raise Err("Not permitted", 403)

            return f(*args, **kwargs)

        return wrapper

    return deco


# --------------------------------------------------
# REQUEST VALIDATION
# --------------------------------------------------

def body():

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        raise Err("JSON body required")

    return data


def num(data, key):

    value = data.get(key)

    if type(value) is not int or not 0 < value <= 1000000:
        raise Err(
            f"{key} must be a whole number from 1 to 1000000"
        )

    return value


def text(data, key, maximum=50):

    value = str(data.get(key) or "").strip()

    if not value or len(value) > maximum:
        raise Err(
            f"{key} is required (max {maximum} characters)"
        )

    return value


def day(value):

    try:

        result = dt.date.fromisoformat(str(value))

    except ValueError:
        raise Err("date must be YYYY-MM-DD")

    if result > dt.date.today():
        raise Err("date cannot be in the future")

    return result


def mine(base):

    if g.user["role"] != ADMIN:

        if base != g.user["base_id"]:
            raise Err("Not permitted for this base", 403)


def lock(*bases):

    for base in sorted(bases):

        result = q(
            "SELECT id FROM bases WHERE id=%s FOR UPDATE",
            (base,)
        )

        if not result:
            raise Err("Unknown base")


# --------------------------------------------------
# STOCK MOVEMENTS
# --------------------------------------------------

MOVES = """
(
    SELECT
        base_id b,
        equipment_id e,
        date d,
        'purchases' k,
        quantity n
    FROM purchases

    UNION ALL

    SELECT
        to_base_id,
        equipment_id,
        date,
        'transfer_in',
        quantity
    FROM transfers

    UNION ALL

    SELECT
        from_base_id,
        equipment_id,
        date,
        'transfer_out',
        quantity
    FROM transfers

    UNION ALL

    SELECT
        base_id,
        equipment_id,
        date,
        'expended',
        quantity
    FROM expenditures

) m
"""


SIGN = {

    "purchases": 1,

    "transfer_in": 1,

    "transfer_out": -1,

    "expended": -1

}


def free(base, equipment, date):

    """
    Calculate available unassigned stock.
    """

    total = 0
    low = None

    days = {}

    rows = q(
        f"""
        SELECT d,k,n
        FROM {MOVES}
        WHERE b=%s AND e=%s
        ORDER BY d
        """,

        (base, equipment)
    )

    for row in rows:

        days[row["d"]] = (
            days.get(row["d"], 0)
            + SIGN[row["k"]] * row["n"]
        )

    for movement_date, quantity in days.items():

        if movement_date > date and low is None:
            low = total

        total += quantity

        if movement_date >= date:

            low = (
                total
                if low is None
                else min(low, total)
            )

    held = q(
        """
        SELECT COALESCE(
            SUM(quantity-returned-expended),0
        ) n

        FROM assignments

        WHERE base_id=%s
        AND equipment_id=%s
        """,

        (base, equipment)
    )[0]["n"]

    return int(
        (total if low is None else low) - held
    )


def need(base, equipment, date, quantity):

    available = free(base, equipment, date)

    if quantity > available:

        raise Err(
            f"Not enough available stock on that date "
            f"(available: {max(available, 0)})",
            409
        )


# --------------------------------------------------
# LOGIN
# --------------------------------------------------

@app.post("/api/login")
def login():

    data = body()

    users = q(
        USER + " WHERE username=%s",
        (str(data.get("username", "")),)
    )

    if not users:

        raise Err("Wrong username or password", 401)

    user = users[0]

    if not check_password_hash(
        user["password_hash"],
        str(data.get("password", ""))
    ):

        raise Err("Wrong username or password", 401)

    audit(
        "LOGIN",
        "session",
        None,
        None,
        user
    )

    db().commit()

    token = jwt.encode(

        {
            "sub": str(user["id"]),

            "v": user["token_version"],

            "exp": (
                dt.datetime.now(dt.timezone.utc)
                + dt.timedelta(hours=8)
            )
        },

        os.environ["JWT_SECRET"],

        algorithm="HS256"
    )

    return jsonify({

        "token": token,

        "user": {

            "username": user["username"],

            "role": user["role"],

            "base_id": user["base_id"]

        }

    })


# --------------------------------------------------
# LOGOUT
# --------------------------------------------------

@app.post("/api/logout")
@auth()
def logout():

    run(
        """
        UPDATE users
        SET token_version=token_version+1
        WHERE id=%s
        """,

        (g.user["id"],)
    )

    audit(
        "LOGOUT",
        "session",
        None,
        None
    )

    db().commit()

    return jsonify({"ok": True})


# --------------------------------------------------
# FILTERS AND LISTING
# --------------------------------------------------

def filters(columns=("base_id",)):

    conditions = ["1=1"]

    args = []

    base = request.args.get("base_id", type=int)

    if g.user["role"] != ADMIN:

        if base and base != g.user["base_id"]:
            raise Err("Not permitted for this base", 403)

        base = g.user["base_id"]

    if base:

        conditions.append(
            "("
            + " OR ".join(
                f"t.{column}=%s"
                for column in columns
            )
            + ")"
        )

        args += [base] * len(columns)

    equipment = request.args.get(
        "equipment_id",
        type=int
    )

    if equipment:

        conditions.append("t.equipment_id=%s")

        args.append(equipment)

    for key, operator in (
        ("from", ">="),
        ("to", "<=")
    ):

        value = request.args.get(key)

        if value:

            conditions.append(
                f"t.date{operator}%s"
            )

            args.append(day(value))

    return " AND ".join(conditions), args


def listing(table, columns=("base_id",)):

    where, args = filters(columns)

    joins = ""

    select = ""

    aliases = {
        "base_id": "base",
        "from_base_id": "source_base",
        "to_base_id": "destination_base"
    }

    for column in columns:

        alias = aliases[column]

        joins += (
            f" JOIN bases {alias}"
            f" ON {alias}.id=t.{column}"
        )

        select += (
            f", {alias}.name AS {alias}_name"
        )

    rows = q(

        f"""
        SELECT
            t.*,
            e.name AS equipment
            {select}

        FROM {table} t

        JOIN equipment e
        ON e.id=t.equipment_id

        {joins}

        WHERE {where}

        ORDER BY t.date DESC, t.id DESC

        LIMIT 500
        """,

        args
    )

    for row in rows:

        row["date"] = row["date"].isoformat()

    return jsonify(rows)


# --------------------------------------------------
# PURCHASES
# --------------------------------------------------

@app.get("/api/purchases")
@auth()
def purchases():

    return listing("purchases")


# --------------------------------------------------
# TRANSFERS
# --------------------------------------------------

@app.get("/api/transfers")
@auth()
def transfers():

    return listing(
        "transfers",
        ("from_base_id", "to_base_id")
    )


# --------------------------------------------------
# ASSIGNMENTS
# --------------------------------------------------

@app.get("/api/assignments")
@auth(ADMIN, CMD)
def assignments():

    return listing("assignments")


# --------------------------------------------------
# EXPENDITURES
# --------------------------------------------------

@app.get("/api/expenditures")
@auth(ADMIN, CMD)
def expenditures():

    return listing("expenditures")


# --------------------------------------------------
# SAVE RECORD
# --------------------------------------------------

def save(table, row):

    row["created_by"] = g.user["id"]

    columns = ",".join(row.keys())

    placeholders = ",".join(
        ["%s"] * len(row)
    )

    record_id = run(

        f"""
        INSERT INTO {table}
        ({columns})
        VALUES ({placeholders})
        """,

        list(row.values())
    )

    audit(
        "CREATE",
        table,
        None,
        {
            "id": record_id,
            **row
        }
    )

    db().commit()

    return jsonify({"id": record_id}), 201


def common(data):

    return {

        "equipment_id": num(data, "equipment_id"),

        "quantity": num(data, "quantity"),

        "date": day(data.get("date"))

    }


# --------------------------------------------------
# ADD PURCHASE
# --------------------------------------------------

@app.post("/api/purchases")
@auth(ADMIN, LOG)
def add_purchase():

    data = body()

    record = {

        "base_id": num(data, "base_id"),

        **common(data),

        "reference": text(data, "reference")

    }

    mine(record["base_id"])

    lock(record["base_id"])

    return save("purchases", record)


# --------------------------------------------------
# ADD TRANSFER
# --------------------------------------------------

@app.post("/api/transfers")
@auth(ADMIN, LOG)
def add_transfer():

    data = body()

    record = {

        "from_base_id": num(data, "from_base_id"),

        "to_base_id": num(data, "to_base_id"),

        **common(data),

        "reference": text(data, "reference")

    }

    mine(record["from_base_id"])

    if record["from_base_id"] == record["to_base_id"]:

        raise Err(
            "Source and destination must differ"
        )

    lock(
        record["from_base_id"],
        record["to_base_id"]
    )

    need(
        record["from_base_id"],
        record["equipment_id"],
        record["date"],
        record["quantity"]
    )

    return save("transfers", record)


# --------------------------------------------------
# ADD ASSIGNMENT
# --------------------------------------------------

@app.post("/api/assignments")
@auth(ADMIN, CMD)
def add_assignment():

    data = body()

    record = {

        "base_id": num(data, "base_id"),

        **common(data),

        "personnel_id": text(data, "personnel_id"),

        "personnel_name": text(
            data,
            "personnel_name",
            80
        )

    }

    mine(record["base_id"])

    lock(record["base_id"])

    need(
        record["base_id"],
        record["equipment_id"],
        record["date"],
        record["quantity"]
    )

    return save("assignments", record)


# --------------------------------------------------
# GET ASSIGNMENT
# --------------------------------------------------

def assignment(record_id):

    rows = q(
        "SELECT * FROM assignments WHERE id=%s",
        (record_id,)
    )

    if not rows:

        raise Err("Assignment not found", 404)

    mine(rows[0]["base_id"])

    lock(rows[0]["base_id"])

    return q(

        """
        SELECT *
        FROM assignments
        WHERE id=%s
        FOR UPDATE
        """,

        (record_id,)

    )[0]


# --------------------------------------------------
# RETURN OR EXPEND ASSIGNED STOCK
# --------------------------------------------------

def draw(record, column, quantity):

    available = (
        record["quantity"]
        - record["returned"]
        - record["expended"]
    )

    if quantity > available:

        raise Err(
            "Quantity exceeds what is still assigned",
            409
        )

    run(

        f"""
        UPDATE assignments
        SET {column}={column}+%s
        WHERE id=%s
        """,

        (quantity, record["id"])
    )

    audit(

        "UPDATE",

        "assignments",

        {
            "id": record["id"],
            column: record[column]
        },

        {
            "id": record["id"],
            column: record[column] + quantity
        }

    )


@app.post("/api/assignments/<int:i>/return")
@auth(ADMIN, CMD)
def give_back(i):

    quantity = num(body(), "quantity")

    record = assignment(i)

    draw(
        record,
        "returned",
        quantity
    )

    db().commit()

    return jsonify({"ok": True})


# --------------------------------------------------
# ADD EXPENDITURE
# --------------------------------------------------

@app.post("/api/expenditures")
@auth(ADMIN, CMD)
def add_expenditure():

    data = body()

    reason = text(
        data,
        "reason",
        200
    )

    if data.get("assignment_id"):

        record = assignment(
            num(data, "assignment_id")
        )

        quantity = num(data, "quantity")

        date = day(data.get("date"))

        if date < record["date"]:

            raise Err(
                "date is before the assignment"
            )

        draw(
            record,
            "expended",
            quantity
        )

        movement = {

            "base_id": record["base_id"],

            "equipment_id": record["equipment_id"],

            "quantity": quantity,

            "date": date,

            "assignment_id": record["id"]

        }

    else:

        movement = {

            "base_id": num(data, "base_id"),

            **common(data)

        }

        mine(movement["base_id"])

        lock(movement["base_id"])

        need(
            movement["base_id"],
            movement["equipment_id"],
            movement["date"],
            movement["quantity"]
        )

    movement["reason"] = reason

    return save(
        "expenditures",
        movement
    )


# --------------------------------------------------
# DASHBOARD
# --------------------------------------------------

@app.get("/api/dashboard")
@auth()
def dashboard():

    args = request.args

    start = (
        day(args["from"])
        if args.get("from")
        else dt.date(1900, 1, 1)
    )

    end = (
        day(args["to"])
        if args.get("to")
        else dt.date.today()
    )

    if start > end:

        raise Err(
            "from must not be after to"
        )

    base = args.get(
        "base_id",
        type=int
    )

    equipment = args.get(
        "equipment_id",
        type=int
    )

    if g.user["role"] != ADMIN:

        if base and base != g.user["base_id"]:

            raise Err(
                "Not permitted for this base",
                403
            )

        base = g.user["base_id"]

    conditions = ["d<=%s"]

    params = [end]

    if base:

        conditions.append("b=%s")

        params.append(base)

    if equipment:

        conditions.append("e=%s")

        params.append(equipment)

    output = dict.fromkeys(
        ["opening", *SIGN],
        0
    )

    by_equipment = {}

    names = {

        row["id"]: row["name"]

        for row in q(
            "SELECT * FROM equipment"
        )

    }

    rows = q(

        f"""
        SELECT b,e,d,k,n
        FROM {MOVES}
        WHERE {" AND ".join(conditions)}
        """,

        params
    )

    for row in rows:

        item = by_equipment.setdefault(

            row["e"],

            {

                "equipment": names[row["e"]],

                **dict.fromkeys(
                    ["opening", *SIGN],
                    0
                )

            }

        )

        key = (
            "opening"
            if row["d"] < start
            else row["k"]
        )

        value = row["n"] * (

            SIGN[row["k"]]
            if key == "opening"
            else 1

        )

        item[key] += value

        output[key] += value

    for item in [output, *by_equipment.values()]:

        item["net_movement"] = (

            item["purchases"]

            + item["transfer_in"]

            - item["transfer_out"]

        )

        item["closing"] = (

            item["opening"]

            + item["net_movement"]

            - item["expended"]

        )

    assignment_conditions = ["date<=%s"]

    assignment_params = [end]

    if base:

        assignment_conditions.append(
            "base_id=%s"
        )

        assignment_params.append(base)

    if equipment:

        assignment_conditions.append(
            "equipment_id=%s"
        )

        assignment_params.append(equipment)

    assigned = q(

        f"""
        SELECT COALESCE(
            SUM(quantity-returned-expended),
            0
        ) n

        FROM assignments

        WHERE {" AND ".join(assignment_conditions)}
        """,

        assignment_params

    )[0]["n"]

    output["assigned"] = int(assigned)

    return jsonify({

        **output,

        "by_equipment": list(
            by_equipment.values()
        )

    })


# --------------------------------------------------
# BASES
# --------------------------------------------------

@app.get("/api/bases")
@auth()
def bases():

    return jsonify(
        q(
            "SELECT * FROM bases ORDER BY name"
        )
    )


# --------------------------------------------------
# EQUIPMENT
# --------------------------------------------------

@app.get("/api/equipment")
@auth()
def equipment():

    return jsonify(
        q(
            "SELECT * FROM equipment ORDER BY name"
        )
    )


# --------------------------------------------------
# USERS
# --------------------------------------------------

@app.get("/api/users")
@auth(ADMIN)
def users():

    return jsonify(

        q(
            """
            SELECT
                u.id,
                u.username,
                r.name role,
                u.base_id

            FROM users u

            JOIN roles r
            ON r.id=u.role_id
            """
        )

    )


# --------------------------------------------------
# AUDIT LOGS
# --------------------------------------------------

@app.get("/api/audit")
@auth(ADMIN)
def logs():

    rows = q(

        """
        SELECT *
        FROM audit_logs
        ORDER BY id DESC
        LIMIT 200
        """

    )

    return jsonify([

        {
            **row,

            "created_at": str(
                row["created_at"]
            )

        }

        for row in rows

    ])


# --------------------------------------------------
# ADD BASE OR EQUIPMENT
# --------------------------------------------------

@app.post("/api/<any(bases,equipment):kind>")
@auth(ADMIN)
def add_named(kind):

    name = text(
        body(),
        "name",
        80
    )

    record_id = run(

        f"""
        INSERT INTO {kind}(name)
        VALUES(%s)
        """,

        (name,)

    )

    audit(

        "CREATE",

        kind,

        None,

        {
            "id": record_id,
            "name": name
        }

    )

    db().commit()

    return jsonify({
        "id": record_id
    }), 201


# --------------------------------------------------
# CREATE USER
# --------------------------------------------------

@app.post("/api/users")
@auth(ADMIN)
def add_user():

    data = body()

    username = text(
        data,
        "username"
    )

    password = str(
        data.get("password", "")
    )

    role_name = str(
        data.get("role", "")
    )

    role = q(

        "SELECT * FROM roles WHERE name=%s",

        (role_name,)

    )

    if not role or len(password) < 8:

        raise Err(
            "Valid role and password of 8+ characters required"
        )

    base = (

        None

        if role_name == ADMIN

        else num(data, "base_id")

    )

    if base is not None:

        lock(base)

    record_id = run(

        """
        INSERT INTO users
        (
            username,
            password_hash,
            role_id,
            base_id
        )

        VALUES (%s,%s,%s,%s)
        """,

        (

            username,

            generate_password_hash(password),

            role[0]["id"],

            base

        )

    )

    audit(

        "CREATE",

        "users",

        None,

        {

            "id": record_id,

            "username": username,

            "role": role_name,

            "base_id": base

        }

    )

    db().commit()

    return jsonify({
        "id": record_id
    }), 201


# --------------------------------------------------
# START APPLICATION
# --------------------------------------------------

if __name__ == "__main__":

    port = int(
        os.getenv("PORT", 5000)
    )

    app.run(

        host="127.0.0.1",

        port=port,

        debug=False

    )
