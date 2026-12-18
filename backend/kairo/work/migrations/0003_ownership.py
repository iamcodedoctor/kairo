from django.db import migrations

tables = ("accounts_preferences", "work_job", "work_commandreceipt", "work_outbox")


class Migration(migrations.Migration):
    dependencies = [("work", "0002_delivery"), ("accounts", "0002_preferences")]
    operations = [
        migrations.RunSQL(
            f"""ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
                ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
                CREATE POLICY owner_only ON {table}
                USING (owner_id = NULLIF(current_setting('kairo.owner_id',true),'')::uuid);""",
            f"""DROP POLICY owner_only ON {table};
                ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;
                ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;""",
        )
        for table in tables
    ] + [
        migrations.RunSQL(
            f"""ALTER TABLE {table} ADD CONSTRAINT owner_job
                FOREIGN KEY (owner_id,job_id) REFERENCES work_job(owner_id,id)
                DEFERRABLE INITIALLY DEFERRED""",
            f"ALTER TABLE {table} DROP CONSTRAINT owner_job",
        )
        for table in ("work_commandreceipt", "work_outbox")
    ]
