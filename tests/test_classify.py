import pytest
from src.ingest import MetadataParser
from src.agent.classify_agent import ClassifyAgent


def test_classify_heuristic():
    dataset, report = MetadataParser.parse_csv("data/sample_upload_clean.csv")
    agent = ClassifyAgent()
    res = agent.classify_heuristic(dataset)

    assert len(res.tables) == 3
    table_names = {t.table_name.upper() for t in res.tables}
    assert "BILLTO" in table_names
    assert "SHIPTO" in table_names
    assert "INVLIN" in table_names

    # Verify column classification properties
    for t in res.tables:
        assert len(t.columns) > 0
        assert len(t.business_keys) > 0
        for c in t.columns:
            assert c.semantic_type in ["identifier", "date", "amount", "status_code", "pii", "audit", "text", "metric"]
            assert c.suggested_snake_name is not None
