from django.db import migrations

tables = ("mailbox_mailbox","mailbox_syncrun","mailbox_communication")


class Migration(migrations.Migration):
    dependencies=[("mailbox","0001_initial")]
    operations=[
        migrations.RunSQL(
            f"""ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
                ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
                CREATE POLICY owner_only ON {table}
                USING (owner_id = NULLIF(current_setting('kairo.owner_id',true),'')::uuid);""",
            f"""DROP POLICY owner_only ON {table};
                ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;
                ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;""",
        ) for table in tables
    ] + [
        migrations.RunSQL(
            f"""ALTER TABLE {table} ADD CONSTRAINT owner_mailbox FOREIGN KEY (owner_id,mailbox_id)
                REFERENCES mailbox_mailbox(owner_id,id) DEFERRABLE INITIALLY DEFERRED""",
            f"ALTER TABLE {table} DROP CONSTRAINT owner_mailbox",
        ) for table in tables[1:]
    ]
