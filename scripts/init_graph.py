from apps.api.config import settings
from services.graph_engine.graph import driver

NODE_TYPES = (
    "Account",
    "Customer",
    "Device",
    "IPAddress",
    "Beneficiary",
    "Merchant",
    "Transaction",
)


def main():
    config = settings()
    if not config.neo4j_uri:
        raise SystemExit("NEO4J_URI is required")
    graph = driver(config.neo4j_uri, config.neo4j_user, config.neo4j_password)
    with graph.session() as session:
        for label in NODE_TYPES:
            session.run(
                f"CREATE CONSTRAINT finshield_{label.lower()} IF NOT EXISTS "
                f"FOR (node:{label}) REQUIRE (node.org, node.id) IS UNIQUE",
            ).consume()
    graph.close()


if __name__ == "__main__":
    main()
