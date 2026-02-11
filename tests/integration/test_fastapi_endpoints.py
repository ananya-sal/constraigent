"""Integration tests for FastAPI endpoints.

Covers:
- GET /health returns 200 with {"status": "ok"}
- GET /api/dashboard/rollups returns 200 with valid JSON
- GET /api/dashboard/export/occurrences returns 200 with CSV content type
- CSV headers do NOT contain "name" or "email" (privacy check)
- GET /api/dashboard/export/canonicals returns 200 with CSV
- GET /api/dashboard/export/rollups returns 200 with CSV
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from src.app import app


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def client() -> TestClient:
    """Create a TestClient for the FastAPI application."""
    return TestClient(app)


# ---------------------------------------------------------------------------
# Health endpoint
# ---------------------------------------------------------------------------

class TestHealthEndpoint:
    """Tests for the /health endpoint."""

    def test_health_returns_200(self, client: TestClient) -> None:
        """GET /health should return HTTP 200."""
        response = client.get("/health")
        assert response.status_code == 200

    def test_health_returns_ok_status(self, client: TestClient) -> None:
        """GET /health should return {"status": "ok"}."""
        response = client.get("/health")
        data = response.json()
        assert data == {"status": "ok"}


# ---------------------------------------------------------------------------
# Dashboard rollups endpoint
# ---------------------------------------------------------------------------

class TestRollupsEndpoint:
    """Tests for the /api/dashboard/rollups endpoint."""

    def test_rollups_returns_200(self, client: TestClient) -> None:
        """GET /api/dashboard/rollups should return HTTP 200."""
        response = client.get("/api/dashboard/rollups")
        assert response.status_code == 200

    def test_rollups_returns_valid_json(self, client: TestClient) -> None:
        """GET /api/dashboard/rollups should return valid JSON with expected keys."""
        response = client.get("/api/dashboard/rollups")
        data = response.json()

        assert isinstance(data, dict)
        # DashboardData fields
        assert "rollups" in data
        assert "rollup_table" in data
        assert "top_constraints" in data
        assert "total_hours" in data
        assert "total_priority" in data
        assert "total_people_affected" in data
        assert "total_constraints" in data

    def test_rollups_totals_are_numeric(self, client: TestClient) -> None:
        """Totals in the rollups response should be numeric values."""
        response = client.get("/api/dashboard/rollups")
        data = response.json()

        assert isinstance(data["total_hours"], (int, float))
        assert isinstance(data["total_priority"], (int, float))
        assert isinstance(data["total_people_affected"], int)
        assert isinstance(data["total_constraints"], int)

    def test_rollups_lists_are_lists(self, client: TestClient) -> None:
        """List fields in the rollups response should be lists."""
        response = client.get("/api/dashboard/rollups")
        data = response.json()

        assert isinstance(data["rollups"], list)
        assert isinstance(data["rollup_table"], list)
        assert isinstance(data["top_constraints"], list)


# ---------------------------------------------------------------------------
# Export occurrences endpoint
# ---------------------------------------------------------------------------

class TestExportOccurrences:
    """Tests for the /api/dashboard/export/occurrences endpoint."""

    def test_export_occurrences_returns_200(self, client: TestClient) -> None:
        """GET /api/dashboard/export/occurrences should return HTTP 200."""
        response = client.get("/api/dashboard/export/occurrences")
        assert response.status_code == 200

    def test_export_occurrences_content_type_is_csv(self, client: TestClient) -> None:
        """The response content type should be text/csv."""
        response = client.get("/api/dashboard/export/occurrences")
        content_type = response.headers.get("content-type", "")
        assert "text/csv" in content_type

    def test_export_occurrences_has_content_disposition(self, client: TestClient) -> None:
        """The response should include a Content-Disposition header for download."""
        response = client.get("/api/dashboard/export/occurrences")
        disposition = response.headers.get("content-disposition", "")
        assert "attachment" in disposition
        assert "occurrences.csv" in disposition

    def test_export_occurrences_csv_headers_no_name(self, client: TestClient) -> None:
        """CSV headers must NOT contain 'name' — privacy requirement."""
        response = client.get("/api/dashboard/export/occurrences")
        csv_text = response.text
        # The first line contains CSV headers
        header_line = csv_text.split("\n")[0].lower()
        headers = [h.strip() for h in header_line.split(",")]

        for header in headers:
            assert "name" not in header, (
                f"CSV header '{header}' contains 'name' which violates privacy. "
                f"Full headers: {headers}"
            )

    def test_export_occurrences_csv_headers_no_email(self, client: TestClient) -> None:
        """CSV headers must NOT contain 'email' — privacy requirement."""
        response = client.get("/api/dashboard/export/occurrences")
        csv_text = response.text
        header_line = csv_text.split("\n")[0].lower()
        headers = [h.strip() for h in header_line.split(",")]

        for header in headers:
            assert "email" not in header, (
                f"CSV header '{header}' contains 'email' which violates privacy. "
                f"Full headers: {headers}"
            )

    def test_export_occurrences_csv_has_header_row(self, client: TestClient) -> None:
        """Even with no data, the CSV should contain a header row."""
        response = client.get("/api/dashboard/export/occurrences")
        csv_text = response.text.strip()
        # At minimum, the header row should be present
        assert len(csv_text) > 0
        lines = csv_text.split("\n")
        assert len(lines) >= 1  # At least the header row


# ---------------------------------------------------------------------------
# Export canonicals endpoint
# ---------------------------------------------------------------------------

class TestExportCanonicals:
    """Tests for the /api/dashboard/export/canonicals endpoint."""

    def test_export_canonicals_returns_200(self, client: TestClient) -> None:
        """GET /api/dashboard/export/canonicals should return HTTP 200."""
        response = client.get("/api/dashboard/export/canonicals")
        assert response.status_code == 200

    def test_export_canonicals_content_type_is_csv(self, client: TestClient) -> None:
        """The response content type should be text/csv."""
        response = client.get("/api/dashboard/export/canonicals")
        content_type = response.headers.get("content-type", "")
        assert "text/csv" in content_type

    def test_export_canonicals_has_content_disposition(self, client: TestClient) -> None:
        """The response should include a Content-Disposition header for download."""
        response = client.get("/api/dashboard/export/canonicals")
        disposition = response.headers.get("content-disposition", "")
        assert "attachment" in disposition
        assert "canonicals.csv" in disposition

    def test_export_canonicals_csv_has_header_row(self, client: TestClient) -> None:
        """Even with no data, the CSV should contain a header row."""
        response = client.get("/api/dashboard/export/canonicals")
        csv_text = response.text.strip()
        assert len(csv_text) > 0
        lines = csv_text.split("\n")
        assert len(lines) >= 1

    def test_export_canonicals_csv_headers_no_pii(self, client: TestClient) -> None:
        """CSV headers must NOT contain PII fields like 'name' or 'email'."""
        response = client.get("/api/dashboard/export/canonicals")
        csv_text = response.text
        header_line = csv_text.split("\n")[0].lower()
        headers = [h.strip() for h in header_line.split(",")]

        for header in headers:
            assert "name" not in header or header in (
                "canonical_id", "trend_label",
            ), (
                f"CSV header '{header}' may contain PII-related field. "
                f"Full headers: {headers}"
            )
            assert "email" not in header, (
                f"CSV header '{header}' contains 'email'. Full headers: {headers}"
            )


# ---------------------------------------------------------------------------
# Export rollups endpoint
# ---------------------------------------------------------------------------

class TestExportRollups:
    """Tests for the /api/dashboard/export/rollups endpoint."""

    def test_export_rollups_returns_200(self, client: TestClient) -> None:
        """GET /api/dashboard/export/rollups should return HTTP 200."""
        response = client.get("/api/dashboard/export/rollups")
        assert response.status_code == 200

    def test_export_rollups_content_type_is_csv(self, client: TestClient) -> None:
        """The response content type should be text/csv."""
        response = client.get("/api/dashboard/export/rollups")
        content_type = response.headers.get("content-type", "")
        assert "text/csv" in content_type

    def test_export_rollups_has_content_disposition(self, client: TestClient) -> None:
        """The response should include a Content-Disposition header for download."""
        response = client.get("/api/dashboard/export/rollups")
        disposition = response.headers.get("content-disposition", "")
        assert "attachment" in disposition
        assert "rollups.csv" in disposition

    def test_export_rollups_csv_has_header_row(self, client: TestClient) -> None:
        """Even with no data, the CSV should contain a header row."""
        response = client.get("/api/dashboard/export/rollups")
        csv_text = response.text.strip()
        assert len(csv_text) > 0
        lines = csv_text.split("\n")
        assert len(lines) >= 1

    def test_export_rollups_csv_headers_no_pii(self, client: TestClient) -> None:
        """Rollup CSV headers must NOT contain PII fields."""
        response = client.get("/api/dashboard/export/rollups")
        csv_text = response.text
        header_line = csv_text.split("\n")[0].lower()
        headers = [h.strip() for h in header_line.split(",")]

        for header in headers:
            assert "email" not in header, (
                f"CSV header '{header}' contains 'email'. Full headers: {headers}"
            )
        # "name" should not appear as a standalone concept (display_name, person_name, etc.)
        pii_name_headers = [
            h for h in headers
            if "name" in h and h not in ("pyramid_tag", "pyramid_subtag")
        ]
        assert pii_name_headers == [], (
            f"CSV headers contain potential PII name fields: {pii_name_headers}"
        )
