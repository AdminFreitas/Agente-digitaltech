from services.automatic_publication import contexto_execucao_github


def test_github_execution_context_captures_non_secret_identifiers():
    contexto = contexto_execucao_github({
        "GITHUB_RUN_ID": "52163750264",
        "GITHUB_RUN_ATTEMPT": "2",
        "GITHUB_WORKFLOW": "Gerar Artigos DigitalTech",
        "GITHUB_EVENT_NAME": "schedule",
        "GITHUB_SHA": "a" * 40,
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_REPOSITORY": "AdminFreitas/Agente-digitaltech",
    })

    assert contexto == {
        "github_run_id": 52163750264,
        "github_run_attempt": 2,
        "github_workflow": "Gerar Artigos DigitalTech",
        "github_event_name": "schedule",
        "github_sha": "a" * 40,
        "github_ref": "refs/heads/main",
        "github_repository": "AdminFreitas/Agente-digitaltech",
    }


def test_github_execution_context_is_empty_outside_actions():
    assert contexto_execucao_github({}) == {}
    assert contexto_execucao_github({"GITHUB_RUN_ID": "not-a-number"}) == {}


def test_github_execution_context_normalizes_invalid_attempt():
    contexto = contexto_execucao_github({
        "GITHUB_RUN_ID": "123",
        "GITHUB_RUN_ATTEMPT": "0",
    })
    assert contexto["github_run_id"] == 123
    assert contexto["github_run_attempt"] == 1
