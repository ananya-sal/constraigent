-- Initialize schemas for trust boundary separation.
-- "restricted" schema: PII / identity data (HR admin only)
-- "public" schema: analytics-safe data (dashboard, exports)

CREATE SCHEMA IF NOT EXISTS restricted;

-- Grant restrictive access (in production, use separate roles)
COMMENT ON SCHEMA restricted IS
  'Contains PII: PersonIdentity, EmployeeTagProfile. HR-admin access only.';
