def _create_document(client, text: str, lang: str = "en") -> dict:
    response = client.post("/v1/documents", json={"text": text, "lang": lang})
    assert response.status_code == 201
    return response.json()


def _analyze_version(client, version_id: int) -> int:
    response = client.post(f"/v1/versions/{version_id}/analyze")
    assert response.status_code == 200
    return response.json()["analysis_id"]


def test_create_document_returns_ids(client):
    payload = _create_document(client, "Alice really quickly moved to town.")
    assert payload["document_id"] > 0
    assert payload["version_id"] > 0


def test_create_version_via_delete_span_patch(client):
    created = _create_document(client, "Hello brave new world.")
    document_id = created["document_id"]

    create_version = client.post(
        f"/v1/documents/{document_id}/versions",
        json={"patch": [{"op": "delete_span", "start": 6, "end": 12}]},
    )
    assert create_version.status_code == 201
    version_id = create_version.json()["version_id"]

    read_version = client.get(f"/v1/versions/{version_id}")
    assert read_version.status_code == 200
    assert read_version.json()["text"] == "Hello new world."


def test_analyze_version_persists_offsets(client):
    created = _create_document(client, "I write quickly.")
    analysis_id = _analyze_version(client, created["version_id"])

    analysis_response = client.get(f"/v1/analyses/{analysis_id}")
    assert analysis_response.status_code == 200
    payload = analysis_response.json()["payload"]
    assert payload["tokens"]
    first_token = payload["tokens"][0]
    assert "start" in first_token
    assert "end" in first_token
    assert "token_sentence_i" in first_token


def test_adverbs_tool_creates_findings(client):
    created = _create_document(client, "Alice really quickly moved.")
    analysis_id = _analyze_version(client, created["version_id"])

    adverbs_response = client.get(f"/v1/analyses/{analysis_id}/tools/adverbs")
    assert adverbs_response.status_code == 200
    assert len(adverbs_response.json()["items"]) >= 1

    findings_response = client.get(f"/v1/analyses/{analysis_id}/findings?pass=WORD")
    assert findings_response.status_code == 200
    assert any(item["type"] == "ADVERB" for item in findings_response.json()["items"])


def test_remove_adverbs_action_creates_new_version(client):
    created = _create_document(client, "Alice really quickly moved.")
    source_version_id = created["version_id"]

    response = client.post(
        f"/v1/versions/{source_version_id}/actions/remove_adverbs",
        json={"constraints": {"voice_lock": True, "no_new_facts": True}},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["action_id"] > 0
    assert payload["new_version_id"] != source_version_id
    assert isinstance(payload["patch"], list)
    assert isinstance(payload["diff"], str)

    new_version = client.get(f"/v1/versions/{payload['new_version_id']}")
    assert new_version.status_code == 200
    assert new_version.json()["text"] != "Alice really quickly moved."


def test_kwic_returns_matches(client):
    created = _create_document(client, "River light. The river bends beside the river.")
    analysis_id = _analyze_version(client, created["version_id"])

    response = client.get(f"/v1/analyses/{analysis_id}/tools/kwic", params={"term": "river"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["term"] == "river"
    assert len(payload["matches"]) >= 2


def test_voice_profile_and_voice_check(client):
    created = _create_document(client, "I walk home. I write notes.")
    document_id = created["document_id"]
    base_version_id = created["version_id"]
    _analyze_version(client, base_version_id)

    profile_response = client.post(
        f"/v1/documents/{document_id}/voice/profile",
        json={"taboo_words": ["quietly"], "preferred_words": ["write"]},
    )
    assert profile_response.status_code == 200
    profile_payload = profile_response.json()
    assert profile_payload["profile_id"] > 0

    new_version_response = client.post(
        f"/v1/documents/{document_id}/versions",
        json={
            "text": "I quietly walk home through the empty streets while counting "
            "every careful step in silence."
        },
    )
    assert new_version_response.status_code == 201
    new_version_id = new_version_response.json()["version_id"]

    check_response = client.post(f"/v1/versions/{new_version_id}/voice/check")
    assert check_response.status_code == 200
    check_payload = check_response.json()
    assert check_payload["findings"]
    assert all(item["payload_json"]["explain"]["choice"] for item in check_payload["findings"])


def test_lore_endpoints_include_evidence(client):
    created = _create_document(client, "Alice met Bob yesterday. Tomorrow Alice called Bob.")
    document_id = created["document_id"]
    _analyze_version(client, created["version_id"])

    entities = client.get(f"/v1/documents/{document_id}/lore/entities")
    assert entities.status_code == 200
    entities_payload = entities.json()
    assert entities_payload["items"]
    assert "evidence" in entities_payload["items"][0]["payload_json"]

    timeline = client.get(f"/v1/documents/{document_id}/lore/timeline")
    assert timeline.status_code == 200
    timeline_payload = timeline.json()
    assert timeline_payload["items"]
    assert "kind" in timeline_payload["items"][0]["normalized_hint_json"]
