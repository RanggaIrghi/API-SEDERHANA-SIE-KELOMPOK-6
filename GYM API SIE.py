import os
from datetime import date
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import psycopg2
from psycopg2 import errors
from psycopg2.extras import RealDictCursor

load_dotenv(override=True)

app = FastAPI(title="Body Gym API")


def get_db_connection():
    return psycopg2.connect(
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
    )


class TrainerPayLoad(BaseModel):
    full_name: str
    specialty: Optional[str] = None
    phone: Optional[str] = None
    hire_date: Optional[date] = None


@app.get("/")
def root():
    return {"status": "ok", "message": "Body Gym API Berjalan"}


@app.post("/trainers", status_code=201)
def create_trainer(payload: TrainerPayLoad):
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cur.execute(
            """
            INSERT INTO trainers (full_name, specialty, phone, hire_date)
            VALUES (%s, %s, %s, COALESCE(%s, CURRENT_DATE))
            RETURNING trainer_id, full_name, specialty, phone, hire_date;
            """,
            (payload.full_name, payload.specialty, payload.phone, payload.hire_date),
        )
        new_trainer = cur.fetchone()
        conn.commit()
        return new_trainer
    except errors.UniqueViolation:
        conn.rollback()
        raise HTTPException(status_code=409, detail="Nomor telepon sudah terdaftar")
    finally:
        cur.close()
        conn.close()


@app.get("/trainers")
def get_all_trainers():
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cur.execute(
            """
            SELECT trainer_id, full_name, specialty, phone, hire_date
            FROM trainers
            ORDER BY trainer_id;
            """
        )
        return cur.fetchall()
    finally:
        cur.close()
        conn.close()


@app.get("/trainers/{trainer_id}")
def get_trainer_by_id(trainer_id: int):
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cur.execute(
            """
            SELECT trainer_id, full_name, specialty, phone, hire_date
            FROM trainers
            WHERE trainer_id = %s;
            """,
            (trainer_id,),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Trainer tidak ditemukan")
        return row
    finally:
        cur.close()
        conn.close()


@app.put("/trainers/{trainer_id}")
def update_trainer(trainer_id: int, payload: TrainerPayLoad):
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cur.execute(
            """
            UPDATE trainers
            SET full_name = %s,
                specialty = %s,
                phone = %s,
                hire_date = COALESCE(%s, hire_date)
            WHERE trainer_id = %s
            RETURNING trainer_id, full_name, specialty, phone, hire_date;
            """,
            (
                payload.full_name,
                payload.specialty,
                payload.phone,
                payload.hire_date,
                trainer_id,
            ),
        )
        updated = cur.fetchone()
        if not updated:
            conn.rollback()
            raise HTTPException(status_code=404, detail="Trainer tidak ditemukan")
        conn.commit()
        return updated
    except errors.UniqueViolation:
        conn.rollback()
        raise HTTPException(
            status_code=409, detail="Nomor telepon sudah dipakai trainer lain"
        )
    finally:
        cur.close()
        conn.close()


@app.delete("/trainers/{trainer_id}")
def delete_trainer(trainer_id: int):
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cur.execute(
            """
            DELETE FROM trainers
            WHERE trainer_id = %s
            RETURNING trainer_id, full_name;
            """,
            (trainer_id,),
        )
        deleted = cur.fetchone()
        if not deleted:
            conn.rollback()
            raise HTTPException(status_code=404, detail="Trainer tidak ditemukan")
        conn.commit()
        return {
            "message": (
                f"Trainer '{deleted['full_name']}' (ID {deleted['trainer_id']})"
                " berhasil dihapus"
            )
        }
    finally:
        cur.close()
        conn.close()


def group_member_subscriptions(rows):
    members_map = {}
    for row in rows:
        mid = row["member_id"]
        if mid not in members_map:
            members_map[mid] = {
                "member_id": mid,
                "full_name": row["full_name"],
                "email": row["email"],
                "phone": row["phone"],
                "join_date": row["join_date"],
                "trainer_id": row["trainer_id"],
                "subscriptions": [],
            }
        if row["subscription_id"] is not None:
            members_map[mid]["subscriptions"].append(
                {
                    "subscription_id": row["subscription_id"],
                    "plan_id": row["plan_id"],
                    "plan_name": row["plan_name"],
                    "duration_months": row["duration_months"],
                    "price": float(row["price"]) if row["price"] is not None else None,
                    "start_date": row["start_date"],
                    "end_date": row["end_date"],
                    "status": row["status"],
                }
            )
    return list(members_map.values())


@app.get("/members/subscriptions")
def get_all_member_subscriptions():
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cur.execute(
            """
            SELECT m.member_id, m.full_name, m.email, m.phone, m.join_date, m.trainer_id,
                   s.subscription_id, s.plan_id, p.plan_name, p.duration_months, p.price,
                   s.start_date, s.end_date, s.status
            FROM members m
            LEFT JOIN subscriptions s ON m.member_id = s.member_id
            LEFT JOIN membership_plans p ON s.plan_id = p.plan_id
            ORDER BY m.member_id, s.subscription_id;
            """
        )
        rows = cur.fetchall()
        return group_member_subscriptions(rows)
    finally:
        cur.close()
        conn.close()


@app.get("/members/{member_id}/subscriptions")
def get_member_subscriptions_by_id(member_id: int):
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=RealDictCursor)
    try:
        cur.execute(
            """
            SELECT m.member_id, m.full_name, m.email, m.phone, m.join_date, m.trainer_id,
                   s.subscription_id, s.plan_id, p.plan_name, p.duration_months, p.price,
                   s.start_date, s.end_date, s.status
            FROM members m
            LEFT JOIN subscriptions s ON m.member_id = s.member_id
            LEFT JOIN membership_plans p ON s.plan_id = p.plan_id
            WHERE m.member_id = %s
            ORDER BY s.subscription_id;
            """,
            (member_id,),
        )
        rows = cur.fetchall()
        if not rows:
            raise HTTPException(status_code=404, detail="Member tidak ditemukan")
        return group_member_subscriptions(rows)[0]
    finally:
        cur.close()
        conn.close()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)