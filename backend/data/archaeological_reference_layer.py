"""Legacy archaeological reference layer; database schema is not recoverable."""


class ArchaeologicalReferenceLayer:
    """Manage a PostgreSQL connection for archaeological reference data."""

    def __init__(self, db_connection_string: str):
        self.conn_string = db_connection_string
        self.conn = None

    def connect(self) -> None:
        """Connect to PostgreSQL."""
        if self.conn is None or self.conn.closed:
            import psycopg2

            self.conn = psycopg2.connect(self.conn_string)

    def close(self) -> None:
        """Close the PostgreSQL connection if one is open."""
        if self.conn is not None and not self.conn.closed:
            self.conn.close()

    def setup_database(self) -> None:
        """Fail explicitly until a reviewed database schema is restored."""
        raise NotImplementedError(
            "The recovered legacy module contains an incomplete SQL schema; "
            "database initialization must be implemented before use."
        )
