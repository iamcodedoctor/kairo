from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("applications","0001_initial")]
    operations = [
        migrations.RunSQL(
            """ALTER TABLE applications_application ENABLE ROW LEVEL SECURITY;
               ALTER TABLE applications_application FORCE ROW LEVEL SECURITY;
               CREATE POLICY owner_only ON applications_application
               USING (owner_id = NULLIF(current_setting('kairo.owner_id', true),'')::uuid);""",
            """DROP POLICY owner_only ON applications_application;
               ALTER TABLE applications_application NO FORCE ROW LEVEL SECURITY;
               ALTER TABLE applications_application DISABLE ROW LEVEL SECURITY;""",
        )
    ]
