from django.db import migrations

SQL = """
CREATE FUNCTION approvals_immutable() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION '% is append-only', TG_TABLE_NAME; END; $$ LANGUAGE plpgsql;
CREATE TRIGGER revision_immutable BEFORE UPDATE OR DELETE ON approvals_timesheetrevision
  FOR EACH ROW EXECUTE FUNCTION approvals_immutable();
CREATE TRIGGER event_immutable BEFORE UPDATE OR DELETE ON approvals_approvalevent
  FOR EACH ROW EXECUTE FUNCTION approvals_immutable();
"""
REVERSE = """
DROP TRIGGER event_immutable ON approvals_approvalevent;
DROP TRIGGER revision_immutable ON approvals_timesheetrevision;
DROP FUNCTION approvals_immutable();
"""


class Migration(migrations.Migration):
    dependencies = [("approvals", "0001_initial")]
    operations = [migrations.RunSQL(SQL, REVERSE)]
