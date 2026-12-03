"""OpenAPI is generated from the live app with summaries, tags and examples."""


async def test_every_operation_has_a_summary_and_a_tag(client):
    spec = (await client.get("/openapi.json")).json()
    operations = [(m, op) for path_item in spec["paths"].values() for m, op in path_item.items()]
    assert len(operations) >= 15
    for method, operation in operations:
        assert operation.get("summary"), method
        assert operation.get("tags"), method


async def test_swagger_ui_is_served(client):
    response = await client.get("/docs")
    assert response.status_code == 200 and "swagger" in response.text.lower()


async def test_request_bodies_carry_examples(client):
    spec = (await client.get("/openapi.json")).json()
    schema = spec["components"]["schemas"]["RunCreate"]
    assert schema["additionalProperties"] is False
    assert schema["properties"]["task"].get("examples")


async def test_operation_ids_are_unique(client):
    spec = (await client.get("/openapi.json")).json()
    ids = [op["operationId"] for path_item in spec["paths"].values() for op in path_item.values()]
    assert len(ids) == len(set(ids))
