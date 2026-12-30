"""Samostatná evidencia pracovných pomerov a dohôd.

Pridáva pracovné vzťahy oddelené od multiskill priradení k oddeleniam.
Existujúcemu zamestnancovi vytvorí jeden predvolený pracovný pomer a
existujúce smeny/šablóny naň naviaže bez zmeny ich obsahu.

Revision ID: d1e2f3a4b5c6
Revises: c0d1e2f3a465
Create Date: 2026-12-29 21:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = "d1e2f3a4b5c6"
down_revision = "c0d1e2f3a465"
branch_labels = None
depends_on = None


def _is_sqlite():
    return op.get_bind().dialect.name == "sqlite"


def upgrade():
    bind = op.get_bind()

    op.create_table(
        "employment_relationships",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("employee_id", sa.Integer(), nullable=False),
        sa.Column("relationship_type", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("weekly_hours", sa.Float(), nullable=True),
        sa.Column("valid_from", sa.String(), nullable=True),
        sa.Column("valid_to", sa.String(), nullable=True),
        sa.Column("is_default", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "student_status_confirmed",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column("created_at", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(
            ["employee_id"], ["employees.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_employment_relationships_employee_id",
        "employment_relationships",
        ["employee_id"],
    )

    op.add_column(
        "employees", sa.Column("birth_date", sa.String(), nullable=True)
    )
    if _is_sqlite():
        # Priame ALTER TABLE ADD COLUMN v SQLite zachová existujúce
        # referencie shift_swaps -> shifts. Batch prebudovanie shifts by
        # mohlo spustiť ON DELETE SET NULL na historických výmenách.
        bind.exec_driver_sql(
            "ALTER TABLE shifts ADD COLUMN employment_relationship_id "
            "INTEGER REFERENCES employment_relationships(id) ON DELETE SET NULL"
        )
    else:
        op.add_column(
            "shifts",
            sa.Column(
                "employment_relationship_id",
                sa.Integer(),
                sa.ForeignKey(
                    "employment_relationships.id",
                    name="fk_shifts_employment_relationship_id",
                    ondelete="SET NULL",
                ),
                nullable=True,
            ),
        )
    op.create_index(
        "ix_shifts_employment_relationship_id",
        "shifts",
        ["employment_relationship_id"],
    )
    if _is_sqlite():
        bind.exec_driver_sql(
            "ALTER TABLE shift_template_entries "
            "ADD COLUMN employment_relationship_id INTEGER "
            "REFERENCES employment_relationships(id) ON DELETE SET NULL"
        )
    else:
        op.add_column(
            "shift_template_entries",
            sa.Column(
                "employment_relationship_id",
                sa.Integer(),
                sa.ForeignKey(
                    "employment_relationships.id",
                    name="fk_shift_template_entries_employment_relationship_id",
                    ondelete="SET NULL",
                ),
                nullable=True,
            ),
        )
    op.create_index(
        "ix_shift_template_entries_employment_relationship_id",
        "shift_template_entries",
        ["employment_relationship_id"],
    )

    relationships = sa.Table(
        "employment_relationships",
        sa.MetaData(),
        autoload_with=bind,
    )
    employees = bind.execute(
        sa.text("SELECT id, position, weekly_hours FROM employees ORDER BY id")
    ).mappings()

    for employee in employees:
        result = bind.execute(
            relationships.insert().values(
                employee_id=employee["id"],
                relationship_type="employment",
                title=employee["position"] or "Pôvodný pracovný pomer",
                weekly_hours=employee["weekly_hours"],
                valid_from=None,
                valid_to=None,
                is_default=1,
                student_status_confirmed=0,
            )
        )
        relationship_id = result.inserted_primary_key[0]
        bind.execute(
            sa.text(
                "UPDATE shifts SET employment_relationship_id = :rid "
                "WHERE employee_id = :eid"
            ),
            {"rid": relationship_id, "eid": employee["id"]},
        )
        bind.execute(
            sa.text(
                "UPDATE shift_template_entries "
                "SET employment_relationship_id = :rid "
                "WHERE employee_id = :eid"
            ),
            {"rid": relationship_id, "eid": employee["id"]},
        )


def downgrade():
    bind = op.get_bind()
    op.drop_index(
        "ix_shift_template_entries_employment_relationship_id",
        table_name="shift_template_entries",
    )
    op.drop_index(
        "ix_shifts_employment_relationship_id", table_name="shifts"
    )

    if _is_sqlite():
        bind.exec_driver_sql(
            "ALTER TABLE shift_template_entries "
            "DROP COLUMN employment_relationship_id"
        )
        bind.exec_driver_sql(
            "ALTER TABLE shifts DROP COLUMN employment_relationship_id"
        )
    else:
        with op.batch_alter_table("shift_template_entries") as batch_op:
            batch_op.drop_constraint(
                "fk_shift_template_entries_employment_relationship_id",
                type_="foreignkey",
            )
            batch_op.drop_column("employment_relationship_id")

        with op.batch_alter_table("shifts") as batch_op:
            batch_op.drop_constraint(
                "fk_shifts_employment_relationship_id", type_="foreignkey"
            )
            batch_op.drop_column("employment_relationship_id")

    if _is_sqlite():
        bind.exec_driver_sql("ALTER TABLE employees DROP COLUMN birth_date")
    else:
        op.drop_column("employees", "birth_date")
    op.drop_index(
        "ix_employment_relationships_employee_id",
        table_name="employment_relationships",
    )
    op.drop_table("employment_relationships")
