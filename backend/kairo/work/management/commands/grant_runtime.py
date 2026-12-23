from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    help = "Grant minimum application access after stack migrations."

    def handle(self, *args, **options):
        with connection.cursor() as c:
            c.execute("""
            GRANT SELECT ON accounts_user,auth_permission,auth_group,
                auth_group_permissions,accounts_user_groups,accounts_user_user_permissions,
                django_content_type,django_migrations TO kairo_runtime;
            GRANT UPDATE(last_login,password) ON accounts_user TO kairo_runtime;
            GRANT SELECT,INSERT,UPDATE ON applications_application,applications_mailevent TO kairo_runtime;
            GRANT SELECT,INSERT ON applications_correction,applications_commitmentrevision TO kairo_runtime;
            GRANT SELECT,INSERT,UPDATE ON applications_reminderintent TO kairo_runtime;
            GRANT USAGE ON SEQUENCE applications_reminderintent_id_seq TO kairo_runtime;
            GRANT SELECT,INSERT,UPDATE,DELETE ON django_session,accounts_preferences,
                work_job,work_commandreceipt,work_outbox,
                mailbox_mailbox,mailbox_syncrun,mailbox_communication,mailbox_credential TO kairo_runtime;
            """)
